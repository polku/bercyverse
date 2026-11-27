import pytest

from bercyverse import controles, db

URL = "https://exemple.test/controles.pdf"
PAGE = ("La Cour constate que l'ADEME n'a pas formalisé de suivi des projets financés au titre de France 2030, "
        "ce qui fragilise l'évaluation de leur efficacité. Elle recommande de publier un bilan annuel.\n"
        "Tableau 12 : 1 234 5 678 9 012 3 456 7 890 1 234 5 678 9 012 3 456 7 890 1 234 5 678 9 012 3 456")


@pytest.fixture
def conn():
    c = db.connect()
    db.apply_schema(c)
    c.execute("delete from documents where url=%s", (URL,))
    d = c.execute("insert into documents (url, sha256, local_path) values (%s,'tc','tc') returning id", (URL,)).fetchone()[0]
    c.execute("insert into pages values (%s, 1, %s)", (d, PAGE))
    yield c, d
    c.execute("delete from documents where id=%s", (d,))
    c.close()


def obs(**kw):
    base = dict(page_no=1, organisme="ademe", kind="constat",
                summary="La Cour relève l'absence de suivi formalisé des projets financés.",
                excerpt="La Cour constate que l'ADEME n'a pas formalisé de suivi des projets financés au titre de France 2030, ce qui fragilise l'évaluation de leur efficacité.")
    base.update(kw)
    return base


def run(c, d, *o):
    return controles.validate(c, {"document_id": d, "observations": list(o)})


def test_valid_observation_accepted(conn):
    c, d = conn
    assert len(run(c, d, obs()).valid) == 1


def test_invented_excerpt_rejected(conn):
    c, d = conn
    r = run(c, d, obs(excerpt="La Cour constate que l'ADEME gaspille massivement les fonds publics sans aucun contrôle effectif."))
    assert not r.valid and "mot pour mot" in r.errors[0]


def test_summary_with_new_number_rejected(conn):
    c, d = conn
    r = run(c, d, obs(summary="La Cour relève 42 projets sans suivi formalisé."))
    assert not r.valid and "chiffre" in r.errors[0]


def test_organism_not_named_rejected(conn):
    c, d = conn
    r = run(c, d, obs(organisme="anr"))
    assert not r.valid


def test_numeric_table_rejected(conn):
    c, d = conn
    r = run(c, d, obs(excerpt="Tableau 12 : 1 234 5 678 9 012 3 456 7 890 1 234 5 678 9 012 3 456 7 890 1 234 5 678 9 012 3 456"))
    assert not r.valid


def test_duplicate_rejected(conn):
    c, d = conn
    r = run(c, d, obs(), obs())
    assert len(r.valid) == 1 and "doublon" in r.errors[0]


def test_ambiguous_acronym_without_context_rejected(conn):
    c, d = conn
    c.execute("update pages set text = %s where document_id=%s and page_no=1", (
        "La Cour recommande que la gestion des prêts transférée à BPI Assurance Export fasse l'objet d'un suivi renforcé "
        "et formalisé entre les deux entités concernées.", d))
    r = run(c, d, obs(organisme="bpi", summary="La Cour recommande un suivi renforcé.",
                      excerpt="La Cour recommande que la gestion des prêts transférée à BPI Assurance Export fasse l'objet d'un suivi renforcé et formalisé entre les deux entités concernées."))
    assert not r.valid and "ambigu" in r.errors[0]


def test_review_exclusion_and_correction(conn, tmp_path):
    import json

    c, d = conn
    data = tmp_path / "data"
    data.mkdir()
    (data / "doc1.json").write_text(json.dumps({"document_id": d, "observations": [obs()]}), encoding="utf-8")
    review = tmp_path / "revue.json"
    review.write_text(json.dumps({"exclure": [{"document_id": d, "page_no": 1, "organisme": "ademe", "motif": "test"}]}),
                      encoding="utf-8")
    st = controles.load_all(c, data, review)
    assert st["valides"] == 1 and st["exclues"] == 1 and st["chargees"] == 0
    assert st["regles_inutilisees"] == []
    review.write_text(json.dumps({"exclure": [{"document_id": d, "page_no": 99, "organisme": "ademe", "motif": "inutile"}]}),
                      encoding="utf-8")
    st = controles.load_all(c, data, review)
    assert st["chargees"] == 1 and st["regles_inutilisees"] == ["exclure[0]"]
    c.execute("delete from observations_controle where document_id=%s", (d,))
