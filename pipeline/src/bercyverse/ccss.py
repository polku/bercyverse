"""Prestations détaillées, prévision 2026 : rapport à la Commission des comptes de la Sécurité sociale (CCSS), octobre 2025.

- Fiche 2.6, tableau 1 : prestations légales financées par la CNAF (branche famille), en arbre (un total vaut la somme des
  lignes qui le suivent) ; seules les lignes les plus fines sont gardées, et l'arbre entier est vérifié (années 2024 et 2026).
- Fiche 2.4, tableau 1 : prestations hors ONDAM des branches maladie, AT-MP et autonomie, sans indication de branche par
  ligne. Une ligne n'est rattachée à une branche que si le rapport le dit (`RATTACHEMENT`, avec page et citation) ; les autres
  ne sont pas reprises.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .ensembles import Ligne

_M = r"\d{1,3}(?: \d{3})*"  # montant en M€, milliers séparés par une espace
_P = r"(?:-?\d+(?:,\d+)?|\+\+)"  # évolution en %, ou « ++ »
TOL = 2.0  # M€ : arrondis du tableau

# ligne du tableau 2.4 -> (branche, page du rapport, citation qui fonde le rattachement)
RATTACHEMENT = {
    "Prestations d'incapacité permanente (AT-MP)": ("AT-MP", 92, "Les prestations d’incapacité permanente (rentes) servies par la branche AT-MP"),
    "Préretraite amiante (ACAATA)": ("AT-MP", 94, "Les allocations de cessation anticipée d'activité sont financées par le fonds de cessation "
                                     "anticipée d'activité des travailleurs de l'amiante (FCAATA) [...] Les dépenses réelles du fonds "
                                     "sont directement retracées dans les comptes de la branche AT-MP"),
    "Allocation d'éducation de l'enfant handicapé (AEEH)": ("Autonomie", 93, "Les prestations financées par la CNSA sont dynamiques. "
                                                            "En 2024, les prestations d’AEEH [...]"),
    "Aide aux aidants (AJPA)": ("Autonomie", 93, "La CNSA finance aussi l’allocation journalière du proche aidant (AJPA)"),
}


@dataclass
class _Noeud:
    libelle: str
    v24: float
    v26: float
    extrait: str
    fils: list[_Noeud] = field(default_factory=list)


def _m(s: str) -> float:
    return float(s.replace(" ", ""))


def famille(texte: str, page: int) -> list[Ligne]:
    """Lignes les plus fines du tableau des prestations légales financées par la CNAF (2026, M€)."""
    motif = re.compile(rf"^(.+?) ({_M}) ({_M}) {_P} (?:\d+% )?({_M}) {_P} ({_M}) {_P}\s*$")
    debut = texte.find("Prestations d'entretien")
    if debut < 0:
        raise ValueError("CCSS fiche 2.6 : tableau des prestations CNAF introuvable")
    lignes: list[_Noeud] = []
    for l in texte[debut:].splitlines():
        m = motif.match(l.strip())
        if not m:
            raise ValueError(f"CCSS fiche 2.6 p. {page} : ligne illisible {l!r}")
        lignes.append(_Noeud(m.group(1), _m(m.group(3)), _m(m.group(5)), l.strip()))
        if m.group(1).startswith("Total des prestations légales"):
            break
    else:
        raise ValueError("CCSS fiche 2.6 : ligne de total introuvable")

    def lire(i: int, fin: int) -> tuple[_Noeud, int]:
        """Le nœud i et ses fils : les lignes suivantes, tant que leur somme n'atteint pas sa valeur (2024 et 2026)."""
        n, j, s24, s26 = lignes[i], i + 1, 0.0, 0.0
        fils = []
        while j < fin and s26 < n.v26 - TOL:
            f, j = lire(j, fin)
            fils.append(f)
            s24 += f.v24
            s26 += f.v26
        if fils and abs(s26 - n.v26) <= TOL and abs(s24 - n.v24) <= TOL:
            n.fils = fils
            return n, j
        return n, i + 1

    total = lignes[-1]
    i = 0
    while i < len(lignes) - 1:
        n, i = lire(i, len(lignes) - 1)
        total.fils.append(n)
    for an, attr in ((2024, "v24"), (2026, "v26")):
        if abs(sum(getattr(f, attr) for f in total.fils) - getattr(total, attr)) > TOL:
            raise ValueError(f"CCSS fiche 2.6 : les lignes ne somment pas le total {an}")
    out: list[Ligne] = []

    def feuilles(n: _Noeud, parent: str | None) -> None:
        if not n.fils:
            lib = f"{parent} : {n.libelle[5:]}" if n.libelle.startswith("dont ") and parent else n.libelle
            out.append(Ligne("secu", "ccss_famille", lib, n.v26, 2026, page, n.extrait, source="ccss"))
        for f in n.fils:
            feuilles(f, n.libelle)
    for f in total.fils:
        feuilles(f, None)
    out.append(Ligne("secu", "ccss_famille_total", total.libelle, total.v26, 2026, page, total.extrait, source="ccss"))
    return out


def hors_ondam(texte: str, page: int) -> list[Ligne]:
    """Lignes du tableau des prestations hors ONDAM rattachées à une branche par le rapport (2026, M€)."""
    motif = re.compile(rf"^(.+?) ({_M}) {_P} ({_M}) {_P} ({_M}) {_P} ({_M}) {_P} {_P}\s*$")
    debut = texte.find("PRESTATIONS SOCIALES HORS ONDAM")
    if debut < 0:
        raise ValueError("CCSS fiche 2.4 : tableau des prestations hors ONDAM introuvable")
    rangs = []
    for l in texte[debut:].splitlines():
        m = motif.match(l.strip())
        if not m:
            break
        rangs.append((m.group(1), _m(m.group(5)), l.strip()))
    total, lignes = rangs[0], rangs[1:]
    if abs(sum(v for _, v, _ in lignes) - total[1]) > TOL:
        raise ValueError("CCSS fiche 2.4 : les lignes ne somment pas le total 2026")
    connus = {lib for lib, _, _ in lignes}
    if manquants := set(RATTACHEMENT) - connus:
        raise ValueError(f"CCSS fiche 2.4 : lignes rattachées absentes du tableau : {manquants}")
    return [Ligne("secu", f"ccss_hors_ondam_{RATTACHEMENT[lib][0]}", lib, v, 2026, page, ex, source="ccss")
            for lib, v, ex in lignes if lib in RATTACHEMENT]
