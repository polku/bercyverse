"""Disposition « carte » : Bercy au centre, chaque mission est une île.

- Une île par enfant de la racine (missions, Sécurité sociale, collectivités) ; sa taille dépend du nombre de nœuds.
- Les îles sont posées en spirale autour de Bercy, les plus gros budgets au plus près.
- Dans une île : la mission (capitale) au centre, les programmes en couronne serrée, les organismes et catégories
  répartis au hasard (graine fixe, donc coordonnées stables) avec un écart minimal garanti ; chaque catégorie y occupe
  une zone compacte face à son programme, les organismes isolés se placent au plus près de leur programme.
"""

from __future__ import annotations

import math
import random
import zlib

ECART = 9.0  # écart minimal entre deux organismes
R_BERCY = 95.0  # île centrale
CHENAL = 120.0  # mer libre entre Bercy et la première île
MER = 34.0  # mer minimale entre deux îles
DETROIT = 35.0  # presqu'île : bras de mer entre elle et l'île centrale, que traverse seulement l'isthme (dessiné par la carte)


def rayon_branche(budget_meur: float | None) -> float:
    """Rayon de l'île d'une branche de la Sécu (même formule côté front, `carte/relief.ts`)."""
    return 26.0 + math.sqrt(max(0.0, budget_meur or 0.0)) / 14.0


def _ile(capitale: str, children: dict[str, list[str]], kind: dict[str, str],
         budget: float | None = None) -> tuple[dict[str, tuple[float, float]], float]:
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
    if kind[capitale] in ("branche", "ressource"):  # carte de la Sécu : une île par branche ou financeur, à la mesure de son montant
        R = max(R, rayon_branche(budget))
    pos: dict[str, tuple[float, float]] = {capitale: (0.0, 0.0)}
    angle_prog = {}
    for i, p in enumerate(progs):
        a = (i + 0.5) / max(1, len(progs)) * 2 * math.pi
        angle_prog[p] = a
        pos[p] = (math.cos(a) * R * 0.24, math.sin(a) * R * 0.24)
    angle_prog[""] = 0.0
    if not n:
        return pos, R
    if kind[capitale] == "ressource":
        # île d'un financeur : quelques recettes, chacune nommée sur la carte (nom écrit à droite du point) : en colonne,
        # une par hauteur, pour que les noms ne se chevauchent pas ; la hauteur de la capitale (et de son nom) reste libre
        ys = [R * 0.75 * (1 - 2 * i / n) for i in range(n + 1)]
        ys.remove(min(ys, key=abs))
        for y, (_, _, k) in zip(ys, feuilles_prog):
            pos[k] = (-R * 0.1, y)
        return pos, R

    # emplacements : échantillonnage de Poisson dans une île au contour irrégulier
    ph1, ph2 = rng.random() * 6.3, rng.random() * 6.3
    bord = lambda t: R * (1 + 0.16 * math.sin(2 * t + ph1) + 0.09 * math.sin(3 * t + ph2))  # noqa: E731
    slots: list[tuple[float, float, float]] = []
    ec, essais = ECART, 0
    # les catégories n'ont pas d'emplacement (sur la carte, leur nœud est au cœur de leur territoire) ; des emplacements
    # en surnombre laissent à chaque catégorie la place de se regrouper (les vides sont de la respiration sur l'île)
    cats = {cat for _, cat, _ in feuilles_prog if cat}
    while len(slots) < n - len(cats) + n // 2 + 4:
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
    # Chaque catégorie occupe une zone compacte (un seul territoire sur la carte) : les plus grosses d'abord, chacune
    # part de l'emplacement libre le plus proche du point de l'île situé face à son programme, puis croît en prenant
    # toujours l'emplacement libre le plus proche de son centre. Les organismes isolés prennent ensuite l'emplacement
    # libre le plus proche de ce même point.
    def cible(p: str) -> tuple[float, float]:
        return (math.cos(angle_prog[p]) * R * 0.7, math.sin(angle_prog[p]) * R * 0.7)

    libres = list(range(len(slots)))

    def prendre(x: float, y: float) -> int:
        j = min(range(len(libres)), key=lambda j: (slots[libres[j]][0] - x) ** 2 + (slots[libres[j]][1] - y) ** 2)
        return libres.pop(j)

    membres: dict[str, tuple[str, list[str]]] = {}
    isoles: list[tuple[str, str]] = []
    for p, cat, k in feuilles_prog:
        if cat:
            membres.setdefault(cat, (p, []))[1].append(k)
        elif k not in cats:
            isoles.append((p, k))
    for cat in sorted(membres, key=lambda c: (-len(membres[c][1]), c)):
        p, ks = membres[cat]
        zone = [prendre(*cible(p))]
        for _ in ks[1:]:
            zone.append(prendre(sum(slots[z][0] for z in zone) / len(zone), sum(slots[z][1] for z in zone) / len(zone)))
        for k, z in zip(sorted(ks), zone):
            pos[k] = (slots[z][0], slots[z][1])
    for p, k in sorted(isoles, key=lambda x: (angle_prog[x[0]], x[1])):
        z = prendre(*cible(p))
        pos[k] = (slots[z][0], slots[z][1])

    # Amélioration : une catégorie placée tard peut se retrouver coincée et éparpillée. On échange deux organismes de
    # groupes différents tant que l'échange rapproche l'ensemble de leurs ancres (centre de leur catégorie ; pour un
    # organisme isolé, le point face à son programme, avec un poids moindre).
    groupe = {k: cat for cat, (_, ks) in membres.items() for k in ks}
    prog_de = {k: p for p, k in isoles}
    for i, z in enumerate(libres):  # emplacements vides : un membre peut s'y déplacer
        pos[f"\0vide{i}"] = (slots[z][0], slots[z][1])
    ks_tous = sorted(groupe) + sorted(prog_de) + [f"\0vide{i}" for i in range(len(libres))]
    centres = {cat: (sum(pos[k][0] for k in ks) / len(ks), sum(pos[k][1] for k in ks) / len(ks)) for cat, (_, ks) in membres.items()}

    def cout(k: str, xy: tuple[float, float]) -> float:
        if k in groupe:
            c = centres[groupe[k]]
            return (xy[0] - c[0]) ** 2 + (xy[1] - c[1]) ** 2
        if k not in prog_de:
            return 0.0  # emplacement vide
        c = cible(prog_de[k])
        return 0.15 * ((xy[0] - c[0]) ** 2 + (xy[1] - c[1]) ** 2)

    for _ in range(30):
        change = False
        for i, a in enumerate(ks_tous):
            for b in ks_tous[i + 1:]:
                if groupe.get(a) == groupe.get(b) and (a in groupe or b in groupe):
                    continue
                if a not in groupe and b not in groupe:
                    continue  # deux isolés : sans effet sur les territoires
                pa, pb = pos[a], pos[b]
                if cout(a, pb) + cout(b, pa) < cout(a, pa) + cout(b, pb) - 1e-6:
                    pos[a], pos[b] = pb, pa
                    for cat in {groupe.get(a), groupe.get(b)}:
                        if cat is None:
                            continue
                        ks = membres[cat][1]
                        centres[cat] = (sum(pos[k][0] for k in ks) / len(ks), sum(pos[k][1] for k in ks) / len(ks))
                    change = True
        if not change:
            break
    for k in [k for k in pos if k.startswith("\0vide")]:
        del pos[k]
    for cat, (_, ks) in membres.items():
        pos[cat] = centres[cat]
    return pos, R


