from bercyverse.taxes_affectees import Ligne, parse, solve

TEXTE = """Opérateurs
Prévision 2025 Montant de TA versé à l’opérateur
l’opérateur
AAA - Agence A 1 000 2 000
BBB - Agence B 424 252 380 000
Total général 1 424 252 382 000
"""


def test_total_departage_la_decoupe_ambigue():
    lignes, _ = parse(TEXTE, {})
    total = (1000 + 424252, 2000 + 380000)
    # « 424 252 380 000 » : plusieurs découpes possibles, une seule reproduit le total
    assert len(lignes[1].options) > 1
    sol = solve(lignes, total)
    assert sol is not None and sol[1] == (424252, 380000)


def test_total_incoherent_refuse():
    lignes, _ = parse(TEXTE, {})
    assert solve(lignes, (1, 1)) is None
