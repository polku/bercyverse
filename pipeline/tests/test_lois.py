from bercyverse.lois import abrogations, censures, rapprocher_abrogations, romain

LOI = """
Article 1 er
I. – Le livre I er du code de la recherche est ainsi modifié :
1° Le chapitre préliminaire du titre II est abrogé ;
II. – Le titre IV du livre IV de la sixième partie du code des transports est abrogé.
III. – Le code de la défense est ainsi modifié :
1° L’article L. 4261-1 est abrogé.
IV. – L’article L. 312-8 du code de l’éducation est abrogé.
V. – La loi n° 93-20 du 7 janvier 1993 relative à une garantie est ainsi modifiée :
1° L’article 2 est abrogé ;
Article 2
Texte sans abrogation.
"""

DECISION = ("<p>Sont contraires à la Constitution les dispositions suivantes de la loi : le paragraphe IV de "
            "l’article 1 er ; les articles 7 et 9 à 10.</p>")


def test_romain():
    assert [romain(x) for x in ("I", "IV", "IX", "XIV", "XXVIII", "Ier")] == [1, 4, 9, 14, 28, 1]


def test_censures():
    assert censures(DECISION) == {"1": {"IV"}, "7": None, "9": None, "10": None}


def test_abrogations_et_rapprochement():
    abrs = abrogations(LOI, censures(DECISION))
    assert [(a.paragraphe, a.code, a.prefixe, a.articles_code, a.loi, a.articles_loi) for a in abrs] == [
        ("I", "code de la recherche", "120", [], None, []),
        ("II", "code des transports", "644", [], None, []),
        ("III", "code de la défense", None, ["4261-1"], None, []),
        ("V", None, None, [], "93-20", ["2"]),
    ]
    textes = ["Article L. 120-1 du code de la recherche", "Articles L. 6441-1 et suivants du code des transports",
              "Article L. 4261-1 du code de la défense", "Article L. 312-8 du code de l'éducation",
              "Loi n° 93-20 du 7 janvier 1993", "Article L. 4261-1 du code de la santé publique"]
    m = rapprocher_abrogations(abrs, textes)
    assert {i: (a.paragraphe, mode) for i, (a, mode) in m.items()} == {
        0: ("I", "article cité"), 1: ("II", "article cité"), 2: ("III", "article cité"), 4: ("V", "loi citée")}
