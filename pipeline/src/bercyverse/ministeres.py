"""Normalisation des libellés de tutelle en ministères « par domaine » (table de correspondance versionnée)."""

import csv
import re
from pathlib import Path

import psycopg

CSV = Path(__file__).resolve().parents[2] / "referentiel" / "ministeres.csv"


def _k(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def table(path: Path = CSV) -> dict[str, list[str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return {_k(r["libelle_brut"]): r["ministeres"].split("|") for r in csv.DictReader(f, delimiter=";")}


def build(conn: psycopg.Connection, path: Path = CSV) -> dict:
    """Remplit tutelles_ministeres. Un libellé absent de la table est une erreur (jamais deviné)."""
    tb = table(path)
    rows = conn.execute("select id, tutelle from tutelles").fetchall()
    manquants = sorted({t for _, t in rows if _k(t) not in tb})
    if manquants:
        return dict(ok=False, manquants=manquants)
    with conn.transaction():
        conn.execute("delete from tutelles_ministeres")
        for tid, t in rows:
            for m in tb[_k(t)]:
                conn.execute("insert into tutelles_ministeres values (%s,%s) on conflict do nothing", (tid, m))
    n = conn.execute("select count(*), count(distinct ministere) from tutelles_ministeres").fetchone()
    return dict(ok=True, liens=n[0], ministeres=n[1])
