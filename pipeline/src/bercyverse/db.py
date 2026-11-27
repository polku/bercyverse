"""Connexion PostgreSQL et application du schéma."""

import os
from importlib import resources

import psycopg
from pgvector.psycopg import register_vector

# PostgreSQL local (cluster 17, port 5433), authentification par socket Unix.
DEFAULT_DSN = "host=/var/run/postgresql port=5433 dbname=bercyverse"


def connect() -> psycopg.Connection:
    conn = psycopg.connect(os.environ.get("BERCYVERSE_DSN", DEFAULT_DSN), autocommit=True)
    register_vector(conn)
    return conn


def apply_schema(conn: psycopg.Connection) -> None:
    sql = resources.files("bercyverse").joinpath("schema.sql").read_text(encoding="utf-8")
    conn.execute(sql)
