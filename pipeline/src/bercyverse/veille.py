"""Veille des rapports de contrôle : repère et ingère les nouveaux rapports de la Cour des comptes et du Sénat.

Sources autorisées (accord de l'utilisateur) : ccomptes.fr et senat.fr uniquement. Lecture par plan du site (pas de
moteur de recherche, interdit aux robots), jamais d'URL à paramètres. Un rapport de la Cour n'est retenu que si le nom
de sa page correspond à un organisme du référentiel : filtrage mécanique, sans interprétation.

Cette commande ne fait pas l'extraction des constats (étape par sous-agents, puis validation mécanique) : elle écrit
la liste des documents à traiter.
"""
from __future__ import annotations

import html as htmllib
import json
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import date

import httpx
import psycopg

from .collect_controles import SENAT_DOSSIER, cc_neb_urls, cc_title, senat_annexes
from .ingest import DATA_DIR, USER_AGENT, DocMeta, ingest_pdf
from .referentiel import split_sigle

DOMAINES = ("www.ccomptes.fr", "www.senat.fr")
SITEMAP_CC = "https://www.ccomptes.fr/sitemap_publication/sitemap.xml"
VUS = DATA_DIR / "raw" / "veille_vus.json"  # pages de la Cour déjà lues : {url: {statut, date}}
_H = {"User-Agent": USER_AGENT}
_STOP = {"le", "la", "les", "l", "de", "du", "des", "d", "et", "en", "au", "aux", "a", "pour", "sur", "un", "une"}
_BRUIT = {"enquete", "enquetes", "exercice", "exercices", "controle", "gestion"}
DEPUIS = 2022  # rapports plus anciens : organismes souvent fusionnés ou transformés, hors périmètre


def jetons(s: str) -> list[str]:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return [t for t in re.split(r"[^a-z0-9]+", s) if t and t not in _STOP]


def _get(url: str) -> httpx.Response:
    from urllib.parse import urlparse

    if urlparse(url).netloc not in DOMAINES or "?" in url:
        raise ValueError(f"source non autorisée : {url}")
    r = httpx.get(url, headers=_H, follow_redirects=True, timeout=40)
    r.raise_for_status()
    return r


def organismes_jetons(conn: psycopg.Connection) -> dict[str, tuple[str, frozenset[str]]]:
    out = {}
    for slug, name in conn.execute("select slug, name from organismes where kind <> 'categorie'"):
        _, rest = split_sigle(name)
        t = frozenset(jetons(rest))
        if len(t) >= 2:
            out[slug] = (name, t)
    return out


def correspond(slug_page: str, orgs: dict[str, tuple[str, frozenset[str]]]) -> str | None:
    """Organisme dont tous les mots du nom figurent dans l'adresse de la page, et qui en forment au moins les trois quarts."""
    s = {t for t in jetons(slug_page) if t not in _BRUIT and not re.fullmatch(r"\d{4}", t)}
    meilleur, score = None, 0.0
    for o, (_, t) in orgs.items():
        if t <= s and len(t) / max(1, len(s)) >= 0.75 and len(t) / len(s) > score:
            meilleur, score = o, len(t) / len(s)
    return meilleur


def pages_cc() -> list[str]:
    t = _get(SITEMAP_CC).text
    return [u for u in re.findall(r"<loc>(https://www\.ccomptes\.fr/fr/publications/[^<?]+)</loc>", t)]


def lire_page_cc(url: str) -> dict | None:
    h = _get(url).text
    pdfs = [p for p in dict.fromkeys(re.findall(r'href="(/sites/default/files/[^"]+\.pdf)"', h))
            if "reponse" not in p.lower() and "réponse" not in p.lower()]
    if not pdfs:
        return None
    t = re.search(r"<title>(.*?)</title>", h, re.S)
    titre = re.sub(r"\s+", " ", htmllib.unescape(t.group(1))).strip().removesuffix("| Cour des comptes").strip() if t else url
    d = re.search(r'(?:article:published_time|datePublished)["\']?[^>]*?(\d{4}-\d{2}-\d{2})', h) or re.search(r"/files/(\d{4})-(\d{2})/", pdfs[0])
    pub = None
    if d:
        g = d.groups()
        try:
            pub = date.fromisoformat(g[0]) if len(g) == 1 else date(int(g[0]), int(g[1]), 1)
        except ValueError:
            pub = None
    return dict(pdf="https://www.ccomptes.fr" + pdfs[0], titre=titre, date=pub)


