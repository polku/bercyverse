from bercyverse.ministeres import _k, table


def test_table_coherente():
    tb = table()
    assert tb[_k("ministère de la culture")] == ["Ministère de la Culture"]
    # une formule coordonnée donne plusieurs ministères, sans doublon
    multi = tb[_k("ministres chargés de l’agriculture et des sports")]
    assert len(multi) == 2 and len(set(multi)) == 2
    assert all(v for v in tb.values())


def test_normalisation_de_casse_et_espaces():
    assert _k("  Ministère   de la Culture ") == _k("ministère de la culture")
