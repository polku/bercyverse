from bercyverse.performance import norm, trouver_page

RECAP = "RECAPITULATION DES OBJECTIFS ET DES INDICATEURS DE PERFORMANCE INDICATEUR 1.2 : Veiller à la sécurité des Français"
TABLEAU = ("INDICATEUR 1.2 : Veiller à la sécurité des Français à l'étranger (du point de vue du citoyen) "
           "Nombre de consultations du site Nb 26 500 000 21 883 082 25 000 000 23 000 000 amélioration")
ANALYSE = "ANALYSE DES RESULTATS Veiller à la sécurité des Français à l'étranger : le nombre de consultations progresse"


def pages(*textes):
    return [(i, norm(t)) for i, t in enumerate(textes, start=1)]


def test_page_du_tableau_et_pas_du_recapitulatif():
    p = pages(RECAP, ANALYSE, TABLEAU)
    assert trouver_page(p, "Veiller à la sécurité des Français à l'étranger", "Nombre de consultations du site") == 3


def test_indicateur_de_mission_et_absence():
    p = pages("INDICATEUR mission 2.1 : Taux d'occupation des établissements (du point de vue du citoyen) Total 120")
    assert trouver_page(p, "Taux d'occupation des établissements", "Total") == 1
    assert trouver_page(p, "Indicateur absent du document", "") is None


def test_preference_pour_la_page_qui_porte_la_realisation_et_debordement():
    debut = "INDICATEUR 3.1 : Délai moyen de traitement (du point de vue de l'usager) Dossiers simples jours 40 38 35 36"
    suite = "Dossiers complexes jours 120 110 100 95 cible atteinte"
    p = pages(debut, suite)
    assert trouver_page(p, "Délai moyen de traitement", "Dossiers simples", "36") == 1
    assert trouver_page(p, "Délai moyen de traitement", "Dossiers complexes", "95") == 2  # tableau sur deux pages
