from bercyverse.interventions import _lignes

TABLE = """
Titre / Catégorie
6 – Dépenses d’intervention 10
20
0
0
10
20
0
0
61 – Transferts aux ménages 4
5
0
0
4
5
0
0
64 – Transferts aux autres collectivités 6
15
0
0
6
15
0
0
Totaux 10
20
0
0
10
20
0
0
"""


def test_lignes_categories_somment_titre():
    lg = _lignes(TABLE)
    assert lg is not None
    assert lg[6][1][4:6] == [10, 20]
    assert sum(lg[c][1][5] for c in (61, 64)) == 20


def test_ligne_incomplete_refusee():
    assert _lignes(TABLE.replace("0\n0\n10\n20\n0\n0\n61", "0\n61", 1)) is None
