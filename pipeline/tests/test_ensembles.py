import pytest

from bercyverse.ensembles import collectivites, secu

T5 = """Maladie Vieillesse Famille AT-MP Autonomie Régimes de base %
CH ARGES N ETTES 267,5 307,5 59,4 18,0 43,5 676,9 1,6%
Prestations sociales nettes 248,4 302,3 41,7 14,4 35,9 640,4 1,6%
Prestations légales nettes 248,2 301,6 34,1 14,4 35,9 632,0 1,7%
Prestations extralégales nettes 0,2 0,7 7,6 0,0 0,0 8,4 0,6%
PRODUITS N ETS 255,0 304,5 60,1 17,1 41,8 659,5 2,5%
Reçus de l'Etat 0,0 7,7 0,0 0,1 0,0 8,0 -0,8%
RESULTAT N ET -12,5 -3,0 0,7 -1,0 -1,7 -17,5
"""

FIG = """MRCT 3 869
PSR-CT hors DGF 16 936
Concours financiers : 53 Md€
DGF 27 395
DGF des régions 5 172
Fraction de TVA des départements
(fonds de sauvegarde) 288
Contreparties fiscales (dégrèvements 
frais de gestion et de recouvrement) 4 618
Produit des amendes de police de la 
circulation et des radars 807
Subventions ministérielles 5 225
Fractions de fiscalités transférées
(TCIV, DMTO, ex-TICPE, TSCA, TASCOM) 43 694
Fractions de TVA
(réformes TH, TFPB et CVAE) 47 021
"""
P9 = "les dépenses des APUL sont passées de 57,5 Md€ en 1983 à 329,7 Md€ en 2024. Elles"


def test_secu_lit_et_valide():
    l = secu(T5, 14)
    assert next(x for x in l if x.section == "charges" and x.libelle == "Régimes de base").meur == 676900


def test_secu_refuse_si_produits_moins_charges_incoherent():
    with pytest.raises(ValueError):
        secu(T5.replace("-17,5", "-9,5"), 14)


def test_collectivites_somme_les_totaux_imprimes():
    l = collectivites(FIG, 31, P9, 9)
    assert sum(x.meur for x in l if x.section.startswith("transferts_")) == 155025
    assert next(x for x in l if x.section == "depenses_apul").annee == 2024


def test_collectivites_refuse_une_composante_fausse():
    with pytest.raises(ValueError):
        collectivites(FIG.replace("27 395", "17 395"), 31, P9, 9)


ONDAM_T = """Tableau 8 • Montants
ONDAM TOTAL 266,2 1,6% 270,4
Soins de ville 113,8 0,9% 114,9
Etablissements de santé 109,2 2,4% 111,8
Etablissements et services médico-sociaux 33,4 2,4% 34,2
Dépenses relatives aux établisements et services
pour personnes âgées
17,7 2,4% 18,2
Dépenses relatives aux  établisements et services
pour personnes handicapées
15,6 2,5% 16,0
Dépenses relatives au Fonds d'intervention régional
et Soutien national à l'investissement
6,6 -5,1% 6,2
Autres prises en charges 3,2 4,2% 3,3
"""


def test_ondam_lit_six_sous_objectifs():
    from bercyverse.ensembles import ondam
    l = ondam(ONDAM_T, 31)
    assert len(l) == 7 and sum(x.meur for x in l[1:]) == 270400  # médico-social non doublé


def test_ondam_refuse_un_total_faux():
    from bercyverse.ensembles import ondam
    with pytest.raises(ValueError):
        ondam(ONDAM_T.replace("Soins de ville 113,8 0,9% 114,9", "Soins de ville 113,8 4,2% 118,6"), 31)


ECO_T = """Mesures d’économies de 7,1 Md€ (après 4,3 Md€ en 2025). Ces économies se décomposent comme suit :
o 3,7 Md€ au titre des mesures de maîtrise tarifaire et de régulation (après 3,6 Md€ en 2025)
 Baisse de prix et bon usage des produits de santé pour 2,3 Md€ , dont 1,6 Md€ ;
 Efficience sur les achats (prévention, intérim…)
pour 0,7 Md€ ;
 lutte contre les rentes pour 0,6Md€ ;
 cures thermales par l’assurance -maladie obligatoire pour 0,2 Md€
o 3,4 Md€ au titre des transferts de charges vers les organismes complémentaires
 participations forfaitaires pour 2,3 Md€ ;
 calcul des IJ maladie pour 0,5 Md€ ;
 à l’hôpital pour 0,4 Md€ (soit une stabilisation) ;
 rendu pour les assurés en affection de longue durée pour 0,1 Md€.
"""