def disposer(children: dict[str, list[str]], kind: dict[str, str], budget: dict[str, float | None], root: str,
             centre: str | None = None, presqu_iles: tuple[str, ...] = ()) -> dict[str, tuple[float, float]]:
    """`centre` : île posée au centre à la place de Bercy (sa capitale à l'origine, comme la racine) ; les autres l'entourent.
    `presqu_iles` : îles séparées de l'île centrale par un bras de mer étroit (la carte les relie par un isthme), réparties
    à partir du sud."""
    iles = []
    for c in children.get(root, []):
        pos, R = _ile(c, children, kind, budget.get(c))
        iles.append((c, pos, R, budget.get(c) or 0.0))
    # les plus gros budgets au plus près de Bercy
    iles.sort(key=lambda x: (-x[3], x[0]))
    out = {root: (0.0, 0.0)}
    r0, Rc = R_BERCY, R_BERCY
    if centre is not None:
        c, pos, R, _ = next(x for x in iles if x[0] == centre)
        iles = [x for x in iles if x[0] != centre]
        r0, Rc = R * 1.27, R
        out |= pos
    posees: list[tuple[float, float, float]] = [(0.0, 0.0, r0 + CHENAL - MER)]
    for j, p in enumerate(presqu_iles):
        c, pos, R, _ = next(x for x in iles if x[0] == p)
        iles = [x for x in iles if x[0] != p]
        theta, d = -math.pi / 2 + 2 * math.pi * j / len(presqu_iles), (Rc + R) * 1.27 + DETROIT
        cx, cy = d * math.cos(theta), d * math.sin(theta)
        posees.append((cx, cy, R * 1.27 + CHENAL - MER))
        out |= {k: (cx + x, cy + y) for k, (x, y) in pos.items()}
    peu = len(iles) <= 8  # monde à quelques îles (carte de la Sécu) : réparties tout autour du centre, pas en spirale
    for k, (c, pos, R, _) in enumerate(iles):
        rc = R * 1.27  # contour irrégulier : jusqu'à +25 %
        rho, theta = r0 + CHENAL + rc, (2 * math.pi * k / len(iles) if peu else 0.0)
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
