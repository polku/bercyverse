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
    # la Cour coupe parfois les connexions après une série de requêtes : trois essais espacés (30 s puis 90 s)
    for attente in (30, 90, None):
        try:
            r = httpx.get(url, headers=_H, follow_redirects=True, timeout=40)
            r.raise_for_status()
            return r
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            if attente is None or (isinstance(e, httpx.HTTPStatusError) and e.response.status_code < 500
                                   and e.response.status_code != 429):
                raise
            time.sleep(attente)
    raise AssertionError("inaccessible")


_MOIS = {m: i + 1 for i, m in enumerate(["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
                                          "septembre", "octobre", "novembre", "décembre"])}


def date_depot_senat(h: str) -> date | None:
    """« … annexe 15, déposé le 24 novembre 2025 » sur la page HTML d'un rapport du Sénat."""
    t = htmllib.unescape(re.sub(r"<[^>]+>", " ", h))
    m = re.search(r"déposé le\s+(\d{1,2})(?:er)?\s+(\w+)\s+(\d{4})", t, re.I)
    if not m or m.group(2).lower() not in _MOIS:
        return None
    return date(int(m.group(3)), _MOIS[m.group(2).lower()], int(m.group(1)))


def dater_senat(conn: psycopg.Connection, log=print) -> int:
    """Date de dépôt des synthèses du Sénat sans date, lue sur la page du rapport (…-syn.pdf → ….html)."""
    n = 0
    for i, url in list(conn.execute(
            "select id, url from documents where published_at is null and url ~ '^https://www\\.senat\\.fr/rap/.*-syn\\.pdf$'")):
        page = re.sub(r"-syn\.pdf$", ".html", url)
        try:
            d = date_depot_senat(_get(page).text)
        except (httpx.HTTPError, ValueError) as e:
            log(f"  {page} : {e}")
            continue
        if d:
            conn.execute("update documents set published_at=%s where id=%s", (d, i))
            n += 1
        else:
            log(f"  {page} : date de dépôt introuvable")
    return n


_SIGLES_GENERIQUES = {"gip", "gie", "epa", "epic", "epst", "epscp", "aai", "api"}


def organismes_jetons(conn: psycopg.Connection) -> dict[str, tuple[str, frozenset[str], str | None]]:
    """slug -> (nom, mots du nom hors sigle, sigle normalisé s'il est exploitable)."""
    out = {}
    lignes = list(conn.execute("select slug, name from organismes where kind <> 'categorie'"))
    sigles = [jetons(split_sigle(n)[0] or "") for _, n in lignes]
    compte: dict[str, int] = {}
    for s in sigles:
        if len(s) == 1:
            compte[s[0]] = compte.get(s[0], 0) + 1
    for (slug, name), sg in zip(lignes, sigles):
        _, rest = split_sigle(name)
        t = frozenset(jetons(rest))
        # sigle d'un seul mot, d'au moins 3 lettres, propre à un seul organisme et non générique (« GIP »)
        sigle = sg[0] if len(sg) == 1 and len(sg[0]) >= 3 and not sg[0].isdigit() and compte[sg[0]] == 1 \
            and sg[0] not in _SIGLES_GENERIQUES else None
        if len(t) >= 2 or sigle:
            out[slug] = (name, t, sigle)
    return out


def correspond(slug_page: str, orgs: dict[str, tuple[str, frozenset[str], str | None]]) -> str | None:
    """Organisme visé par une page de la Cour, d'après son adresse (filtrage mécanique, sans interprétation) :
    - tous les mots du nom figurent dans l'adresse et en forment au moins les trois quarts ;
    - ou le sigle y figure, accompagné d'au moins deux mots du nom (un seul si le sigle a 4 lettres ou plus),
      pour écarter les homonymes (« Saint-Genès » n'est pas le GENES, « 15-25 ans » n'est pas l'ANS)."""
    s = {t for t in jetons(slug_page) if t not in _BRUIT and not re.fullmatch(r"\d{4}", t)}
    if not s:
        return None
    meilleur, score = None, 0.0
    for o, (_, t, sigle) in orgs.items():
        if len(t) >= 2 and t <= s and len(t) / len(s) >= 0.75:
            sc = 1 + len(t) / len(s)
        elif sigle and sigle in s and len(t & s) >= (1 if len(sigle) >= 4 else 2):
            sc = len(t & s) / max(1, len(t))
        else:
            continue
        if sc > score:
            meilleur, score = o, sc
    return meilleur


def pages_cc() -> list[str]:
    t = _get(SITEMAP_CC).text
    return [u for u in re.findall(r"<loc>(https://www\.ccomptes\.fr/fr/publications/[^<?]+)</loc>", t)]


