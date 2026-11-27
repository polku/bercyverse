"""Collecte des documents de contrôle (rubrique « Contrôles » des fiches) :
- Cour des comptes : notes d'analyse de l'exécution budgétaire (NEB), une par mission ;
- Sénat : synthèses des rapports spéciaux de la commission des finances sur le PLF, une par mission.
Sources publiques, sans protection anti-robot ; téléchargement poli et idempotent.
"""

import html as htmllib
import json
import re
import time
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urljoin

import httpx
import psycopg

from .ingest import USER_AGENT, DocMeta, ingest_pdf

CC_HUB = "https://www.ccomptes.fr/fr/publications/le-budget-de-letat-en-2025-resultats-et-gestion"
SENAT_DOSSIER = "https://www.senat.fr/dossier-legislatif/pjlf2026_com.html"
_H = {"User-Agent": USER_AGENT}


def _get(url: str) -> httpx.Response:
    r = httpx.get(url, headers=_H, follow_redirects=True, timeout=40)
    r.raise_for_status()
    return r


def cc_neb_urls() -> list[str]:
    html = _get(CC_HUB).text
    rel = sorted(set(re.findall(r'/sites/default/files/2026-0\d/NEB-2026-[^"\' <>]+\.pdf', html)))
    return [urljoin("https://www.ccomptes.fr", u) for u in rel]


def cc_title(url: str) -> str:
    name = unquote(url.rsplit("/", 1)[-1]).removesuffix(".pdf").removeprefix("NEB-2026-")
    return "Cour des comptes - Analyse de l'exécution budgétaire 2025 - " + name.replace("-", " ")


def senat_annexes() -> list[tuple[str, str, str]]:
    """[(numéro d'annexe, titre de la mission, URL du PDF de synthèse)] pour les annexes par mission."""
    html = _get(SENAT_DOSSIER).text
    nums = sorted({n for n in re.findall(r'href="/rap/l25-139-(\d+)/l25-139-\d+\.html"', html)
                   if n not in ("1", "21", "22", "3")}, key=int)
    out = []
    for n in nums:
        pdf = f"https://www.senat.fr/rap/l25-139-{n}/l25-139-{n}-syn.pdf"
        try:
            head = httpx.head(pdf, headers=_H, follow_redirects=True, timeout=30)
        except httpx.HTTPError:
            continue
        if head.status_code != 200 or "pdf" not in head.headers.get("content-type", ""):
            continue
        try:
            page = _get(f"https://www.senat.fr/rap/l25-139-{n}/l25-139-{n}.html").text
            t = re.search(r"<title>(.*?)</title>", page, re.S)
            title = re.sub(r"\s+", " ", htmllib.unescape(t.group(1))).strip() if t else f"annexe {n}"
        except httpx.HTTPError:
            title = f"annexe {n}"
        title = re.sub(r"^Projet de loi de finances pour 2026\s*:\s*", "", title).removesuffix(" - Sénat").strip()
        out.append((n, title, pdf))
    return out


def collect(conn: psycopg.Connection, delay: float = 1.2, log=print) -> dict:
    jobs: list[tuple[str, DocMeta]] = []
    for u in cc_neb_urls():
        jobs.append(("NEB", DocMeta(url=u, title=cc_title(u), publisher="Cour des comptes", doc_type="NEB")))
    for n, title, pdf in senat_annexes():
        jobs.append(("SENAT", DocMeta(url=pdf, title=f"Sénat - Rapport spécial PLF 2026 (synthèse) - {title}",
                                      publisher="Sénat - commission des finances", doc_type="SENAT_SYN")))
    stats = {"NEB": [0, 0], "SENAT": [0, 0]}
    for i, (kind, meta) in enumerate(jobs, start=1):
        known = conn.execute("select 1 from documents where url=%s", (meta.url,)).fetchone()
        try:
            doc_id = ingest_pdf(conn, meta)
            stats[kind][0] += 1
            log(f"[{i}/{len(jobs)}] {'déjà là' if known else 'ingéré '} doc {doc_id} : {meta.title[:90]}")
        except Exception as e:  # une erreur sur un fichier ne doit pas arrêter la collecte
            stats[kind][1] += 1
            log(f"[{i}/{len(jobs)}] ÉCHEC {meta.url.rsplit('/', 1)[-1]} : {type(e).__name__}: {e}")
        if not known:
            time.sleep(delay)
    return stats


def collect_organismes(conn: psycopg.Connection, liste: Path, delay: float = 1.2, log=print) -> dict:
    """Rapports de la Cour des comptes consacrés à un organisme (liste relue à la main : `controles_organismes.json`).

    Les pages ont été repérées par le plan du site officiel (le moteur de recherche est interdit aux robots) puis
    triées : seuls les rapports d'observations, rattachés sans ambiguïté à un organisme du référentiel, sont gardés."""
    items = json.loads(liste.read_text(encoding="utf-8"))
    ok = ko = 0
    for i, it in enumerate(items, start=1):
        meta = DocMeta(url=it["pdf"], title=f"Cour des comptes - {it['titre']} ({it['date'][:4]})",
                       publisher="Cour des comptes", doc_type="CC_ORGANISME", published_at=date.fromisoformat(it["date"]))
        known = conn.execute("select 1 from documents where url=%s", (meta.url,)).fetchone()
        try:
            doc_id = ingest_pdf(conn, meta)
            ok += 1
            log(f"[{i}/{len(items)}] {'déjà là' if known else 'ingéré '} doc {doc_id} : {meta.title[:90]}")
        except Exception as e:
            ko += 1
            log(f"[{i}/{len(items)}] ÉCHEC {it['pdf'].rsplit('/', 1)[-1]} : {type(e).__name__}: {e}")
        if not known:
            time.sleep(delay)
    return dict(ok=ok, echecs=ko)
