"""Référentiel des organismes : construction depuis la liste officielle des opérateurs (PLF) et
rapprochement des graphies rencontrées dans les documents.

Règle de prudence : on ne fusionne jamais sur une ressemblance faible. Chaque rapprochement porte sa
méthode et un niveau de confiance ; ce qui est incertain est signalé pour relecture, pas appliqué.
"""

import re
import unicodedata
from dataclasses import dataclass, field

import psycopg

_STOP = {"de", "du", "des", "la", "le", "les", "l", "d", "et", "en", "a", "au", "aux", "pour", "sur", "un", "une"}


def key(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = s.lower().replace("’", "'")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def split_sigle(name: str) -> tuple[str | None, str]:
    """« ANFr - Agence nationale… » -> ('ANFr', 'Agence nationale…'). Sigle = un seul mot, ≤ 14 car."""
    if " - " in name:
        a, b = name.split(" - ", 1)
        if len(a) <= 14 and " " not in a.strip():
            return a.strip(), b.strip()
    return None, name.strip()


def tokens(s: str) -> set[str]:
    return {t for t in key(s).split() if t not in _STOP}


def slugify(name: str) -> str:
    sigle, rest = split_sigle(name)
    base = key(sigle if sigle else rest).replace(" ", "-")
    return base[:60].strip("-") or "organisme"


@dataclass
class Entity:
    id: int
    name: str
    sigle: str | None
    rest_key: str
    full_key: str
    toks: set[str]
    kind: str


@dataclass
class Report:
    created: int = 0
    aliases: int = 0
    by_method: dict = field(default_factory=dict)
    review: list = field(default_factory=list)      # rapprochements < 0.9
    unmatched: list = field(default_factory=list)


def corriger(conn: psycopg.Connection, rows: list[tuple], corrections: list[dict]) -> list[tuple]:
    """Applique les corrections documentées (referentiel/corrections_operateurs.json) aux lignes du CSV.

    « rattachement » : les membres d'une catégorie mal libellée passent dans la bonne (et son programme) ;
    « ajout » : opérateur absent du CSV, présent dans le jaune PDF. Une correction sans effet est une erreur.
    """
    out = list(rows)
    for c in corrections:
        if c["type"] == "rattachement":
            n = 0
            for i, (doc, row, name, member_of, statut, mission, pcode, plabel) in enumerate(out):
                if member_of == c["categorie_csv"]:
                    out[i] = (doc, row, name, c["categorie"], statut, mission, c["programme"], c["programme_libelle"])
                    n += 1
            if not n:
                raise ValueError(f"correction sans effet : aucun membre de {c['categorie_csv']!r}")
        elif c["type"] == "ajout":
            if any(key(r[2]) == key(c["nom"]) and not r[3] for r in out):
                raise ValueError(f"correction sans objet : {c['nom']!r} figure déjà dans la liste")
            doc = conn.execute("select id from documents where url = %s", (c["source"],)).fetchone()
            if not doc:
                raise ValueError(f"document source absent du corpus : {c['source']}")
            out.append((doc[0], None, c["nom"], None, c["statut"], c["mission"], c["programme"], c["programme_libelle"]))
        else:
            raise ValueError(f"type de correction inconnu : {c['type']!r}")
    return sorted(out, key=lambda r: (r[2], r[1] or 0))


def build_organismes(conn: psycopg.Connection, corrections: list[dict] | None = None) -> int:
    """(Re)construit organismes depuis operateurs_plf (dernier PLF). Idempotent : upsert par slug."""
    rows = conn.execute(
        """select document_id, row_no, name, member_of, statut, mission, programme_code, programme_label
           from operateurs_plf where plf_year = (select max(plf_year) from operateurs_plf)
           order by name, row_no""").fetchall()
    rows = corriger(conn, rows, corrections or [])
    cats = sorted({r[3] for r in rows if r[3]})
    cat_keys = {key(c): c for c in cats}
    used: set[str] = set()

    def unique_slug(name: str, hint: str | int | None) -> str:
        s = slugify(name)
        if s in used:
            s = f"{s}-{hint}" if hint else s
        n, base = 2, s
        while s in used:
            s, n = f"{base}-{n}", n + 1
        used.add(s)
        return s

    ids: dict[str, int] = {}
    with conn.transaction():
        # 1) catégories (une ligne isolée de même nom en fournit les attributs)
        solo = {key(r[2]): r for r in rows if not r[3]}
        for c in cats:
            r = solo.get(key(c))
            slug = unique_slug(c, None)
            ids[key(c)] = conn.execute(
                """insert into organismes (slug,name,short_name,kind,statut,mission,programme_code,
                       programme_label,source_document_id,source_row)
                   values (%s,%s,%s,'categorie',%s,%s,%s,%s,%s,%s)
                   on conflict (slug) do update set name=excluded.name, kind=excluded.kind, parent_id=null,
                       statut=excluded.statut, mission=excluded.mission, programme_code=excluded.programme_code,
                       programme_label=excluded.programme_label, source_document_id=excluded.source_document_id,
                       source_row=excluded.source_row returning id""",
                (slug, c, split_sigle(c)[0], r[4] if r else None, r[5] if r else None,
                 r[6] if r else None, r[7] if r else None, r[0] if r else None, r[1] if r else None),
            ).fetchone()[0]
        # 2) opérateurs isolés puis membres
        for doc, row, name, member_of, statut, mission, pcode, plabel in rows:
            if not member_of and key(name) in cat_keys:
                continue  # déjà créé comme catégorie
            slug = unique_slug(name, pcode)
            parent = ids.get(key(member_of)) if member_of else None
            ids[key(name)] = conn.execute(
                """insert into organismes (slug,name,short_name,kind,statut,parent_id,mission,
                       programme_code,programme_label,source_document_id,source_row)
                   values (%s,%s,%s,'operateur',%s,%s,%s,%s,%s,%s,%s)
                   on conflict (slug) do update set name=excluded.name, kind=excluded.kind,
                       parent_id=excluded.parent_id, statut=excluded.statut, mission=excluded.mission,
                       programme_code=excluded.programme_code, programme_label=excluded.programme_label,
                       source_document_id=excluded.source_document_id, source_row=excluded.source_row
                   returning id""",
                (slug, name, split_sigle(name)[0], statut, parent, mission, pcode, plabel, doc, row),
            ).fetchone()[0]
    return len(ids)


def _entities(conn) -> list[Entity]:
    out = []
    for id_, name, kind in conn.execute("select id, name, kind from organismes where kind <> 'hors_liste_plf'"):
        sig, rest = split_sigle(name)
        out.append(Entity(id_, name, key(sig) if sig else None, key(rest), key(name), tokens(rest), kind))
    return out


def match(name: str, ents: list[Entity]):
    """Renvoie (entité, méthode, confiance) ou (None, raison, 0)."""
    sig, rest = split_sigle(name)
    ks, kr, kf, tk = (key(sig) if sig else None), key(rest), key(name), tokens(rest)
    hits = [e for e in ents if e.full_key == kf]
    if len(hits) == 1:
        return hits[0], "exact", 1.0
    if ks:
        same = [e for e in ents if e.sigle == ks]
        if len(same) == 1 and (not tk or not same[0].toks or len(tk & same[0].toks) / len(tk | same[0].toks) >= 0.5):
            return same[0], "sigle+nom", 0.95
    hits = [e for e in ents if e.rest_key == kr and kr]
    if len(hits) == 1:
        return hits[0], "nom", 0.95
    if ks:
        same = [e for e in ents if e.sigle == ks]
        if len(same) == 1:
            return same[0], "sigle", 0.8
    if tk:
        inc = [e for e in ents if e.toks and (tk <= e.toks or e.toks <= tk) and min(len(tk), len(e.toks)) >= 2]
        if len(inc) == 1:
            return inc[0], "inclusion", 0.8
        scored = sorted(((len(tk & e.toks) / len(tk | e.toks), e) for e in ents if e.toks), key=lambda x: -x[0])
        if scored and scored[0][0] >= 0.7 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.1):
            return scored[0][1], "similarite", 0.7
    return None, "aucun", 0.0


