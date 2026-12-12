from pathlib import Path

import pytest

from bercyverse.ingest import extract_pages
from bercyverse.senat_placss import _souple, lignes

PDF = Path(__file__).parents[1] / "data/raw/www.senat.fr_rap_a25-747_a25-7471.pdf"


def test_souple_tolere_les_espaces_parasites():
    import re
    assert re.search(_souple("dette de l’ACOSS : {N} milliards"), "dette de l ’ ACOSS :  - 4,1 milliards")


@pytest.mark.skipif(not PDF.exists(), reason="avis du Sénat sur le PLACSS 2025 absent")
def test_lignes():
    p = extract_pages(PDF)
    ls = {(l.section, l.libelle): l.meur for l in lignes(p[17], p[18], p[20])}
    assert ls[("dette_acoss_constat", "Fin 2025")] == 59400
    assert ls[("dette_acoss_tresorerie", "Fin 2024")] == -4000
    assert ls[("dette_lfss2026", "Reprise de dette par la CADES")] == 15000
    assert ls[("dette_lfss2026", "Plafond d’emprunt de l’ACOSS")] == 83000
