"""Redondances entre organismes : passages d'un rapport disant que deux organismes se recoupent.

Même règle d'or que les observations de contrôle : l'extrait existe mot pour mot dans la page citée, chaque
organisme y est nommé (dans l'extrait ou dans les 500 caractères qui le précèdent), le résumé n'ajoute aucun chiffre.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import psycopg

from .controles import org_patterns
from .extract_validate import norm
from .ingest import DATA_DIR

SORTIE = DATA_DIR / "raw" / "redondances.json"


def valider(conn: psycopg.Connection, bruts: list[dict]) -> tuple[list[dict], list[str]]:
    pats = org_patterns(conn)
    ok, refus = [], []
    for i, o in enumerate(bruts):
        tag = f"#{i} (doc {o.get('doc')}, p.{o.get('page_no')})"
        try:
            row = conn.execute("select text from pages where document_id=%s and page_no=%s", (o["doc"], o["page_no"])).fetchone()
            if not row:
                raise ValueError("page inexistante")
            page, ex, summ = norm(row[0]), norm(o["excerpt"]), norm(o["summary"])
            if not 40 <= len(ex) <= 700 or page.count(ex) < 1:
                raise ValueError("extrait absent de la page ou de longueur invalide")
            ids = list(dict.fromkeys(o["organismes"]))
            if len(ids) < 2 or any(s not in pats for s in ids):
                raise ValueError("moins de deux organismes repérables")
            pos = page.index(ex)
            zone = page[max(0, pos - 500): pos + len(ex)]
            if not all(pats[s][1].search(zone) for s in ids):
                raise ValueError("un organisme n'est pas nommé dans l'extrait ni juste avant")
            if not 15 <= len(summ) <= 320:
                raise ValueError("résumé de longueur invalide")
            nums = set(re.sub(r"\D", "", n) for n in re.findall(r"\d[\d  ,.]*", summ)) - {""}
            if any(n not in re.sub(r"\D", "", ex) for n in nums):
                raise ValueError("le résumé contient un chiffre absent de l'extrait")
            ok.append(dict(organismes=ids, summary=o["summary"].strip(), excerpt=o["excerpt"].strip(), doc=o["doc"], page=o["page_no"]))
        except (ValueError, KeyError) as e:
            refus.append(f"{tag} : {e}")
    return ok, refus


def importer(conn: psycopg.Connection, fichiers: list[Path]) -> tuple[int, list[str]]:
    bruts = [o for f in fichiers for o in json.loads(f.read_text(encoding="utf-8"))]
    ok, refus = valider(conn, bruts)
    SORTIE.write_text(json.dumps(ok, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(ok), refus
