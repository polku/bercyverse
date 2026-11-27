"""Tutelle des organismes, lue dans les phrases du corpus (« placé sous la tutelle du ministère de… »).

Aucune tutelle n'est déduite ni complétée : une tutelle n'est retenue que si une phrase d'un document la mentionne à
propos de l'organisme. Validation mécanique : extrait recopié mot pour mot, organisme nommé dans l'extrait ou juste
avant, et chaque tutelle citée doit figurer telle quelle dans l'extrait.
"""

import json
import re
from collections import defaultdict
from pathlib import Path

import psycopg

from .controles import CONTEXTE_REQUIS, org_patterns
from .extract_validate import norm

_TUTELLE = re.compile(
    r"(?:sous )?(?:la |les )?tutelles?[^.]{0,120}?(?:minist[èe]re|ministre)|(?:minist[èe]re|ministre)[^.]{0,80}?tutelle|"
    r"(?:minist[èe]re|ministre)s? de tutelle", re.I)
DOC_TYPES = ("PAP", "JAUNE", "NEB", "CC_ORGANISME", "SENAT_SYN")


def prepare(conn: psycopg.Connection, out: Path) -> dict:
    pats = org_patterns(conn)
    cand: dict[str, list[dict]] = defaultdict(list)
    for doc, pg, tx in conn.execute(
            """select p.document_id, p.page_no, p.text from pages p join documents d on d.id=p.document_id
               where d.doc_type = any(%s) and p.text ~* 'tutelle' order by 1, 2""", (list(DOC_TYPES),)):
        t = re.sub(r"\s+", " ", tx)
        for m in _TUTELLE.finditer(t):
            win = t[max(0, m.start() - 250): m.end() + 150]
            for s, (n, rx) in pats.items():
                if rx.search(win) and (s not in CONTEXTE_REQUIS or CONTEXTE_REQUIS[s].search(t)):
                    if not any(c["doc"] == doc and c["page"] == pg and c["fenetre"] == win for c in cand[s]):
                        cand[s].append(dict(doc=doc, page=pg, fenetre=win))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(organismes=cand), ensure_ascii=False, indent=1), encoding="utf-8")
    return dict(organismes=len(cand), fenetres=sum(len(v) for v in cand.values()))


def validate(conn: psycopg.Connection, data: dict) -> tuple[list[dict], list[str]]:
    pats = org_patterns(conn)
    ids = dict(conn.execute("select slug, id from organismes").fetchall())
    pages: dict[tuple[int, int], str] = {}
    ok, err = [], []
    seen = set()
    for i, o in enumerate(data.get("tutelles", [])):
        tag = f"#{i} ({o.get('organisme')}, doc {o.get('doc')} p.{o.get('page')})"
        try:
            key = (o["doc"], o["page"])
            if key not in pages:
                row = conn.execute("select text from pages where document_id=%s and page_no=%s", key).fetchone()
                pages[key] = norm(row[0]) if row else ""
            page, ex = pages[key], norm(o["excerpt"])
            if o["organisme"] not in ids or o["organisme"] not in pats:
                raise ValueError("organisme inconnu ou non repérable")
            if not page or page.count(ex) < 1:
                raise ValueError("extrait absent de la page")
            if not 30 <= len(ex) <= 600:
                raise ValueError("longueur d'extrait invalide")
            if not re.search(r"tutelle", ex, re.I):
                raise ValueError("l'extrait ne contient pas « tutelle »")
            pos = page.index(ex)
            if not pats[o["organisme"]][1].search(page[max(0, pos - 400): pos + len(ex)]):
                raise ValueError("organisme non nommé dans l'extrait ni juste avant")
            if o["organisme"] in CONTEXTE_REQUIS and not CONTEXTE_REQUIS[o["organisme"]].search(page):
                raise ValueError("sigle ambigu sans contexte")
            if not o["tutelles"]:
                raise ValueError("aucune tutelle")
            for t in o["tutelles"]:
                if norm(t) not in ex:
                    raise ValueError(f"tutelle « {t} » absente de l'extrait")
                k = (o["organisme"], norm(t))
                if k in seen:
                    raise ValueError("doublon")
                seen.add(k)
                ok.append(dict(organisme=o["organisme"], organisme_id=ids[o["organisme"]], tutelle=t, excerpt=o["excerpt"],
                               doc=o["doc"], page=o["page"]))
        except (ValueError, KeyError, TypeError) as e:
            err.append(f"{tag} : {e}")
    return ok, err


def load(conn: psycopg.Connection, rows: list[dict]) -> int:
    with conn.transaction():
        conn.execute("delete from tutelles")
        for r in rows:
            conn.execute("insert into tutelles(organisme_id, tutelle, excerpt, document_id, page_no) values (%s,%s,%s,%s,%s)",
                         (r["organisme_id"], r["tutelle"], r["excerpt"], r["doc"], r["page"]))
    return len(rows)
