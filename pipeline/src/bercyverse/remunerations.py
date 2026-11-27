"""Rémunérations des opérateurs : « somme des dix plus importantes rémunérations brutes totales » (jaune).

Format de la source : `NOM – STATUT 2022 866 2023 869 2024 939` avec, parfois, des commentaires intercalés.
Les noms sont reconnus à partir du référentiel (jamais devinés) ; un nom non reconnu est signalé.
"""

import re
from dataclasses import dataclass, field

import psycopg

from .extract_validate import norm
from .referentiel import key

YEARS = (2022, 2023, 2024)
STATUTS = {"EPA", "EPIC", "GIP", "GIE", "EPSCP", "EPSCP-GE", "EPST", "EPNA", "SA", "SAS", "ASSOCIATION", "AAI", "API",
           "GIP-EPA", "EPLE", "EPCSCP", "EPCS", "EPIC/EPA", "EPA/EPIC", "EPSCP/GE", "SCN", "ONF", "EP"}
_NUM_FIRST = re.compile(r"^\d{1,3}$")
_NUM_NEXT = re.compile(r"^\d{3}$")


@dataclass
class Rec:
    page_no: int
    operateur: str
    statut: str
    values: dict[int, tuple[int, str]] = field(default_factory=dict)  # année -> (k€, extrait source)
    oid: int | None = None


def _amount(tokens: list[str], i: int) -> tuple[int, int] | None:
    """Montant en k€ à partir de tokens[i] (« 1 115 » -> 1115). Renvoie (valeur, nb de jetons) ou None."""
    if i >= len(tokens) or not _NUM_FIRST.match(tokens[i]):
        return None
    j = i + 1
    while j < len(tokens) and _NUM_NEXT.match(tokens[j]):
        j += 1
    # « 2023 » n'est pas un montant (4 chiffres) ; un montant s'arrête avant le jeton suivant non numérique
    return int("".join(tokens[i:j])), j - i


def known_names(conn: psycopg.Connection) -> dict[str, int]:
    """clé normalisée -> organisme_id, pour les noms, parties sans sigle et alias."""
    from .referentiel import split_sigle

    out: dict[str, int] = {}
    for oid, name in conn.execute("select id, name from organismes"):
        out.setdefault(key(name), oid)
        sig, rest = split_sigle(name)
        if sig:
            out.setdefault(key(rest), oid)
    for alias, oid in conn.execute("select alias, organisme_id from organisme_alias"):
        out.setdefault(key(alias), oid)
        sig, rest = split_sigle(alias)
        if sig:
            out.setdefault(key(rest), oid)
    return out


def parse_page(page_no: int, text: str, names: dict[str, int], ents=None) -> tuple[list[Rec], list[str]]:
    tokens = norm(text).split(" ")
    heads = []  # (indice du tiret, statut, indice du premier jeton du nom)
    for i, t in enumerate(tokens):
        if t in ("–", "-") and i + 2 < len(tokens) and tokens[i + 1].upper() in STATUTS \
                and tokens[i + 2] == str(YEARS[0]):
            start = None
            for L in range(min(24, i), 0, -1):  # plus long suffixe reconnu
                if key(" ".join(tokens[i - L: i])) in names:
                    start = i - L
                    break
            oid = None
            if start is None and ents is not None:
                from .referentiel import match

                for L in range(min(24, i), 1, -1):
                    e, method, _ = match(" ".join(tokens[i - L: i]), ents)
                    if e is not None and method in ("exact", "nom", "sigle+nom"):
                        start, oid = i - L, e.id  # rapprochement strict uniquement
                        break
            heads.append((i, tokens[i + 1], start, oid))
    recs, unresolved = [], []
    for h, (i, statut, start, oid0) in enumerate(heads):
        end = heads[h + 1][2] if h + 1 < len(heads) and heads[h + 1][2] is not None else (
            heads[h + 1][0] - 1 if h + 1 < len(heads) else len(tokens))
        if start is None:  # nom non reconnu : on garde le nom brut (majuscules), sans organisme
            k = i
            while k > 0 and i - k < 24 and tokens[k - 1].upper() == tokens[k - 1] and not tokens[k - 1].isdigit() \
                    and tokens[k - 1] not in ("–", "-"):
                k -= 1
            start = k if k < i else i - 1
            unresolved.append(" ".join(tokens[start:i]) + f" – {statut}")
        rec = Rec(page_no, " ".join(tokens[start:i]), statut)
        rec.oid = oid0
        p = i + 2
        expect = YEARS[0]
        while expect in YEARS and p < end:
            if tokens[p] == str(expect):
                a = _amount(tokens, p + 1)
                if a:
                    rec.values[expect] = (a[0], " ".join(tokens[start:i + 2] if expect == YEARS[0] else tokens[p:p + 1 + a[1]]))
                    p += 1 + a[1]
                    expect += 1
                    continue
            p += 1  # commentaire intercalé : on avance
        if rec.values:
            recs.append(rec)
    return recs, unresolved


def load(conn: psycopg.Connection, doc_id: int, first: int = 167, last: int = 206) -> dict:
    from .referentiel import _entities

    names = known_names(conn)
    ents = _entities(conn)
    stats = dict(records=0, values=0, unresolved=[], inserted=0)
    with conn.transaction():
        conn.execute("delete from remunerations_operateurs where document_id=%s", (doc_id,))
        for page_no, text in conn.execute(
                "select page_no, text from pages where document_id=%s and page_no between %s and %s order by page_no",
                (doc_id, first, last)).fetchall():
            recs, unres = parse_page(page_no, text, names, ents)
            stats["unresolved"] += [(page_no, u) for u in unres]
            page_norm = norm(text)
            for r in recs:
                stats["records"] += 1
                for year, (val, ex) in r.values.items():
                    # la ligne source doit exister telle quelle dans la page
                    if norm(ex) not in page_norm:
                        raise ValueError(f"extrait absent de la page {page_no}: {ex}")
                    stats["values"] += 1
                    oid = r.oid or names.get(key(r.operateur))
                    stats["inserted"] += conn.execute(
                        """insert into remunerations_operateurs (document_id,page_no,operateur,statut,annee,
                               montant_keur,excerpt,organisme_id) values (%s,%s,%s,%s,%s,%s,%s,%s)
                           on conflict do nothing""",
                        (doc_id, page_no, r.operateur, r.statut, year, val, ex, oid)).rowcount
    return stats
