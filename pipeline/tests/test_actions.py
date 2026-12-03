from bercyverse.actions import _decouper, _texte, lire_montants


def test_montants_colles_decoupage_unique():
    # « 350 000 000 0 350 000 000 » × 2 : seul découpage où titre 2 + autres = total
    j = "350 000 000 0 350 000 000 350 000 000 0 350 000 000".split()
    assert lire_montants(j) == (350000000, 0, 350000000, 350000000, 0, 350000000)
    j = "14 497 990 52 929 732 67 427 722 14 497 990 51 549 732 66 047 722".split()
    assert lire_montants(j) == (14497990, 52929732, 67427722, 14497990, 51549732, 66047722)


def test_montants_incoherents_refuses():
    assert lire_montants("1 2 4 1 2 3".split()) is None


def test_decouper_libelle_sur_deux_lignes_et_entete_repete():
    texte = """12 – Préparation et interventions spécialisées
des moyens nationaux
227 843 122 478 045 490 705 888 612 227 843 122 343 663 910 571 507 032
Action / Sous-action Titre 2
Autres titres Total Titre 2
03.31 – Renseignement extérieur 0 534 500 063 534 500 063 0 549 184 631 549 184 631
Total 1 2 3 4 5 9
"""
    entrees, total = _decouper(texte)
    assert [e[0] for e in entrees] == ["12", "03.31"]
    assert entrees[0][1] == "Préparation et interventions spécialisées des moyens nationaux"
    assert lire_montants(entrees[1][2])[5] == 549184631
    assert total == "1 2 3 4 5 9".split()


def test_texte_apres_tableau_jusqu_a_l_intertitre():
    seg = """ACTION (6,8 %)
11 – Prévention
Total 67 427 722 66 047 722 0 0

L’action n° 11 « Prévention et gestion de crises » comprend la veille, l’alerte et la gestion
interministérielle des crises.
• la solidarité nationale.
ÉLÉMENTS DE LA DÉPENSE PAR NATURE
Ne doit pas apparaître.
"""
    t, tronque = _texte(seg)
    assert t == ("L’action n° 11 « Prévention et gestion de crises » comprend la veille, l’alerte et la gestion "
                 "interministérielle des crises.\n• la solidarité nationale.")
    assert not tronque
