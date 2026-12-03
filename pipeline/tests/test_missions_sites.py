from bercyverse.missions_sites import normaliser, texte_page


def test_balise_avant_ponctuation():
    page = texte_page("<p><strong>écologique responsable</strong>. Dans un cadre, <a>l'</a>institut</p>")
    assert normaliser("écologique responsable. Dans un cadre, l'institut") in page


def test_mot_compose_coupe_en_fin_de_ligne():
    assert normaliser("informations socio-économiques") in normaliser("informations socio-\néconomiques")
    assert normaliser("10 - 20") == "10 - 20"  # tiret isolé intact


def test_mots_distincts_restent_separes():
    assert normaliser("<b>un</b> deux") != normaliser("undeux")
    assert "un deux" in texte_page("<b>un</b> deux")