@dataclass
class Trouve:
    source: str
    titre: str
    url: str
    organisme: str | None
    taille_ko: int | None
    meta: DocMeta


def _taille(url: str) -> int | None:
    try:
        r = httpx.head(url, headers=_H, follow_redirects=True, timeout=30)
        n = int(r.headers.get("content-length", 0))
        return n // 1024 or None
    except (httpx.HTTPError, ValueError):
        return None


def decouvrir(conn: psycopg.Connection, log=print) -> list[Trouve]:
    """Nouveaux documents (absents de la base) : rapports par organisme de la Cour, NEB, synthèses du Sénat."""
    vus = json.loads(VUS.read_text(encoding="utf-8")) if VUS.exists() else {}
    connus = {u for (u,) in conn.execute("select url from documents")}
    trouves: list[Trouve] = []
    orgs = organismes_jetons(conn)

    for page in pages_cc():
        if page in vus:
            continue
        o = correspond(page.rsplit("/", 1)[-1], orgs)
        if not o:
            continue
        try:
            p = lire_page_cc(page)
        except (httpx.HTTPError, ValueError) as e:
            log(f"  page illisible {page} : {e}")
            continue
        vus[page] = dict(statut="sans_pdf" if not p else "lue", date=date.today().isoformat())
        if p and (p["date"] is None or p["date"].year < DEPUIS):
            vus[page]["statut"] = "ancien_ou_sans_date"
            p = None
        if p and p["pdf"] not in connus:
            an = f" ({p['date'].year})" if p["date"] else ""
            meta = DocMeta(url=p["pdf"], title=f"Cour des comptes - {p['titre']}{an}", publisher="Cour des comptes",
                           doc_type="CC_ORGANISME", published_at=p["date"])
            trouves.append(Trouve("Cour des comptes (organisme)", meta.title or "", p["pdf"], o, None, meta))
        time.sleep(1.0)
    if not simulation:
        VUS.parent.mkdir(parents=True, exist_ok=True)
        VUS.write_text(json.dumps(vus, ensure_ascii=False, indent=1), encoding="utf-8")

    for u in cc_neb_urls():
        if u not in connus:
            meta = DocMeta(url=u, title=cc_title(u), publisher="Cour des comptes", doc_type="NEB")
            trouves.append(Trouve("Cour des comptes (NEB)", meta.title or "", u, None, None, meta))
    for _, titre, pdf in senat_annexes():
        if pdf not in connus:
            meta = DocMeta(url=pdf, title=f"Sénat - Rapport spécial PLF 2026 (synthèse) - {titre}",
                           publisher="Sénat - commission des finances", doc_type="SENAT_SYN")
            trouves.append(Trouve("Sénat (rapport spécial)", meta.title or "", pdf, None, None, meta))
    for t in trouves:
        t.taille_ko = _taille(t.url)
    return trouves


def exercice_suivant_publie() -> str | None:
    """Signale, sans l'ingérer, le dossier du PLF suivant : il sort du périmètre 2026 du projet."""
    m = re.search(r"pjlf(\d{4})_com", SENAT_DOSSIER)
    if not m:
        return None
    suivant = SENAT_DOSSIER.replace(m.group(1), str(int(m.group(1)) + 1))
    try:
        r = httpx.head(suivant, headers=_H, follow_redirects=True, timeout=30)
        return suivant if r.status_code == 200 else None
    except httpx.HTTPError:
        return None


def veille(conn: psycopg.Connection, simulation: bool = False, delai: float = 1.2, log=print) -> dict:
    trouves = decouvrir(conn, log)
    log(f"{len(trouves)} document(s) nouveau(x) :")
    for t in trouves:
        log(f"  - {t.source} | {t.titre[:90]} | {t.taille_ko or '?'} Ko | {t.url}")
    ingeres: list[int] = []
    if not simulation:
        for t in trouves:
            try:
                ingeres.append(ingest_pdf(conn, t.meta))
            except Exception as e:  # une erreur sur un fichier n'arrête pas la veille
                log(f"  ÉCHEC {t.url.rsplit('/', 1)[-1]} : {type(e).__name__}: {e}")
            time.sleep(delai)
    suivant = exercice_suivant_publie()
    if suivant:
        log(f"Note : le dossier du PLF suivant est publié ({suivant}). Il sort du périmètre 2026 : non ingéré.")
    return dict(nouveaux=len(trouves), ingeres=ingeres, suivant=suivant)
