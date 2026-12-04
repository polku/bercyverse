"""Collecte des RAP (rapports annuels de performances) annexés au projet de loi relatif aux résultats de la gestion,
depuis le dossier législatif de l'Assemblée nationale. Un RAP par mission : crédits votés et consommés, objectifs,
indicateurs (cible et résultat). Source publique, sans protection anti-robot ; téléchargement poli et idempotent.
"""

import re
import time
from urllib.parse import unquote

import httpx
import psycopg

from .ingest import USER_AGENT, DocMeta, ingest_pdf

# Projet de loi relatif aux résultats de la gestion et portant approbation des comptes de l'année 2025 (n° 2694)
DOSSIERS = {2025: "https://www.assemblee-nationale.fr/dyn/17/dossiers/DLR5L17N54196"}
_LIEN = re.compile(r'(?:https?://www\.assemblee-nationale\.fr)?/dyn/(?:dyn/)?contenu/visualisation/\d+/file/[^"\'<> ]+?\.pdf')
# documents du dossier qui ne sont pas des RAP (compte général, balance, avis du HCFP, rapports de présentation…)
_PAS_RAP = re.compile(r"PLRG|HCFP|Compte g[ée]n[ée]ral|Rapport", re.I)


def list_rap_urls(annee: int) -> list[str]:
    html = httpx.get(DOSSIERS[annee], headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=60).text
    urls = {u if u.startswith("http") else "https://www.assemblee-nationale.fr" + u for u in _LIEN.findall(html)}
    return sorted(u.replace("/dyn/dyn/", "/dyn/") for u in urls if not _PAS_RAP.search(unquote(u.rsplit("/", 1)[-1])))


def titre(url: str, annee: int) -> str:
    """…/Travail_emploi_TB.pdf -> « RAP 2025 - Travail emploi »."""
    nom = unquote(url.rsplit("/", 1)[-1]).removesuffix(".pdf")
    return f"RAP {annee} - " + re.sub(r"_[A-Z]{2}$", "", nom).replace("_", " ")


def collect(conn: psycopg.Connection, annee: int, delay: float = 1.5, log=print) -> tuple[int, int]:
    urls = list_rap_urls(annee)
    ok = echecs = 0
    for i, url in enumerate(urls, start=1):
        connu = conn.execute("select 1 from documents where url = %s", (url,)).fetchone()
        try:
            doc_id = ingest_pdf(conn, DocMeta(url=url, title=titre(url, annee),
                                              publisher="Assemblée nationale (annexe au projet de loi de résultats)",
                                              doc_type="RAP"))
            ok += 1
            log(f"[{i}/{len(urls)}] {'déjà là' if connu else 'ingéré '} doc {doc_id} : {titre(url, annee)}")
        except Exception as e:  # une erreur sur un fichier ne doit pas arrêter la collecte
            echecs += 1
            log(f"[{i}/{len(urls)}] ÉCHEC {url.rsplit('/', 1)[-1]} : {type(e).__name__}: {e}")
        if not connu:
            time.sleep(delay)
    return ok, echecs
