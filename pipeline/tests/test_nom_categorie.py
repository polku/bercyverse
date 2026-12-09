from collections import Counter

from bercyverse.export_graph import nom_categorie

VOC = {
    "remuneration": Counter({"rémunération": 40, "remuneration": 1}),
    "impots": Counter({"impôts": 12}),
    "fiscalite": Counter({"fiscalité": 3}),
}


def test_prefixe_retire_et_accents_retablis():
    assert nom_categorie("IMPOTS, TAXES ET CONTRIBUTIONS SUR LES SALAIRES ET LES ACCESSOIRES DE REMUNERATION", VOC) == \
        "Salaires et les accessoires de rémunération"
    assert nom_categorie("FISCALITE COMPORTEMENTALE", VOC) == "Fiscalité comportementale"


def test_sigles_gardes_et_ponctuation():
    assert nom_categorie("CSG ET CRDS", VOC) == "CSG et CRDS"
    assert nom_categorie("AUTRES IMPOTS, TAXES ET CONTRIBUTIONS", VOC) == "Autres impôts, taxes et contributions"


def test_mot_inconnu_laisse_tel_quel():
    assert nom_categorie("INDUSTRIE PHARMACEUTIQUE") == "Industrie pharmaceutique"
