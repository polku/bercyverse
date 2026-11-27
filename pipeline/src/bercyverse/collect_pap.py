"""Collecte des PAP (projets annuels de performances) du PLF depuis le dossier législatif
de l'Assemblée nationale. Source publique, sans protection anti-robot."""

import re
import time
from urllib.parse import unquote

import httpx
import psycopg

from .ingest import USER_AGENT, DocMeta, ingest_pdf

DOSSIER_URL = "https://www.assemblee-nationale.fr/dyn/17/dossiers/PLF_{year}"
_PAP_LINK = re.compile(r'(?:https?:)?//[^"\'\s<>]*PAP%d_[^"\'\s<>]*\.pdf')


def list_pap_urls(year: int) -> list[str]:
    r = httpx.get(DOSSIER_URL.format(year=year), headers={"User-Agent": USER_AGENT},
                  follow_redirects=True, timeout=40)
    r.raise_for_status()
    urls = {u if u.startswith("http") else "https:" + u
            for u in re.findall(_PAP_LINK.pattern % year, r.text)}
    # http -> https pour les liens de l'ancien sous-domaine
    return sorted(u.replace("http://", "https://", 1) for u in urls)


def title_from_url(url: str, year: int) -> str:
    """…/PAP2026_BG_Economie_DB.pdf -> « PAP 2026 - Budget général - Economie »."""
    name = unquote(url.rsplit("/", 1)[-1]).removesuffix(".pdf")
    m = re.match(rf"PAP{year}_(BG|BA|CS_CAS|CS_CCF|CS_CCO|CS_COM|CS)_(.+)$", name)
    if not m:
        return f"PAP {year} - {name}"
    kind = {"BG": "Budget général", "BA": "Budget annexe", "CS_CAS": "Compte d'affectation spéciale",
            "CS_CCF": "Compte de concours financiers", "CS_CCO": "Compte de commerce",
            "CS_COM": "Compte d'opérations monétaires", "CS": "Compte spécial"}[m.group(1)]
    rest = re.sub(r"_[A-Z]{2}$", "", m.group(2)).replace("_", " ")  # retire le code de mission
    return f"PAP {year} - {kind} - {rest}"


def collect(conn: psycopg.Connection, year: int, delay: float = 1.5, log=print) -> tuple[int, int]:
    urls = list_pap_urls(year)
    ok = failed = 0
    for i, url in enumerate(urls, start=1):
        known = conn.execute("select 1 from documents where url = %s", (url,)).fetchone()
        try:
            doc_id = ingest_pdf(conn, DocMeta(
                url=url, title=title_from_url(url, year),
                publisher="Assemblée nationale (annexe au PLF)", doc_type="PAP"))
            log(f"[{i}/{len(urls)}] {'déjà là' if known else 'ingéré '} doc {doc_id} : {title_from_url(url, year)}")
            ok += 1
        except Exception as e:  # une erreur sur un fichier ne doit pas arrêter la collecte
            log(f"[{i}/{len(urls)}] ÉCHEC {url.rsplit('/', 1)[-1]} : {type(e).__name__}: {e}")
            failed += 1
        if not known:
            time.sleep(delay)
    return ok, failed
