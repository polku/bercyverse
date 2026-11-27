"""Taxes affectées aux opérateurs (jaune, p. 66) : prévision 2025 et PLF 2026, en euros.

Les montants aplatis par le PDF (`424 252 380 000`) sont ambigus : on énumère toutes les découpes en deux nombres et on
ne retient que la combinaison qui reproduit les deux « Total général » du tableau, à condition qu'elle soit unique.
Un nom d'opérateur non reconnu dans le référentiel est signalé, jamais deviné.
"""

import itertools
import re
from dataclasses import dataclass

import psycopg

from .extract_validate import _segmentations
from .remunerations import known_names
from .referentiel import key, split_sigle


@dataclass
class Ligne:
    nom: str
    options: list[tuple[int, int]]
    extrait: str
    oid: int | None = None


def parse(text: str, names: dict[str, int]) -> tuple[list[Ligne], tuple[int, int] | None]:
    lignes: list[Ligne] = []
    total = None
    started = False
    for raw in text.split("\n"):
        l = " ".join(raw.split())
        if not started:
            started = l == "l’opérateur"  # fin de l'en-tête du tableau
            continue
        m = re.match(r"^Total général ((?:\d+ ?)+)$", l)
        if m:
            opts = _segmentations(m.group(1).split(), 2)
            total = opts[0] if len(opts) == 1 else None
            break
        toks = l.split()
        i = len(toks)
        while i > 0 and toks[i - 1].isdigit():
            i -= 1
        nom, nums = " ".join(toks[:i]), toks[i:]
        if not nom or not nums:
            continue
        # un chiffre isolé fait parfois partie du nom (« Agences de l'eau » n'en a pas ; garde-fou : ≥ 2 jetons)
        opts = [tuple(o) for o in _segmentations(nums, 2)]
        if opts:
            lignes.append(Ligne(nom, opts, l))
    for lg in lignes:
        lg.nom = lg.nom.replace("’", "'")
        lg.oid = names.get(key(lg.nom)) or names.get(key(split_sigle(lg.nom)[1] or lg.nom))
    return lignes, total


def solve(lignes: list[Ligne], total: tuple[int, int]) -> list[tuple[int, int]] | None:
    """Combinaison unique dont les sommes valent le total (colonne par colonne)."""
    sols = [c for c in itertools.product(*[lg.options for lg in lignes])
            if sum(x[0] for x in c) == total[0] and sum(x[1] for x in c) == total[1]]
    return sols[0] if len(sols) == 1 else None


def load(conn: psycopg.Connection, doc: int, page: int = 66) -> dict:
    (text,) = conn.execute("select text from pages where document_id=%s and page_no=%s", (doc, page)).fetchone()
    lignes, total = parse(text, known_names(conn))
    if total is None:
        return dict(ok=False, raison="total général introuvable ou ambigu")
    sol = solve(lignes, total)
    if sol is None:
        return dict(ok=False, raison="aucune combinaison unique ne reproduit le total", lignes=len(lignes))
    conn.execute("delete from taxes_affectees")
    non_reconnus = []
    n = 0
    for lg, (a, b) in zip(lignes, sol):
        if lg.oid is None:
            non_reconnus.append(lg.nom)
            continue
        for an, v in ((2025, a), (2026, b)):
            conn.execute("insert into taxes_affectees values (%s,%s,%s,%s,%s,%s,%s)",
                         (lg.oid, an, v, lg.nom, doc, page, lg.extrait))
            n += 1
    return dict(ok=True, lignes=len(lignes), inseres=n, non_reconnus=non_reconnus, total=total)
