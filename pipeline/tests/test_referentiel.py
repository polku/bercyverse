from bercyverse.referentiel import Entity, key, match, slugify, split_sigle, tokens


def ent(i, name, kind="operateur"):
    sig, rest = split_sigle(name)
    return Entity(i, name, key(sig) if sig else None, key(rest), key(name), tokens(rest), kind)


def test_key_ignores_accents_case_and_punctuation():
    assert key("Ecole nationale d'aviation civile") == key("ÉCOLE NATIONALE D AVIATION CIVILE")


def test_split_sigle_only_for_single_short_token():
    assert split_sigle("ANFr - Agence nationale des fréquences") == ("ANFr", "Agence nationale des fréquences")
    assert split_sigle("Ecoles d'architecture - Ecoles nationales supérieures")[0] is None
    assert split_sigle("Atout-France")[0] is None


def test_exact_match_beats_everything():
    ents = [ent(1, "ANFR - Agence nationale des fréquences"), ent(2, "ANFR - Autre chose")]
    e, method, conf = match("ANFR - Agence nationale des fréquences", ents)
    assert e.id == 1 and method == "exact" and conf == 1.0


def test_never_merges_on_weak_similarity():
    ents = [ent(1, "Agence nationale de la cohésion des territoires"),
            ent(2, "Agence nationale de l'habitat")]
    e, method, _ = match("Agence nationale du sport", ents)
    assert e is None and method == "aucun"


def test_slug_is_stable_and_uses_sigle():
    assert slugify("ADEME - Agence de l'environnement et de la maîtrise de l'énergie") == "ademe"
    assert slugify("UNIVERSITE DE PERPIGNAN") == "universite-de-perpignan"
