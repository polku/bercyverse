"""Descriptions rapides des missions et programmes, tirées des PAP 2026.

Le PAP ne définit pas un programme en une phrase (la présentation stratégique commence par le contexte et les
montants). Chaque description a donc deux parties :
- `resume` : une phrase rédigée automatiquement à partir des pages du PAP (affichée comme telle) ;
- `extrait` : un passage recopié mot pour mot de ces pages, avec sa page, qui appuie le résumé.
L'import refuse toute description dont l'extrait ne figure pas dans la page citée.
"""
from __future__ import annotations

import json
import re

import psycopg

from .ingest import DATA_DIR
from .missions_sites import normaliser

LOTS = DATA_DIR / "descriptions_lots"
SORTIE = DATA_DIR / "descriptions.json"
TAILLE_LOT = 28


def _page(conn, doc: int, p: int) -> str | None:
    r = conn.execute("select text from pages where document_id=%s and page_no=%s", (doc, p)).fetchone()
    return r[0] if r else None


def _pages_presentation(conn, doc: int, debut: int, titre: str, jusqua: int = 25) -> list[dict]:
    """La page portant `titre` (à partir de `debut`) et la suivante. Une page réduite à son titre est ignorée
    (« Présentation stratégique de la mission » vide pour Participations financières de l'État)."""
    for p in range(debut, debut + jusqua):
        t = _page(conn, doc, p)
        if t is None:
            break
        if (re.search(titre, t, re.I) and not re.search(r"\bSommaire\b", t)  # le sommaire cite aussi le titre
                and len(re.sub(r"\s+", " ", t)) > 300):
            out = [dict(page=p, texte=t)]
            suiv = _page(conn, doc, p + 1)
            if suiv:
                out.append(dict(page=p + 1, texte=suiv))
            return out
    return []


def preparer(conn: psycopg.Connection) -> int:
    """Écrit les lots à lire : missions (présentation stratégique de la mission) et programmes."""
    items = []
    missions = {}
    for code, titre, mission, doc, debut in conn.execute(
            "select code, title, mission, document_id, start_page from programmes order by mission, code"):
        missions.setdefault(mission, doc)
        pages = (_pages_presentation(conn, doc, debut, r"Présentation stratégique du projet annuel")
                 # provisions (P551, P552) : pas de présentation stratégique, le texte est sous la justification
                 or _pages_presentation(conn, doc, debut, r"Justification au premier euro", jusqua=12))
        if pages:
            items.append(dict(id=f"p{code}", nom=f"Programme {code} : {titre} (mission {mission})", doc=doc, pages=pages))
    for mission, doc in missions.items():
        pages = (_pages_presentation(conn, doc, 5, r"Présentation stratégique de la mission")
                 # compte spécial : l'objet du compte est décrit dans « Présentation du compte »
                 or _pages_presentation(conn, doc, 5, r"Présentation du compte")
                 # sinon, première page qui parle de la mission (Crédits non répartis : LOLF art. 7 cité en P552)
                 or _pages_presentation(conn, doc, 5, r"mission\s+«\s*" + r"\s+".join(map(re.escape, mission.split())), jusqua=60))
        if pages:
            items.append(dict(id=f"mission:{mission}", nom=f"Mission {mission}", doc=doc, pages=pages))
    LOTS.mkdir(parents=True, exist_ok=True)
    for f in LOTS.glob("lot*.json"):
        f.unlink()
    for i in range(0, len(items), TAILLE_LOT):
        (LOTS / f"lot{i // TAILLE_LOT + 1}.json").write_text(
            json.dumps(items[i:i + TAILLE_LOT], ensure_ascii=False, indent=0), encoding="utf-8")
    return len(items)


def importer(conn: psycopg.Connection, sorties: list) -> tuple[dict, list[str]]:
    """sorties : fichiers [{id, resume, extrait, page}] ; contrôle mot pour mot de l'extrait dans la page citée."""
    attendus = {}
    for f in sorted(LOTS.glob("lot*.json")):
        for it in json.loads(f.read_text(encoding="utf-8")):
            attendus[it["id"]] = it
    ok, refus = {}, []
    for f in sorted(sorties, key=lambda p: [int(x) for x in re.findall(r"\d+", p.name)]):
        for r in json.loads(f.read_text(encoding="utf-8")):
            it = attendus.get(r.get("id"))
            if not it:
                refus.append(f"{r.get('id')} : inconnu")
                continue
            if not r.get("resume") or not r.get("extrait"):
                ok.pop(r["id"], None)
                continue
            page = next((p for p in it["pages"] if p["page"] == r.get("page")), None)
            if page is None:
                refus.append(f"{r['id']} : page {r.get('page')} hors des pages lues")
            elif len(normaliser(r["extrait"])) < 40 or normaliser(r["extrait"]) not in normaliser(page["texte"]):
                refus.append(f"{r['id']} : extrait absent de la page {r['page']}")
            elif len(r["resume"]) > 260:
                refus.append(f"{r['id']} : résumé trop long ({len(r['resume'])} caractères)")
            else:
                ok[r["id"]] = dict(resume=r["resume"].strip(), extrait=r["extrait"].strip(), doc=it["doc"], page=r["page"])
    SORTIE.write_text(json.dumps(ok, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    return ok, refus
