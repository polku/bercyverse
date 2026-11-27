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


def download(url: str) -> tuple[Path, str]:
    """Télécharge `url` dans data/raw/ et renvoie (chemin, sha256)."""
    raw = DATA_DIR / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    dest = raw / _safe_name(url)
    h = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=60,
                      headers={"User-Agent": USER_AGENT}) as r:
        r.raise_for_status()
        with dest.open("wb") as f:
            for chunk in r.iter_bytes():
                h.update(chunk)
                f.write(chunk)
    return dest, h.hexdigest()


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
