from bercyverse.ventilation import _tableau


TEXTE = """CRÉDITS DE PAIEMENTS
Action / Sous-action
LFI 2025
PLF 2026
Titre 2
Dépenses de
personnel
Titre 3
Dépenses de
fonctionnement
Total FdC et AdP
attendus
01 – Action 10
20
30
40
40
60
0
0
Totaux 10
20
30
40
40
60
0
0
"""


def test_tableau_totaux():
    titres, vals = _tableau(TEXTE)
    assert titres == [2, 3]
    assert vals == [10, 20, 30, 40, 40, 60, 0, 0]
    # les titres sommeront le total : 10+30 = 40 (2025), 20+40 = 60 (2026)
    pairs = [(vals[0], vals[1]), (vals[2], vals[3])]
    assert sum(a for a, _ in pairs) == vals[4] and sum(b for _, b in pairs) == vals[5]
