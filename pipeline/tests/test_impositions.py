from pathlib import Path

import pytest

PDF = Path(__file__).parents[1] / "data/raw/secu_collectivites/PLFSS2026-Annexe3.pdf"


@pytest.mark.skipif(not PDF.exists(), reason="annexe 3 du PLFSS 2026 absente")
def test_tableau31():
    from bercyverse.impositions import lire

    l = lire(PDF)
    assert len(l) == 49
    par = {i.libelles[0]: i for i in l}
    tva = par["TVA nette"]
    assert (tva.recouvrement, tva.m2026, tva.m2025, tva.page) == ("DGFiP", 54820, 56057, 47)
    # cellule de recouvreur fusionnée sur deux lignes ; sous-catégorie verticale (« REVENUS D'ACTIVITE… ») écartée
    csg = par["CSG sur les revenus de remplacement (art. L 136-1 à L 136-5 CSS)"]
    assert (csg.recouvrement, csg.m2026) == ("ACOSS", 29013)
    # cellule de montant fusionnée : trois impositions, un montant
    jeux = next(i for i in l if len(i.libelles) == 3)
    assert jeux.m2026 == 730
    # référence d'article coupée en fin de ligne : le tiret est gardé
    assert any("L 138-1 à L 138-9 CSS" in i.libelles[0] for i in l)
    assert sum(i.m2026 is None for i in l) == 2
    assert len({i.categorie for i in l}) == 7
