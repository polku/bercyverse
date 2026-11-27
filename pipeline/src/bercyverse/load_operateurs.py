"""Chargement du CSV « jaune opérateurs de l'État » (PLF) dans operateurs_plf."""

import csv
import hashlib
import io
import re
from pathlib import Path

import psycopg

from . import ingest

_PROG = re.compile(r"^\s*(\d+)\s*[–-]\s*(.+?)\s*$")


def _split_programme(cell: str) -> tuple[str | None, int | None, str | None]:
    """« Mission\\n172 – Libellé » -> (mission, 172, libellé)."""
    parts = [p.strip() for p in cell.replace("\r", "").split("\n") if p.strip()]
    if not parts:
        return None, None, None
    mission = parts[0]
    for p in parts[1:]:
        m = _PROG.match(p)
        if m:
            return mission, int(m.group(1)), m.group(2)
    return mission, None, " ".join(parts[1:]) or None


def load_operateurs_csv(conn: psycopg.Connection, path: Path, url: str, title: str) -> tuple[int, int]:
    """Renvoie (document_id, nombre de lignes insérées). Rejouable : ne duplique pas."""
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    text = data.decode("cp1252")  # le fichier source n'est pas en UTF-8
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=";"))
    header, body = rows[0], rows[1:]
    if len(header) != 5:
        raise ValueError(f"Colonnes inattendues : {header}")

    with conn.transaction():
        doc_id = conn.execute(
            """insert into documents (url, title, publisher, doc_type, sha256, local_path)
               values (%s, %s, 'Ministères économiques et financiers', 'jeu_de_donnees', %s, %s)
               on conflict (url) do update set sha256 = excluded.sha256
               returning id""",
            (url, title, sha, str(path.relative_to(ingest.DATA_DIR))),
        ).fetchone()[0]
        n = 0
        with conn.cursor() as cur:
            for i, r in enumerate(body, start=1):
                if not r or not r[0].strip():
                    continue
                mission, code, label = _split_programme(r[3])
                # Ligne « membre » : col. 0 = catégorie, col. 1 = organisme. Sinon col. 0 = organisme.
                member = r[1].strip()
                name, member_of = (member, r[0].strip()) if member else (r[0].strip(), None)
                cur.execute(
                    """insert into operateurs_plf
                         (document_id, row_no, plf_year, name, member_of, statut, mission,
                          programme_code, programme_label)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       on conflict (document_id, row_no) do nothing""",
                    (doc_id, i, int(r[4]), name, member_of, r[2].strip() or None,
                     mission, code, label),
                )
                n += cur.rowcount
    return doc_id, n
