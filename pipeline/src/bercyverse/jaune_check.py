"""Contrôle croisé : financement 2025/2026 par le budget de l'État (jaune, p. 48-65, en k€) contre flux_financiers.

Le jaune donne, par opérateur et par nature, les montants SOMMÉS sur ses programmes financeurs. On vérifie que
la somme de nos flux (arrondie en k€) est l'une des lectures possibles de la ligne du jaune. Aucune donnée n'est
modifiée ici : c'est un contrôle, avec la liste des écarts.
"""

import re
from dataclasses import dataclass, field

import psycopg

from .extract_validate import _segmentations, norm
from .referentiel import _entities, key, match
from .remunerations import known_names
from .resolve_credits import COLS, nat_key

_BOILER = [
    re.compile(r"Annexe au projet de loi de finances : Opérateurs de l'État \d+|\d+ Annexe au projet de loi de finances : Opérateurs de l'État"),
    re.compile(r"\(en milliers d'euros\) LFI 2025 PLF 2026 Opérateurs ou catégorie d'opérateurs Programmes budgétaires "
               r"financeurs Titres et catégories de financement Autorisations d'engagement Crédits de paiement "
               r"Autorisations d'engagement Crédits de paiement"),
]
_NAT = re.compile(r"(Subventions? pour charges de service public \(titre 3 – catégorie 32\)|Transferts \(titre 6\)|"
                  r"Subventions? pour charges d'investissement \(titre 5 – catégorie 53\)|"
                  r"Dotations en fonds propres \(titre 7[^)]*\))")
_PROG = re.compile(r"\bP(\d{3}) - ")


@dataclass
class Row:
    page_no: int
    operateur: str
    programmes: list[int]
    nature: str
    cands: list[tuple]
    line: str
    pos: int = -1


@dataclass
class Check:
    rows: int = 0
    confirmed: int = 0
    divergent: list = field(default_factory=list)
    missing_ours: list = field(default_factory=list)
    unknown_org: list = field(default_factory=list)
    no_candidates: int = 0


def parse(conn: psycopg.Connection, doc_id: int, first: int = 48, last: int = 65) -> list[Row]:
    pieces: list[tuple[int, str]] = []
    for pg, t in conn.execute("select page_no, text from pages where document_id=%s and page_no between %s and %s order by page_no",
                              (doc_id, first, last)).fetchall():
        n = norm(t)
        for b in _BOILER:
            n = b.sub(" ", n)
        pieces.append((pg, n))
    # on garde la correspondance caractère -> page pour sourcer chaque ligne
    full, spans, pos = "", [], 0
    for pg, n in pieces:
        full += n + " "
        spans.append((pos, pos + len(n) + 1, pg))
        pos += len(n) + 1
    # le tableau commence juste après le paragraphe d'introduction (qui se termine par « …ses investissements. »)
    intro = re.search(r"financer ses investissements\.\s+", full)
    i = intro.end() if intro else full.find("ANACT")
    page_of = lambda c: next((pg for a, b, pg in spans if a <= c < b), pieces[-1][0])
    rows, p = [], i
    while True:
        m = _PROG.search(full, p)
        if not m:
            break
        name = full[p:m.start()].strip()
        nat = _NAT.search(full, m.end())
        if not nat:
            break
        progs = [int(x) for x in _PROG.findall(full[m.start():nat.start()])]
        q = nat.start()
        while True:
            nm = _NAT.match(full, q)
            if not nm:
                break
            r = nm.end()
            toks = full[r:].split(" ", 80)
            run = []
            for t in full[r:r + 220].split():
                if not t.isdigit():
                    break
                run.append(t)
            consumed = len(" ".join(run)) + 1 if run else 0
            cands = [tuple(c) for c in _segmentations(run, 4)] if len(run) >= 4 else []
            rows.append(Row(page_of(r), name, progs, nm.group(1), cands, full[nm.start():r + consumed].strip(), nm.start()))
            parse.full = full
            q = r + consumed
            while q < len(full) and full[q] == " ":
                q += 1
        p = q
    return rows


def _expected(conn: psycopg.Connection, oid: int, nkey: str) -> tuple[list[tuple], int] | None:
    rows = conn.execute("select nature, ae_lfi_2025, cp_lfi_2025, ae_plf_2026, cp_plf_2026 from flux_financiers where organisme_id=%s", (oid,)).fetchall()
    rows = [r for r in rows if nat_key(re.sub(r"\s*\(titre.*\)", "", r[0])) == nkey]
    if not rows:
        return None
    n = len(rows)
    out = []
    for i in range(4):
        vals = [r[1 + i] for r in rows]
        out.append(None if any(v is None for v in vals) else round(sum(float(v) for v in vals) / 1000))
    return out, n


def check(conn: psycopg.Connection, doc_id: int) -> tuple[Check, list[Row]]:
    names = known_names(conn)
    ents = _entities(conn)
    res = Check()
    rows = parse(conn, doc_id)
    for r in rows:
        res.rows += 1
        oid = names.get(key(r.operateur))
        if oid is None:
            e, method, _ = match(r.operateur, ents)
            oid = e.id if e is not None and method in ("exact", "nom", "sigle+nom") else None
        if oid is None:
            res.unknown_org.append((r.page_no, r.operateur))
            continue
        nkey = nat_key(re.sub(r"\s*\(titre.*\)", "", r.nature))
        exp = _expected(conn, oid, nkey)
        if exp is None:
            res.missing_ours.append((r.page_no, r.operateur, r.nature[:34], r.programmes, r.cands[:1]))
            continue
        vals, n = exp
        if not r.cands:
            res.no_candidates += 1
            continue
        tol = max(1, n)  # arrondi : somme d'arrondis ≠ arrondi de la somme, au plus n k€
        ok = any(all(v is None or abs(c[i] - v) <= tol for i, v in enumerate(vals)) for c in r.cands)
        if ok:
            res.confirmed += 1
        else:
            res.divergent.append((r.page_no, r.operateur, r.nature[:34], r.programmes, vals, r.line[-70:]))
    return res, rows


def index(conn: psycopg.Connection, doc_id: int) -> dict[tuple[int, str], list[list[tuple]]]:
    """(organisme_id, clé de nature) -> liste des lectures possibles (k€) des lignes du jaune."""
    names = known_names(conn)
    ents = _entities(conn)
    out: dict[tuple[int, str], list[list[tuple]]] = {}
    for r in parse(conn, doc_id):
        oid = names.get(key(r.operateur))
        if oid is None:
            e, method, _ = match(r.operateur, ents)
            oid = e.id if e is not None and method in ("exact", "nom", "sigle+nom") else None
        if oid is None or not r.cands:
            continue
        out.setdefault((oid, nat_key(re.sub(r"\s*\(titre.*\)", "", r.nature))), []).append(r.cands)
    return out
