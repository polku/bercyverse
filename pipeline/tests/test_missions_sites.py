from bercyverse.missions_sites import normaliser, texte_page


def test_balise_avant_ponctuation():
    page = texte_page("<p><strong>écologique responsable</strong>. Dans un cadre, <a>l'</a>institut</p>")
    assert normaliser("écologique responsable. Dans un cadre, l'institut") in page


def test_mots_distincts_restent_separes():
    assert normaliser("<b>un</b> deux") != normaliser("undeux")
    assert "un deux" in texte_page("<b>un</b> deux")
