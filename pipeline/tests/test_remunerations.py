from bercyverse.remunerations import _amount, parse_page
from bercyverse.referentiel import key

NAMES = {key("ATOUT FRANCE"): 1, key("BUSINESS FRANCE"): 2, key("ACADEMIE DE FRANCE A ROME"): 3}


def test_amount_groups_thousands():
    assert _amount("1 115 2023".split(), 0) == (1115, 2)   # « 2023 » (4 chiffres) n'est pas un groupe
    assert _amount("866 2023".split(), 0) == (866, 1)
    assert _amount("abc".split(), 0) is None


def test_comment_containing_a_year_does_not_break_the_series():
    page = ("ACADEMIE DE FRANCE A ROME – EPA 2022 866 2023 869 2024 939 "
            "ATOUT FRANCE – GIE 2022 1 080 2023 1 324 2024 1 000 L'écart avec 2023 s'explique par le départ de 5 personnes "
            "BUSINESS FRANCE – EPIC 2022 1 583 Ce montant tient compte des rémunérations 2023 1 605 2024 1 643")
    recs, unres = parse_page(1, page, NAMES)
    by = {r.operateur: {y: v[0] for y, v in r.values.items()} for r in recs}
    assert by["ACADEMIE DE FRANCE A ROME"] == {2022: 866, 2023: 869, 2024: 939}
    assert by["ATOUT FRANCE"] == {2022: 1080, 2023: 1324, 2024: 1000}
    assert by["BUSINESS FRANCE"] == {2022: 1583, 2023: 1605, 2024: 1643}
    assert not unres


def test_unknown_name_is_reported_not_guessed():
    recs, unres = parse_page(1, "MUSEE INCONNU – EPA 2022 100 2023 110 2024 120", {})
    assert len(unres) == 1 and recs[0].oid is None
