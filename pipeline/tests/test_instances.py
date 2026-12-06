from bercyverse.instances import base_legale, plus_ancien_texte, rapprocher


def test_rapprocher():
    anciens = ["Conseil national du bruit", "Comité éthique et scientifique de la plateforme Parcoursup",
               "Commission disparue"]
    nouveaux = ["Comité éthique et scientifique de la plateforme Parcoursup et Mon Master",
                "Conseil National du Bruit", "Haut conseil tout neuf"]
    assert rapprocher(anciens, nouveaux) == {1: (0, "nom identique"), 0: (1, "nom proche")}


def test_plus_ancien_texte():
    assert plus_ancien_texte("Décret n° 92-70 du 16 janvier 1992 Décret n° 87-31 du 20 janvier 1987") == 1987
    assert plus_ancien_texte("Loi du 1er août 1905") == 1905
    assert plus_ancien_texte("Articles L. 1653 C et 1653 D du code général des impôts") is None


def test_loi_citee():
    assert base_legale("Article 10-1 de la loi n° 2000-614 du 5 juillet 2000 Décret n° 2015-563 du 20 mai 2015") \
        == "législative"
    assert base_legale("Articles L. 426-5 et R. 426-3 et suivants du code de l'environnement") == "législative"


def test_decret_seul():
    assert base_legale("Décret n° 2024-463 du 23 mai 2024 portant création du Comité") == "réglementaire"
    assert base_legale("Articles D*. 1443-1 et D.1443-4 du code de la défense") == "réglementaire"


def test_loi_dans_l_intitule_d_un_decret():
    # la loi n'est que le complément du décret : le texte cité est le décret
    assert base_legale("Décret n° 2024-11 du 5 janvier 2024 instituant une commission et pris en application de "
                       "la loi n° 2023-650") == "réglementaire"
    assert base_legale("Articles D. 144-1 à D. 144-5 du code du patrimoine (codifie le décret n° 2005835 pris en "
                       "application de l'article 95 de la loi n° 2004-809)") == "réglementaire"


def test_indeterminee():
    assert base_legale("") == "indéterminée"
