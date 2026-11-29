"""Disposition « carte » : Bercy au centre, chaque mission est une île.

- Une île par enfant de la racine (missions, Sécurité sociale, collectivités) ; sa taille dépend du nombre de nœuds.
- Les îles sont posées en spirale autour de Bercy, les plus gros budgets au plus près.
- Dans une île : la mission (capitale) au centre, les programmes en couronne serrée, les organismes et catégories
  répartis au hasard (graine fixe, donc coordonnées stables) avec un écart minimal garanti, puis attribués par angle
  pour que les organismes d'un même programme, et d'une même catégorie, restent voisins.
"""

from __future__ import annotations

import math
import random
import zlib

ECART = 9.0  # écart minimal entre deux organismes
R_BERCY = 95.0  # île centrale
CHENAL = 120.0  # mer libre entre Bercy et la première île
MER = 34.0  # mer minimale entre deux îles


def _ile(capitale: str, children: dict[str, list[str]], kind: dict[str, str]) -> tuple[dict[str, tuple[float, float]], float]:
    """Positions locales (centre = capitale) et rayon de l'île."""
    rng = random.Random(zlib.crc32(capitale.encode()))
    progs = sorted(k for k in children.get(capitale, []) if kind[k] == "programme")
    feuilles_prog: list[tuple[str, str | None, str]] = []  # (programme, catégorie, nœud)
    for p in progs:
        for k in sorted(children.get(p, [])):
            feuilles_prog.append((p, None, k))
            for m in sorted(children.get(k, [])):
                feuilles_prog.append((p, k, m))
    autres = [k for k in children.get(capitale, []) if kind[k] != "programme"]  # organisme rattaché directement
    for k in sorted(autres):
        feuilles_prog.append(("", None, k))
        for m in sorted(children.get(k, [])):
            feuilles_prog.append(("", k, m))

    n = len(feuilles_prog)
    R = 22.0 + math.sqrt(max(n, len(progs))) * 9.5
    if kind[capitale] == "ensemble":  # Sécurité sociale, collectivités : un seul nœud, mais un continent
        R = 62.0
    pos: dict[str, tuple[float, float]] = {capitale: (0.0, 0.0)}
    angle_prog = {}
    for i, p in enumerate(progs):
        a = (i + 0.5) / max(1, len(progs)) * 2 * math.pi
        angle_prog[p] = a
        pos[p] = (math.cos(a) * R * 0.24, math.sin(a) * R * 0.24)
    angle_prog[""] = 0.0
    if not n:
        return pos, R

    # emplacements : échantillonnage de Poisson dans une île au contour irrégulier
    ph1, ph2 = rng.random() * 6.3, rng.random() * 6.3
    bord = lambda t: R * (1 + 0.16 * math.sin(2 * t + ph1) + 0.09 * math.sin(3 * t + ph2))  # noqa: E731
    slots: list[tuple[float, float, float]] = []
    ec, essais = ECART, 0
    while len(slots) < n:
        essais += 1
        if essais > 5000:
            ec *= 0.92
            essais = 0
        t = rng.random() * 2 * math.pi
        rr = bord(t) * (0.42 + 0.53 * math.sqrt(rng.random()))
        x, y = math.cos(t) * rr, math.sin(t) * rr
        if all((x - a) ** 2 + (y - b) ** 2 >= ec * ec for a, b, _ in slots):
            slots.append((x, y, t))
    slots.sort(key=lambda s: s[2])
    # angle voulu : celui du programme, puis voisinage par catégorie ; tri stable -> attribution monotone
    voulu = sorted((angle_prog[p], p, cat or k, i, k) for i, (p, cat, k) in enumerate(feuilles_prog))
    for (*_, k), s in zip(voulu, slots):
        pos[k] = (s[0], s[1])
    return pos, R


def disposer(children: dict[str, list[str]], kind: dict[str, str], budget: dict[str, float | None], root: str) -> dict[str, tuple[float, float]]:
    iles = []
    for c in children.get(root, []):
        pos, R = _ile(c, children, kind)
        iles.append((c, pos, R, budget.get(c) or 0.0))
    # les plus gros budgets au plus près de Bercy
    iles.sort(key=lambda x: (-x[3], x[0]))
    posees: list[tuple[float, float, float]] = [(0.0, 0.0, R_BERCY + CHENAL - MER)]
    out = {root: (0.0, 0.0)}
    for c, pos, R, _ in iles:
        rc = R * 1.27  # contour irrégulier : jusqu'à +25 %
        rho, theta = R_BERCY + CHENAL + rc, 0.0
        while any((rho * math.cos(theta) - x) ** 2 + (rho * math.sin(theta) - y) ** 2 < (rc + r + MER) ** 2 for x, y, r in posees):
            theta += 0.11
            rho += 0.9
        cx, cy = rho * math.cos(theta), rho * math.sin(theta)
        posees.append((cx, cy, rc))
        for k, (x, y) in pos.items():
            out[k] = (cx + x, cy + y)
    # nœuds non atteints (sécurité)
    for k in kind:
        out.setdefault(k, (0.0, 0.0))
    return out
