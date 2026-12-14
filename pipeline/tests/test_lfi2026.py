from pathlib import Path

import pytest

from bercyverse.lfi2026 import Credit, cle, lignes, lire_pdf, rapprocher

PDF = Path(__file__).parents[1] / "data/raw/www.assemblee-nationale.fr_dyn_17_textes_l17t0227_texte-adopte-provisoire.pdf"

PAGE = """
                     Culture                                                     300 000     310 000
Patrimoines ..........................................................           100 000     110 000
     Dont titre 2 ....................................................            50 000      50 000
Création ............................................................            200 000     200 000
Fonds disparu (ligne
supprimée)
  Justice                                                                         40 000      40 000
Justice judiciaire .................................................              40 000      40 000
Total ................................................................           340 000     350 000
"""


def _lire(texte: str, monkeypatch) -> tuple[list[Credit], list]:
    import bercyverse.lfi2026 as m
    monkeypatch.setattr(m, "TABLEAUX", ["essai"])
    return m.lignes({1: texte})


def test_lecture(monkeypatch):
    out, totaux = _lire(PAGE, monkeypatch)
    assert totaux == [(340000, 350000)]
    assert [(c.mission, c.libelle, c.programme) for c in out] == [
        ("Culture", "Culture", False), ("Culture", "Patrimoines", True), ("Culture", "Création", True),
        ("Justice", "Justice", False), ("Justice", "Justice judiciaire", True)]


def test_refuse_une_mission_incoherente(monkeypatch):
    with pytest.raises(ValueError):
        _lire(PAGE.replace("200 000     200 000", "200 000     201 000"), monkeypatch)


def test_rapprochement_strict():
    progs = [(175, "Patrimoines", "Culture"), (131, "Création", "Culture")]
    c = [Credit("Culture", "Patrimoines", True, 1, 1, 1), Credit("Culture", "Créations nouvelles", True, 1, 1, 1)]
    with pytest.raises(ValueError):
        rapprocher(c, progs)
    assert cle("Charge de la dette (crédits évaluatifs)") == cle("Charge de la dette")


@pytest.mark.skipif(not PDF.exists(), reason="texte définitif de la loi de finances pour 2026 absent")
def test_lfi2026():
    out, totaux = lignes(lire_pdf(PDF))
    assert totaux == [(620249232626, 593890071649), (2691230585, 2572949963), (77975293936, 78086793936),
                      (150236603151, 150715243603)]
    p = {c.libelle: c for c in out if c.programme}
    assert p["Accompagnement des mutations économiques et développement de l’emploi"].cp == 11804336961
    assert p["Accompagnement des mutations économiques et développement de l’emploi"].page == 388
    assert sum(not c.programme for c in out) == 32 + 2 + 6 + 6
