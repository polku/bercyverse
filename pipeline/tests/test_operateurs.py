from bercyverse.load_operateurs import _split_programme


def test_split_programme_with_code():
    assert _split_programme("Recherche\n172 – Recherches scientifiques") == (
        "Recherche", 172, "Recherches scientifiques")


def test_split_programme_without_code():
    assert _split_programme("Recherche") == ("Recherche", None, None)
    assert _split_programme("") == (None, None, None)
