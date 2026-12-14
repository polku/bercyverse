from pathlib import Path

import pytest

from bercyverse.ingest import extract_pages
from bercyverse.lfss2026 import equilibre, ondam

PDF = Path(__file__).parents[1] / "data/raw/www.assemblee-nationale.fr_dyn_17_textes_l17t0199_texte-adopte-provisoire.pdf"


def test_equilibre_refuse_un_solde_incoherent():
    t = ("(En milliards d’euros) Recettes Dépenses Solde Maladie ..... 257,5 271,3 -10,0")
    with pytest.raises(ValueError):
        equilibre(t, 49)


@pytest.mark.skipif(not PDF.exists(), reason="texte définitif de la LFSS 2026 absent")
def test_lfss2026():
    p = extract_pages(PDF)
    ls = {(l.section, l.libelle): l.meur for l in equilibre(p[48], 49) + ondam(p[133], 134)}
    assert ls[("vote_solde", "Régimes de base")] == -19400
    assert ls[("vote_depenses", "Maladie")] == 271300
    assert ls[("vote_recettes", "Autonomie")] == 43300
    assert ls[("vote_ondam", "ONDAM total")] == 274400
    assert ls[("vote_ondam", "Soins de ville")] == 117500
