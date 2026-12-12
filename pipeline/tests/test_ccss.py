from pathlib import Path

import pytest

from bercyverse.ccss import dette, famille, hors_ondam
from bercyverse.ingest import extract_pages

PDF = Path(__file__).parents[1] / "data/raw/secu_collectivites/CCSS-octobre-2025.pdf"
pytestmark = pytest.mark.skipif(not PDF.exists(), reason="rapport CCSS d'octobre 2025 absent")


@pytest.fixture(scope="module")
def pages():
    return extract_pages(PDF)


def test_famille_feuilles_et_total(pages):
    ls = famille(pages[101], 102)
    f = {l.libelle: l.meur for l in ls if l.section == "ccss_famille"}
    assert len(f) == 15
    assert f["Allocations familiales"] == 13872
    assert f["Assistante maternelle : cotisations prises en charge"] == 3468
    assert "Complément mode de garde" not in f  # total intermédiaire : remplacé par ses lignes
    total = next(l for l in ls if l.section == "ccss_famille_total")
    assert total.meur == 34815
    assert abs(sum(f.values()) - total.meur) <= 2


def test_hors_ondam_seules_les_lignes_rattachees(pages):
    ls = {(l.section, l.libelle): l.meur for l in hors_ondam(pages[91], 92)}
    assert ls == {
        ("ccss_hors_ondam_AT-MP", "Prestations d'incapacité permanente (AT-MP)"): 6152,
        ("ccss_hors_ondam_AT-MP", "Préretraite amiante (ACAATA)"): 238,
        ("ccss_hors_ondam_Autonomie", "Allocation d'éducation de l'enfant handicapé (AEEH)"): 1724,
        ("ccss_hors_ondam_Autonomie", "Aide aux aidants (AJPA)"): 18,
    }


def test_dette_sociale(pages):
    ls = {(l.section, l.libelle): l.meur for l in dette(pages[33], 34, pages[225], 226, pages[226], 227)}
    assert ls[("dette_acoss", "Fin 2026")] == 88600
    assert ls[("dette_acoss_2026", "Branche maladie")] == 54100
    assert ls[("dette_cades", "Amortissement 2026")] == 16439
    assert ls[("dette_cades", "Dette restant à amortir fin 2026")] == 105304
    assert ls[("dette_cades_ressources", "CRDS (0,5 %)")] == 9300
    assert ls[("dette_acoss_autre", "Fin 2024")] == 4100


def test_arbre_faux_leve():
    texte = ("Prestations d'entretien en faveur de la famille 100 100 1,0 50% 100 1,0 100 1,0\n"
             "Allocations familiales 60 60 1,0 30% 60 1,0 60 1,0\n"
             "Total des prestations légales financées par la CNAF 999 999 1,0 100% 999 1,0 999 1,0\n")
    with pytest.raises(ValueError):
        famille(texte, 1)
