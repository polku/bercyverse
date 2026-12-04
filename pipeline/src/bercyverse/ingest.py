"""Téléchargement d'un PDF, extraction page par page, enregistrement en base."""

import hashlib
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx
import psycopg
from pypdf import PdfReader

DATA_DIR = Path(os.environ.get("BERCYVERSE_DATA", Path(__file__).resolve().parents[2] / "data"))
USER_AGENT = "bercyverse-corpus/0.1 (collecte de documents publics)"


@dataclass
class DocMeta:
    url: str
    title: str | None = None
    publisher: str | None = None
    doc_type: str | None = None
    published_at: date | None = None


def _safe_name(url: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", url.split("//", 1)[-1])[-120:]


def _est_pdf(path: Path) -> bool:
    with path.open("rb") as f:
        return f.read(5) == b"%PDF-"


def _complet(path: Path) -> bool:
    """Un PDF se termine par « %%EOF » (à quelques octets près) ; sinon le serveur a coupé la transmission."""
    with path.open("rb") as f:
        f.seek(max(0, path.stat().st_size - 1024))
        return b"%%EOF" in f.read()


def download(url: str, essais: int = 6) -> tuple[Path, str]:
    """Télécharge `url` dans data/raw/ et renvoie (chemin, sha256).

    Certains serveurs coupent les gros fichiers en cours de route : on reprend là où le flux s'est arrêté (requête
    partielle) jusqu'à obtenir un PDF complet, sinon on lève une erreur plutôt que d'indexer un document tronqué."""
    raw = DATA_DIR / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    dest = raw / _safe_name(url)
    dest.unlink(missing_ok=True)
    for _ in range(essais):
        deja = dest.stat().st_size if dest.exists() else 0
        headers = {"User-Agent": USER_AGENT} | ({"Range": f"bytes={deja}-"} if deja else {})
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=60, headers=headers) as r:
                r.raise_for_status()
                if deja and r.status_code != 206:  # reprise refusée : on repart de zéro
                    deja = 0
                with dest.open("ab" if deja else "wb") as f:
                    for chunk in r.iter_bytes():
                        f.write(chunk)
        except httpx.TransportError:
            pass
        if dest.exists() and dest.stat().st_size and (not _est_pdf(dest) or _complet(dest)):
            break
    if _est_pdf(dest) and not _complet(dest):
        raise OSError(f"téléchargement incomplet après {essais} essais : {url}")
    return dest, hashlib.sha256(dest.read_bytes()).hexdigest()


def extract_pages(path: Path) -> list[str]:
    reader = PdfReader(path)
    return [(p.extract_text() or "").replace("\x00", "") for p in reader.pages]


def ingest_pdf(conn: psycopg.Connection, meta: DocMeta) -> int:
    """Ingère un PDF. Idempotent : une URL déjà connue n'est pas retraitée."""
    row = conn.execute("select id from documents where url = %s", (meta.url,)).fetchone()
    if row:
        return row[0]

    path, sha = download(meta.url)
    twin = conn.execute("select id from documents where sha256 = %s", (sha,)).fetchone()
    if twin:  # même contenu déjà indexé sous une autre URL : on ne le stocke pas deux fois
        path.unlink(missing_ok=True)
        return twin[0]
    pages = extract_pages(path)
    with conn.transaction():
        doc_id = conn.execute(
            """insert into documents (url, title, publisher, doc_type, published_at,
                                      sha256, local_path, n_pages)
               values (%s, %s, %s, %s, %s, %s, %s, %s) returning id""",
            (meta.url, meta.title, meta.publisher, meta.doc_type, meta.published_at,
             sha, str(path.relative_to(DATA_DIR)), len(pages)),
        ).fetchone()[0]
        with conn.cursor() as cur:
            cur.executemany(
                "insert into pages (document_id, page_no, text) values (%s, %s, %s)",
                [(doc_id, i, t) for i, t in enumerate(pages, start=1)],
            )
    return doc_id


def ingest_local_pdf(conn: psycopg.Connection, path: Path, meta: DocMeta) -> int:
    """Ingère un PDF déjà présent sur disque (téléchargé à la main). `meta.url` = URL officielle de la source."""
    row = conn.execute("select id from documents where url = %s", (meta.url,)).fetchone()
    if row:
        return row[0]
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    twin = conn.execute("select id from documents where sha256 = %s", (sha,)).fetchone()
    if twin:
        return twin[0]
    pages = extract_pages(path)
    with conn.transaction():
        doc_id = conn.execute(
            """insert into documents (url, title, publisher, doc_type, published_at,
                                      sha256, local_path, n_pages)
               values (%s, %s, %s, %s, %s, %s, %s, %s) returning id""",
            (meta.url, meta.title, meta.publisher, meta.doc_type, meta.published_at,
             sha, str(path.resolve().relative_to(DATA_DIR)), len(pages)),
        ).fetchone()[0]
        with conn.cursor() as cur:
            cur.executemany(
                "insert into pages (document_id, page_no, text) values (%s, %s, %s)",
                [(doc_id, i, t) for i, t in enumerate(pages, start=1)],
            )
    return doc_id