def load_manual_aliases(conn: psycopg.Connection, path) -> tuple[int, list[str]]:
    """Charge referentiel/alias_manuels.csv (alias;cible;justification). La cible doit exister exactement."""
    import csv
    from pathlib import Path

    p = Path(path)
    if not p.exists():
        return 0, []
    n, errors = 0, []
    with conn.transaction():
        for r in csv.DictReader(p.open(encoding="utf-8"), delimiter=";"):
            row = conn.execute("select id from organismes where name = %s", (r["cible"],)).fetchone()
            if not row:
                errors.append(f"cible introuvable : {r['cible']!r}")
                continue
            conn.execute(
                """insert into organisme_alias (alias, organisme_id, method, confidence)
                   values (%s,%s,'manuel',0.9)
                   on conflict (alias) do update set organisme_id=excluded.organisme_id, method='manuel'""",
                (r["alias"], row[0]))
            n += 1
    return n, errors


def link_aliases(conn: psycopg.Connection, create_missing: bool = True) -> Report:
    rep = Report()
    ents = _entities(conn)
    manual = {r[0]: r[1] for r in conn.execute(
        "select alias, organisme_id from organisme_alias where method = 'manuel'")}
    names = [r[0] for r in conn.execute(
        """select operateur from faits_operateurs union select operateur from missions_operateurs
           order by 1""")]
    with conn.transaction():
        conn.execute("delete from organisme_alias where method <> 'manuel'")
        for name in names:
            if name in manual:
                continue
            e, method, conf = match(name, ents)
            if e is None:
                rep.unmatched.append(name)
                if create_missing:
                    known = conn.execute("select id from organismes where name=%s and kind='hors_liste_plf'",
                                         (name,)).fetchone()
                    if known:  # déjà créé lors d'une exécution précédente : on le réutilise
                        conn.execute("insert into organisme_alias (alias, organisme_id, method, confidence)"
                                     " values (%s,%s,'cree',1.0) on conflict (alias) do nothing", (name, known[0]))
                        continue
                    slug = slugify(name)
                    k = 2
                    while conn.execute("select 1 from organismes where slug=%s", (slug,)).fetchone():
                        slug, k = f"{slugify(name)}-{k}", k + 1
                    sig, _ = split_sigle(name)
                    oid = conn.execute(
                        """insert into organismes (slug,name,short_name,kind) values (%s,%s,%s,'hors_liste_plf')
                           returning id""", (slug, name, sig)).fetchone()[0]
                    conn.execute("insert into organisme_alias (alias, organisme_id, method, confidence)"
                                 " values (%s,%s,'cree',1.0)", (name, oid))
                    rep.created += 1
                continue
            rep.by_method[method] = rep.by_method.get(method, 0) + 1
            if conf < 0.9:
                rep.review.append((name, e.name, method, conf))
            conn.execute("insert into organisme_alias (alias, organisme_id, method, confidence) values (%s,%s,%s,%s)"
                         " on conflict (alias) do nothing", (name, e.id, method, conf))
        conn.execute("""update faits_operateurs f set organisme_id = a.organisme_id
                        from organisme_alias a where a.alias = f.operateur""")
        conn.execute("""update missions_operateurs m set organisme_id = a.organisme_id
                        from organisme_alias a where a.alias = m.operateur""")
    return rep