def test_economies_ondam():
    from bercyverse.ensembles import economies
    l = economies(ECO_T, 31)
    assert l[0].meur == 7100 and len(l) == 11
    assert sum(x.meur for x in l if x.section == "ondam_economies_tarifaire") == 3800  # 3,7 imprimé : arrondis


def test_economies_ondam_refuse_un_groupe_faux():
    from bercyverse.ensembles import economies
    with pytest.raises(ValueError):
        economies(ECO_T.replace("3,7 Md€ au titre", "5,7 Md€ au titre"), 31)


def _fiche(f, g, i, gi, t, gt, c, p="1,00", it="1,00"):
    def l(lib, a, b, ga, v):
        return f"{lib} 1,00 +0,0 % 1,00 +0,0 % {a} +0,0 % {v}"
    return "\n".join([
        l("DÉPENSES DE FONCTIONNEMENT (1)", f, f, "+1,0", f),
        l("Frais de personnel", p, p, "+1,0", p),
        l("Dépenses d'intervention", it, it, "+1,0", it),
        l("Concours de l'État", c, c, "+1,0", c),
        l("DÉPENSES D'INVESTISSEMENT hors remboursements (4)", i, i, "+1,0", i),
        l("DÉPENSES TOTALES hors remboursements (6) = (1)+(4)", t, t, "+1,0", t)])


def test_niveau_lit_les_lignes_et_controle_la_somme():
    from bercyverse.ensembles import _niveau
    d = _niveau(_fiche("10,00", 0, "5,00", 0, "15,00", 0, "2,00"), "x")
    assert d["total"][0] == 15.0 and d["investissement"][0] == 5.0


def test_niveau_refuse_fonctionnement_plus_investissement_different_du_total():
    from bercyverse.ensembles import _niveau
    with pytest.raises(ValueError):
        _niveau(_fiche("10,00", 0, "5,00", 0, "16,00", 0, "2,00"), "x")


def test_niveau_refuse_une_croissance_incompatible():
    from bercyverse.ensembles import _niveau
    t = _fiche("10,00", 0, "5,00", 0, "15,00", 0, "2,00").replace("10,00 +0,0 % 10,00", "10,00 +9,0 % 10,00", 1)
    with pytest.raises(ValueError):
        _niveau(t, "x")


SOLDES_T = """Le solde des APUL est en déficit de 15,6 Md€, soit 2,2 Md€ de moins qu’en 2024. Le solde des collectivités locales se réduit de 2,7 Md€, à -9,3 Md€ (après un déficit de 12,0 Md€ en 2024) : le
déficit des communes se creuse et (-4,4 Md€, après -2,8 Md€ en 2024), celui des départements se réduit (-2,0 Md€, après -5,7 Md€ en 2024), tout comme celui des régions (-2,1 Md€
après -3,2 Md€ en 2024). Le déficit des ODAL (unités à compétence spécialisée) augmente, à 6,2 Md€ en 2025 après 5,7 Md€ en 2024."""


def test_soldes_cn():
    from bercyverse.ensembles import soldes
    l = {x.libelle: x.meur for x in soldes(SOLDES_T, 1)}
    assert l["Communes"] == -4400 and l["Administrations publiques locales"] == -15600 and l["ODAL"] == -6200


def test_soldes_refuse_des_totaux_incoherents():
    from bercyverse.ensembles import soldes
    with pytest.raises(ValueError):
        soldes(SOLDES_T.replace("déficit de 15,6 Md€", "déficit de 25,6 Md€"), 1)


def _fiche_f(premier="120"):
    g = ["Services généraux", "Sécurité et salubrité publiques", "Enseignement, formation et apprentissage",
         "Culture, vie sociale, sport et jeunesse", "Santé, action sociale", "Aménagement des territoires et habitat",
         "Environnement", "Transports, routes et voiries", "Action économique"]
    lignes = [f"{x} 100 20 120 5 11,1% +1,0%" for x in g]
    lignes[0] = f"{g[0]} 100 20 {premier} 5 11,1% +1,0%"
    return "\n".join(lignes + ["TOTAL 900 180 1\u202f080 40 100,0% +1,0%"])


