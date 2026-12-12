"""Dette sociale constatée fin 2025 et décisions de la LFSS 2026 : avis de la commission des finances du Sénat sur le projet
de loi d'approbation des comptes de la sécurité sociale 2025 (juin 2026).

Le texte extrait du PDF porte des espaces parasites (« l ’ACOSS », « d u ») : les motifs les tolèrent (`_souple`).
"""

from __future__ import annotations

import re

from .ensembles import Ligne

SOURCE = "senat_placss"


def _souple(phrase: str) -> str:
    """Motif d'une phrase où chaque espace peut manquer ou être doublée, et chaque apostrophe être entourée d'espaces.
    `{N}` marque un nombre capturé (« 59,4 », « - 29,1 »)."""
    out = []
    for morceau in re.split(r"(\{N\})", phrase):
        if morceau == "{N}":
            out.append(r"(-?\s?\d+(?:,\d+)?)")
            continue
        m = re.escape(morceau)
        m = re.sub(r"(?:\\ )+", r"\\s*", m)
        m = m.replace("’", r"\s*[’']\s*")
        out.append(m)
    return "".join(out)


def _n(x: str) -> float:
    return round(float(x.replace(" ", "").replace(",", ".")) * 1000)


def _cherche(texte: str, phrase: str, quoi: str) -> re.Match:
    m = re.search(_souple(phrase), re.sub(r"\s+", " ", texte))
    if not m:
        raise ValueError(f"Sénat, avis PLACSS 2025 : {quoi} introuvable")
    return m


def lignes(p18: str, p19: str, p21: str) -> list[Ligne]:
    out: list[Ligne] = []
    m = _cherche(p18, "Fin 2025, {N} milliards de dette sociale sont financés par l’ACOSS", "dette ACOSS fin 2025")
    out.append(Ligne("secu", "dette_acoss_constat", "Fin 2025", _n(m.group(1)), 2025, 18, m.group(0), SOURCE))
    m = _cherche(p18, "Le solde de trésorerie de l’ACOSS s’est établi à {N} milliards au 31 décembre 2025", "trésorerie ACOSS fin 2025")
    out.append(Ligne("secu", "dette_acoss_tresorerie", "Fin 2025", _n(m.group(1)), 2025, 18, m.group(0), SOURCE))
    m = _cherche(p19, "passant de {N} milliards en 2024 à {N} milliards en 2025", "trésorerie ACOSS fin 2024")
    out.append(Ligne("secu", "dette_acoss_tresorerie", "Fin 2024", _n(m.group(1)), 2024, 19, m.group(0), SOURCE))
    m = _cherche(p19, "le montant de la dette sociale financée par l’ ACOSS pourrait atteindre {N} milliards fin 2026", "dette ACOSS fin 2026")
    out.append(Ligne("secu", "dette_acoss_constat", "Fin 2026 (prévision après la LFSS)", _n(m.group(1)), 2026, 19, m.group(0), SOURCE))
    m = _cherche(p21, "la LFSS 2026 a prévu une nouvelle reprise de dette à hauteur de {N} milliards par la CADES", "reprise LFSS 2026")
    out.append(Ligne("secu", "dette_lfss2026", "Reprise de dette par la CADES", _n(m.group(1)), 2026, 21, m.group(0), SOURCE))
    m = _cherche(p21, "relève à nouveau le plafond d’emprunt de l’ACOSS, le portant à {N} milliards", "plafond ACOSS 2026")
    out.append(Ligne("secu", "dette_lfss2026", "Plafond d’emprunt de l’ACOSS", _n(m.group(1)), 2026, 21, m.group(0), SOURCE))
    return out
