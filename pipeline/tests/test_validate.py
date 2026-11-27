import pytest

from bercyverse import db, extract_validate as ev

DOC_URL = "https://exemple.test/validate.pdf"
PAGE = "Atout-France (P134) 24 593 799 24 593 799 22 992 810 22 992 810\nSubvention pour charges de service public 24 593 799 24 593 799 22 992 810 22 992 810\n– sous plafond 292 287\n– hors plafond 5"


@pytest.fixture
def doc():
    c = db.connect()
    db.apply_schema(c)
    c.execute("delete from documents where url = %s", (DOC_URL,))
    d = c.execute("insert into documents (url, sha256, local_path) values (%s,'t','t') returning id", (DOC_URL,)).fetchone()[0]
    c.execute("insert into pages values (%s, 1, %s)", (d, PAGE))
    yield c, d
    c.execute("delete from documents where id = %s", (d,))
    c.close()


def fact(d, **kw):
    base = dict(page_no=1, operateur="Atout-France", programme_code=134, metric="credits_cp",
                nature="Subvention pour charges de service public", period="PLF 2026",
                value=22992810, unit="EUR",
                excerpt="Subvention pour charges de service public 24 593 799 24 593 799 22 992 810 22 992 810")
    base.update(kw)
    return base


def run(c, d, *facts):
    return ev.validate(c, {"document_id": d, "facts": list(facts), "missions": []})


def test_valid_fact_accepted(doc):
    c, d = doc
    assert len(run(c, d, fact(d)).valid_facts) == 1


def test_wrong_column_rejected(doc):
    c, d = doc
    rep = run(c, d, fact(d, period="LFI 2025", value=22992810))  # 2026 déguisé en 2025
    assert not rep.valid_facts and "colonne attendue" in rep.errors[0]


def test_invented_excerpt_rejected(doc):
    c, d = doc
    rep = run(c, d, fact(d, excerpt="Subvention 99 999 999 99 999 999 99 999 999 99 999 999", value=99999999))
    assert not rep.valid_facts and "absent" in rep.errors[0]


def test_ambiguous_line_rejected(doc):
    c, d = doc
    rep = run(c, d, fact(d, metric="etpt_hors_plafond", unit="ETPT", value=5, programme_code=None,
                         nature=None, excerpt="– hors plafond 5"))
    assert not rep.valid_facts and "ambiguë" in rep.errors[0]


def test_etpt_ok_and_duplicate_rejected(doc):
    c, d = doc
    e = dict(metric="etpt_sous_plafond", unit="ETPT", value=287, programme_code=None, nature=None,
             excerpt="– sous plafond 292 287")
    rep = run(c, d, fact(d, **e), fact(d, **e))
    assert len(rep.valid_facts) == 1 and "doublon" in rep.errors[0]


def test_column_values_segmentation():
    assert ev.column_values("– sous plafond 292 287", 2) == [292, 287]
    assert ev.column_values("Nature 24 593 799 24 593 799 22 992 810 22 992 810", 4) == [
        24593799, 24593799, 22992810, 22992810]
    # quatre colonnes de 3 chiffres collées : une seule découpe valide
    assert ev.column_values("Nature 150 200 300 400", 4) == [150, 200, 300, 400]
    # 3 jetons pour 4 colonnes : colonne manquante, on refuse
    assert ev.column_values("Nature 150 200 300", 4) is None
    # deux découpes valides ([1 000][200 300] ou [1 000 200][300]) : ambigu, on refuse
    assert ev.column_values("Nature 1 000 200 300", 2) is None


def test_zero_is_never_followed_by_thousand_groups():
    # « 0 206 000 000 » : le 0 est une colonne à part, 206 000 000 en est une autre
    assert ev.column_values("Nature 0 0 206 000 000 206 000 000", 4) == [0, 0, 206000000, 206000000]
    assert ev.column_values("Nature 0 206 000 000 0 0", 4) == [0, 206000000, 0, 0]
