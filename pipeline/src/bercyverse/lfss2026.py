"""Loi de financement de la sécurité sociale pour 2026, texte définitif adopté le 16 décembre 2025 (Assemblée nationale,
texte adopté n° 199) : ce que le Parlement a voté, à comparer au projet de loi sur lequel repose la carte.

  - tableau d'équilibre 2026 par branche des régimes obligatoires de base (p. 49) ;
  - ONDAM 2026 et ses sous-objectifs (p. 134).

La loi ne vote que ces totaux : le détail des îles (prestations, postes de charges, régimes) reste celui du projet.
Validé : recettes − dépenses = solde pour chaque ligne, sous-objectifs de l'ONDAM = total (aux arrondis près).
"""

from __future__ import annotations

import re

from .ensembles import ONDAM, Ligne

SOURCE = "lfss2026"
_N = r"(-?\d+(?:,\d+)?)"

EQUILIBRE = [("Maladie", "Maladie"), ("Accidents du travail et maladies professionnelles", "AT-MP"),
             ("Vieillesse", "Vieillesse"), ("Famille", "Famille"), ("Autonomie", "Autonomie"),
             ("Toutes branches (hors transferts entre branches)", "Régimes de base")]
SOUS_OBJECTIFS = [("Dépenses de soins de ville", "Soins de ville"),
                  ("Dépenses relatives aux établissements de santé", "Établissements de santé"),
                  ("Dépenses relatives aux établissements et services pour personnes âgées", ONDAM[4]),
                  ("Dépenses relatives aux établissements et services pour personnes handicapées", ONDAM[5]),
                  ("Dépenses relatives au fonds d’intervention régional et soutien national à l’investissement", ONDAM[6]),
                  ("Autres prises en charge", "Autres prises en charge"), ("Total", "ONDAM total")]


def _plat(texte: str) -> str:
    return re.sub(r"\s+", " ", texte.replace(" ", " ").replace(" ", " "))


def _v(x: str) -> float:
    return float(x.replace(",", "."))


def equilibre(texte: str, page: int) -> list[Ligne]:
    t = _plat(texte)
    if "(En milliards d’euros) Recettes Dépenses Solde" not in t:
        raise ValueError("LFSS 2026 : en-tête du tableau d'équilibre introuvable")
    out = []
    for lib, nom in EQUILIBRE:
        m = re.search(re.escape(lib) + r" ?\.{2,} ?" + r" ".join([_N] * 3), t)
        if not m:
            raise ValueError(f"LFSS 2026 : ligne « {lib} » du tableau d'équilibre introuvable")
        r, d, s = (_v(x) for x in m.groups())
        if abs(r - d - s) > 0.1 + 1e-9:
            raise ValueError(f"LFSS 2026 : {nom} : recettes − dépenses ≠ solde")
        extrait = re.sub(r" ?\.{2,} ?", " … ", m.group(0))
        out += [Ligne("secu", "vote_recettes", nom, round(r * 1000), 2026, page, extrait, SOURCE),
                Ligne("secu", "vote_depenses", nom, round(d * 1000), 2026, page, extrait, SOURCE),
                Ligne("secu", "vote_solde", nom, round(s * 1000), 2026, page, extrait, SOURCE)]
    return out


def ondam(texte: str, page: int) -> list[Ligne]:
    t = _plat(texte)
    if "l’objectif national de dépenses d’assurance maladie" not in t:
        raise ValueError("LFSS 2026 : article de l'ONDAM introuvable")
    t = t[t.index("Sous-objectif Objectif de dépenses"):]
    v = {}
    out = []
    for lib, nom in SOUS_OBJECTIFS:
        m = re.search(re.escape(lib) + r" ?\.{2,} ?" + _N, t)
        if not m:
            raise ValueError(f"LFSS 2026 : sous-objectif « {lib} » introuvable")
        v[nom] = _v(m.group(1))
        out.append(Ligne("secu", "vote_ondam", nom, round(v[nom] * 1000), 2026, page,
                         re.sub(r" ?\.{2,} ?", " … ", m.group(0)), SOURCE))
    feuilles = [v[n] for _, n in SOUS_OBJECTIFS[:-1]]
    if abs(sum(feuilles) - v["ONDAM total"]) > 0.05 * (len(feuilles) + 1) + 1e-9:
        raise ValueError("LFSS 2026 : sous-objectifs de l'ONDAM ≠ total")
    return out
