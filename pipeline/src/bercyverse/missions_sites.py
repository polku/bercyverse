"""Descriptions de mission tirées des sites officiels des organismes.

Règle : une description n'est retenue que si elle figure mot pour mot dans la page citée
(contrôle mécanique après nouveau téléchargement de la page). Sinon elle est refusée.
"""
from __future__ import annotations

import html
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from .ingest import DATA_DIR

SORTIE = DATA_DIR / "raw" / "missions_sites.json"
UA = {"User-Agent": "bercyverse-poc (verification de citation publique)"}


def normaliser(t: str) -> str:
    t = html.unescape(t)
    t = unicodedata.normalize("NFKC", t)
    t = re.sub(r"[’‘`´]", "'", t)
    t = re.sub(r"[“”«»]", '"', t)
    t = re.sub(r"[‐‑–—]", "-", t)
    t = re.sub(r"\s+", " ", t)
    # une balise HTML remplacée par une espace sépare le mot de sa ponctuation : « responsable . », « l' institut »
    t = re.sub(r" (?=[.,)])", "", t)
    t = re.sub(r"(?<=') ", "", t)
    # mot composé coupé en fin de ligne dans un PDF : « socio-⏎économiques »
    t = re.sub(r"(?<=\w)- (?=\w)", "-", t)
    return t.strip().lower()


def texte_page(h: str) -> str:
    h = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", h)
    metas = [a or b for a, b in re.findall(r'(?is)<meta\b[^>]*\bcontent=(?:"([^"]*)"|\'([^\']*)\')', h)]
    return normaliser(re.sub(r"(?s)<[^>]+>", " ", h) + " " + " ".join(metas))


def contenu_dans_page(citation: str, page: str) -> bool:
    try:
        r = httpx.get(page, follow_redirects=True, timeout=25, headers=UA)
    except httpx.HTTPError:
        return False
    if r.status_code != 200:
        return False
    c = normaliser(citation)
    return len(c) >= 40 and c in texte_page(r.text)


def importer(retenues: Path, sorties: list[Path]) -> dict[str, dict]:
    """retenues : passe 1 (balise description) ; sorties : fichiers {id, citation, page} des lectures de pages."""
    cand: dict[str, dict] = {}
    for r in json.loads(retenues.read_text(encoding="utf-8")):
        cand[r["id"]] = dict(texte=r["meta"], page=r["url"], origine="balise description")
    # ordre numérique des passes (lecture_2 avant lecture_10) : la dernière lecture l'emporte, y compris un rejet (null)
    for f in sorted(sorties, key=lambda p: [int(x) for x in re.findall(r"\d+", p.name)]):
        for r in json.loads(f.read_text(encoding="utf-8")):
            if r.get("citation") and r.get("page"):
                cand[r["id"]] = dict(texte=r["citation"].strip(), page=r["page"], origine="page du site")
            else:
                cand.pop(r["id"], None)
    with ThreadPoolExecutor(8) as ex:
        ok = list(ex.map(lambda kv: contenu_dans_page(kv[1]["texte"], kv[1]["page"]), cand.items()))
    res = {k: v for (k, v), o in zip(cand.items(), ok) if o and len(v["texte"]) <= 600}  # au-delà : trop long pour une fiche
    # une citation déjà vérifiée, inchangée, n'est pas perdue parce que le site ne répond pas ce jour-là
    avant = json.loads(SORTIE.read_text(encoding="utf-8")) if SORTIE.exists() else {}
    for k, v in avant.items():
        if k not in res and k in cand and cand[k]["texte"] == v["texte"] and cand[k]["page"] == v["page"]:
            res[k] = v
    SORTIE.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(cand)} candidates, {len(res)} vérifiées mot pour mot dans la page, {len(cand) - len(res)} refusées")
    return res
