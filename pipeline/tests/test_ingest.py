from pathlib import Path

import pytest

from bercyverse import db, ingest
from bercyverse.ingest import DocMeta, ingest_pdf

URL = "https://exemple.test/rapport-test.pdf"


@pytest.fixture
def conn():
    c = db.connect()
    db.apply_schema(c)
    c.execute("delete from documents where url = %s", (URL,))
    yield c
    c.execute("delete from documents where url = %s", (URL,))
    c.close()


def test_schema_is_idempotent(conn):
    db.apply_schema(conn)  # deuxième application : ne doit pas échouer


def test_ingest_stores_pages_and_is_idempotent(conn, monkeypatch, tmp_path):
    monkeypatch.setattr(ingest, "DATA_DIR", tmp_path)
    calls = []

    def fake_download(url):
        calls.append(url)
        p = tmp_path / "raw" / "rapport.pdf"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"%PDF-fake")
        return p, "abc123"

    monkeypatch.setattr(ingest, "download", fake_download)
    monkeypatch.setattr(ingest, "extract_pages", lambda p: ["page un", "page deux"])

    first = ingest_pdf(conn, DocMeta(url=URL, title="Test", publisher="Cour des comptes"))
    second = ingest_pdf(conn, DocMeta(url=URL))

    assert first == second
    assert len(calls) == 1  # pas de second téléchargement
    rows = conn.execute(
        "select page_no, text from pages where document_id = %s order by page_no", (first,)
    ).fetchall()
    assert rows == [(1, "page un"), (2, "page deux")]
    assert Path(
        conn.execute("select local_path from documents where id = %s", (first,)).fetchone()[0]
    ) == Path("raw/rapport.pdf")


def test_same_content_under_another_url_is_not_duplicated(conn, monkeypatch, tmp_path):
    other = "https://exemple.test/miroir/rapport-test.pdf"
    monkeypatch.setattr(ingest, "DATA_DIR", tmp_path)

    def fake_download(url):
        p = tmp_path / "raw" / ("a.pdf" if url == URL else "b.pdf")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"%PDF-fake")
        return p, "meme-empreinte-test"

    monkeypatch.setattr(ingest, "download", fake_download)
    monkeypatch.setattr(ingest, "extract_pages", lambda p: ["page"])
    try:
        a = ingest_pdf(conn, DocMeta(url=URL))
        b = ingest_pdf(conn, DocMeta(url=other))
        assert a == b
        assert not (tmp_path / "raw" / "b.pdf").exists()
    finally:
        conn.execute("delete from documents where sha256 = 'meme-empreinte-test'")