# Ni rapport de contrôle ni constats : réponses des contrôlés, communiqués, et décisions juridictionnelles
# (arrêts, jugements : gestion de fait, comptes des comptables publics).
_ANNEXE = ("reponse", "communique", "synthese", "annexe", "lettre", "arret", "jugement", "ordonnance", "decision")
_FICHIER_EXCLU = re.compile(r"(?:^|[-_/])(?:rep|reponse|arret|jugement|ano)(?:[-_.]|$)", re.I)


def document_principal(h: str) -> str | None:
    """Lien du rapport lui-même (page `/fr/documents/N` ou PDF direct) : la page en liste aussi les réponses et le
    communiqué, distingués par l'attribut `data-document` (« Observations définitives », « Réponse du directeur… »).
    Le rapport complet passe avant un référé publié sur la même page."""
    candidats = []
    for tag in re.finditer(r'<a\b[^>]*href="(/fr/documents/\d+|/sites/default/files/[^"]+\.pdf)"[^>]*>', h):
        lib = re.search(r'data-document="([^"]*)"', tag.group(0))
        if not lib:
            continue
        l = " ".join(jetons(htmllib.unescape(lib.group(1))))
        if not any(a in l for a in _ANNEXE):
            candidats.append((0 if ("observations" in l or "rapport" in l) else 1, tag.group(1)))
    return min(candidats, key=lambda c: c[0])[1] if candidats else None


def pdf_du_document(h: str) -> str | None:
    """Premier PDF cité par une page de document (visionneuse HTML qui embarque le fichier)."""
    m = re.search(r'["\'](/sites/default/files/[^"\']+\.pdf)["\']', h)
    return m.group(1) if m else None


def lire_page_cc(url: str) -> dict | None:
    h = _get(url).text
    # mise en page actuelle : le rapport, désigné par son libellé, est derrière une page /fr/documents/N ;
    # les liens directs vers des PDF (anciennes pages) ne servent qu'à défaut
    doc = document_principal(h)
    if doc:
        pdf = doc if doc.endswith(".pdf") else pdf_du_document(_get("https://www.ccomptes.fr" + doc).text)
        pdfs = [pdf] if pdf and not _FICHIER_EXCLU.search(pdf.rsplit("/", 1)[-1].removesuffix(".pdf")) else []
    elif re.search(r'data-document="', h):
        pdfs = []  # la page ne propose que des arrêts, réponses ou communiqués
    else:
        pdfs = [p for p in dict.fromkeys(re.findall(r'href="(/sites/default/files/[^"]+\.pdf)"', h))
                if not _FICHIER_EXCLU.search(p.rsplit("/", 1)[-1].removesuffix(".pdf"))]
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


def decouvrir(conn: psycopg.Connection, simulation: bool = False, log=print) -> list[Trouve]:
    """Nouveaux documents (absents de la base) : rapports par organisme de la Cour, NEB, synthèses du Sénat."""
    vus = json.loads(VUS.read_text(encoding="utf-8")) if VUS.exists() else {}
    # « sans_pdf » venait d'une lecture qui ignorait les liens /fr/documents/N : ces pages sont relues
    connus = {u for (u,) in conn.execute("select url from documents")}
    # une page dont le PDF n'a pas pu être ingéré (coupure du site) est relue à la veille suivante
    vus = {u: v for u, v in vus.items()
           if v.get("statut") != "sans_pdf" and not (v.get("pdf") and v["pdf"] not in connus)}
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
        vus[page] = dict(statut="sans_document" if not p else "lue", date=date.today().isoformat())
        if p and (p["date"] is None or p["date"].year < DEPUIS):
            vus[page]["statut"] = "ancien_ou_sans_date"
            p = None
        if p and p["pdf"] not in connus:
            vus[page]["pdf"] = p["pdf"]
            an = f" ({p['date'].year})" if p["date"] else ""
            meta = DocMeta(url=p["pdf"], title=f"Cour des comptes - {p['titre']}{an}", publisher="Cour des comptes",
                           doc_type="CC_ORGANISME", published_at=p["date"])
            trouves.append(Trouve("Cour des comptes (organisme)", meta.title or "", p["pdf"], o, None, meta))
        time.sleep(2.0)  # ménager le site (coupures observées à 1 s)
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
    trouves = decouvrir(conn, simulation, log)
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
        n = dater_senat(conn, log)
        if n:
            log(f"{n} synthèse(s) du Sénat datée(s) d'après leur page.")
    suivant = exercice_suivant_publie()
    if suivant:
        log(f"Note : le dossier du PLF suivant est publié ({suivant}). Il sort du périmètre 2026 : non ingéré.")
    return dict(nouveaux=len(trouves), ingeres=ingeres, suivant=suivant)
