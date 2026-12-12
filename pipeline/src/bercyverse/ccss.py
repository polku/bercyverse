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


_A = r"[’']"  # apostrophe typographique ou droite
_MD = r"(\d+,\d) Md€"


def _md(x: str) -> float:
    return round(float(x.replace(",", ".")) * 1000)


def _phrase(texte: str, motif: str, quoi: str) -> re.Match:
    m = re.search(motif, re.sub(r"\s+", " ", texte))
    if not m:
        raise ValueError(f"CCSS, dette sociale : {quoi} introuvable")
    return m


def dette(synthese: str, p_synthese: int, cades: str, p_cades: int, note: str, p_note: int) -> list[Ligne]:
    """Dette sociale : ce que porte l'ACOSS (financée à court terme, sans amortissement) et ce qu'amortit la CADES.

    - synthèse, « L'accumulation de dettes par l'ACOSS » : encours ACOSS fin 2024, 2025, 2026 et sa répartition fin 2026 ;
    - fiche 5.6, tableau 1 (ligne 2026) : amortissement annuel et situation nette de la CADES ; encadré 1 : ses ressources 2025 ;
    - fiche 5.6, note de bas de page : un autre chiffrage de la dette portée par l'ACOSS fin 2024 (périmètre différent),
      gardé pour être montré à côté du premier.
    """
    out: list[Ligne] = []
    # l'interface cite ces deux passages avec la page de l'encours ACOSS : ils doivent y figurer
    _phrase(synthese, rf"L{_A}accumulation de dettes par l{_A}ACOSS sans perspective d{_A}amortissement", "titre sur l'ACOSS")
    _phrase(synthese, r"- 8,8 Md€ en 2024\.", "dernier versement de la CADES (2024)")
    m = _phrase(synthese, rf"Fin 2024, {_MD} de dette sociale restent portés par l{_A}ACOSS", "encours ACOSS fin 2024")
    out.append(Ligne("secu", "dette_acoss", "Fin 2024", _md(m.group(1)), 2024, p_synthese, m.group(0), source="ccss"))
    m = _phrase(synthese, rf"le montant de la dette sociale financée par l{_A}ACOSS atteindrait {_MD} fin 2025", "encours ACOSS fin 2025")
    out.append(Ligne("secu", "dette_acoss", "Fin 2025", _md(m.group(1)), 2025, p_synthese, m.group(0), source="ccss"))
    m = _phrase(synthese, rf"Fin 2026, il atteindrait {_MD} fin 2026 \(dont {_MD} pour la branche maladie, {_MD} pour la branche "
                          rf"vieillesse et {_MD} pour la CNRACL\)", "encours ACOSS fin 2026")
    out.append(Ligne("secu", "dette_acoss", "Fin 2026", _md(m.group(1)), 2026, p_synthese, m.group(0), source="ccss"))
    parts = [("Branche maladie", m.group(2)), ("Branche vieillesse", m.group(3)), ("CNRACL", m.group(4))]
    if abs(sum(_md(v) for _, v in parts) - _md(m.group(1))) > 150:
        raise ValueError("CCSS, dette sociale : la répartition fin 2026 ne fait pas le total")
    out += [Ligne("secu", "dette_acoss_2026", lib, _md(v), 2026, p_synthese, m.group(0), source="ccss") for lib, v in parts]

    # colonnes : dette reprise cumulée, amortissement annuel, amortissement cumulé, situation nette ; toutes ≥ 1 000 M€,
    # d'où un groupe de milliers obligatoire (sinon le découpage des nombres serait ambigu), contrôlé d'une année à l'autre
    k = r"\d{1,3} \d{3}"
    rang = lambda an: re.search(rf"^{an} \(P\) ({k}) ({k}) ({k}) (-{k})\s*$", cades, re.M)
    l25, l26 = rang(2025), rang(2026)
    if not (l25 and l26):
        raise ValueError("CCSS fiche 5.6 : lignes 2025-2026 du tableau des reprises de dette introuvables")
    if (abs(_m(l25.group(3)) + _m(l26.group(2)) - _m(l26.group(3))) > TOL
            or abs(_m(l26.group(1)) + _m(l26.group(4)) - _m(l26.group(3))) > TOL):
        raise ValueError("CCSS fiche 5.6 : tableau des reprises de dette incohérent")
    out.append(Ligne("secu", "dette_cades", "Amortissement 2026", _m(l26.group(2)), 2026, p_cades, l26.group(0).strip(), source="ccss"))
    out.append(Ligne("secu", "dette_cades", "Dette restant à amortir fin 2026", -_m(l26.group(4)), 2026, p_cades, l26.group(0).strip(), source="ccss"))
    m = _phrase(cades, rf"la CRDS au taux de 0,5% pour un montant net prévisionnel de {_MD} ; - la CSG au taux de 0,45% pour un montant "
                       rf"net prévisionnel de (\d+(?:,\d)?) Md€ ; - le versement annuel du FRR d{_A}un montant de (\d+,\d+) Md€", "ressources 2025")
    out += [Ligne("secu", "dette_cades_ressources", lib, _md(v), 2025, p_cades, m.group(0), source="ccss")
            for lib, v in (("CRDS (0,5 %)", m.group(1)), ("CSG (0,45 point)", m.group(2)), ("Versement du Fonds de réserve pour les retraites", m.group(3)))]

    m = _phrase(note, rf"Le montant de la dette portée par l{_A}ACOSS s{_A}élève à {_MD}", "note sur la dette ACOSS fin 2024")
    out.append(Ligne("secu", "dette_acoss_autre", "Fin 2024", _md(m.group(1)), 2024, p_note, m.group(0), source="ccss"))
    return out


def dette_annexe3(texte: str, page: int) -> list[Ligne]:
    """Annexe 3 du PLFSS 2026, partie 3.1 : la dette restant à amortir par la CADES, telle que l'annexe la date."""
    m = _phrase(texte, rf"Fin (\d{{4}}), le montant de la dette restant à amortir s{_A}élève à {_MD}", "annexe 3 : dette CADES")
    return [Ligne("secu", "dette_cades_annexe3", f"Fin {m.group(1)}", _md(m.group(2)), int(m.group(1)), page, m.group(0))]