def test_fonction_somme_les_neuf_groupes():
    from bercyverse.ensembles import _fonction
    d = _fonction(_fiche_f(), "x")
    assert len(d) == 9 and sum(v[2] for v in d.values()) == 1080


def test_fonction_refuse_un_total_qui_ne_somme_pas():
    from bercyverse.ensembles import _fonction
    with pytest.raises(ValueError):
        _fonction(_fiche_f().replace("TOTAL 900 180 1 080", "TOTAL 900 180 1 200"), "x")


def test_fonction_refuse_un_groupe_incoherent():
    from bercyverse.ensembles import _fonction
    with pytest.raises(ValueError):
        _fonction(_fiche_f(premier="150"), "x")


COR_T = """En 2025, les dépenses brutes du système de retraite s’élèvent à 422,2 milliards d’euros (Md€),
soit 14,1 % du PIB, contre 13,9 % en moyenne. Parmi ces 422 milliards d'euros versés en 2025, 401 Md€ sont consacrés aux prestations de
retraite de base et complémentaire (hors Aspa), dont 361 Md€ aux pensions de droit direct de retraite (soit 12,1 % du PIB) et 39 Md€ aux
pensions de droit dérivé (soit 1,3 % du PIB)57. les dépenses nettes de prélèvements du système de retraite s’élevaient à 394 milliards d’euros
en 2025, soit 13,2 % du PIB."""


def test_retraites_cor():
    from bercyverse.ensembles import retraites
    l = retraites(COR_T, 3)
    assert l[0].meur == 422200 and l[1].meur == 401000 and len(l) == 5


def test_retraites_cor_refuse_des_pensions_incoherentes():
    from bercyverse.ensembles import retraites
    with pytest.raises(ValueError):
        retraites(COR_T.replace("361 Md€ aux pensions de droit direct", "300 Md€ aux pensions de droit direct"), 3)


AA1 = """le résultat de 1,4 milliard d’euros au titre de la retraite complémentaire des salariés du secteur privé.
À hauteur de 0,3 milliard d’euros, du résultat technique de l’Agirc-Arrco, c’est-à-dire la différence.
À hauteur d’1,1 milliard d’euros, du résultat financier qui traduit comptablement.
les réserves disponibles détenues par l’Agirc-Arrco s’élevaient, à la clôture de l’exercice, à 91,2 milliards d’euros2."""
AA2 = "Le montant total annuel des allocations versées s’élève aujourd’hui à 101 Md€."


def test_agirc_arrco():
    from bercyverse.ensembles import agirc_arrco
    l = {x.libelle[:12]: x.meur for x in agirc_arrco(AA1, AA2)}
    assert l["Résultat glo"] == 1400 and l["Allocations "] == 101000 and l["Réserves au "] == 91200


def test_agirc_arrco_refuse_un_resultat_incoherent():
    from bercyverse.ensembles import agirc_arrco
    import pytest as _p
    with _p.raises(ValueError):
        agirc_arrco(AA1.replace("1,4 milliard", "2,4 milliard"), AA2)


T17 = """Tableau 17 ● Subventions d’équilibre
2018 2019 2020 2021 2022 2023 2024 LFI2025 PLF2026
Régimes de retraite de la SEITA 152,0 147,4 142,0 135,7 134,0 132,9 135,0 128,0 128,4
Caisse autonome nationale de 
sécurité sociale dans les mines 
(CANSSM)
1 167,9 1 101,5 1 056,2 993,2 957,4 924,6 920,7 859,3 830,3
Total régimes spéciaux 1 319,9 1 248,9 1 198,2 1 128,9 1 091,4 1 057,5 1 055,7 987,3 958,7
"""


def test_tableau17_libelles_multilignes_et_milliers():
    from bercyverse.ensembles import tableau17
    l = tableau17(T17, 18)
    assert [(x.libelle, x.meur) for x in l] == [
        ("Régimes de retraite de la SEITA", 128.4),
        ("Caisse autonome nationale de sécurité sociale dans les mines (CANSSM)", 830.3),
        ("Total régimes spéciaux", 958.7),
    ]


def test_tableau17_total_faux():
    from bercyverse.ensembles import tableau17
    with pytest.raises(ValueError):
        tableau17(T17.replace("958,7", "959,7"), 18)
