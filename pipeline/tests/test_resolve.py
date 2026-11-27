from bercyverse.resolve_credits import parse_lines, solve

# Deux opérateurs aux nombres de 3 chiffres collés : chaque ligne seule est ambiguë, mais les
# totaux n'admettent qu'une seule découpe.
PAGE = """RECAPITULATION DES CREDITS ALLOUES PAR LE PROGRAMME AUX OPERATEURS
Alpha (P100) 100 200 300 400
Subvention pour charges de service public 100 200 300 400
Beta (P100) 1 2 3 4
Subvention pour charges de service public 1 2 3 4
Total 101 202 303 404
Total des subventions pour charges de service public 101 202 303 404
"""


def test_solver_resolves_unique_solution():
    lines, _, _ = parse_lines(1, PAGE, False)
    assert solve(lines) == "somme"
    natures = [l for l in lines if l.kind == "nature"]
    assert natures[0].solved == (100, 200, 300, 400) and natures[1].solved == (1, 2, 3, 4)


def test_solver_refuses_inconsistent_totals():
    wrong = PAGE.replace("Total 101 202 303 404", "Total 999 202 303 404")
    lines, _, _ = parse_lines(1, wrong, False)
    assert solve(lines) == "aucune"
    assert all(l.solved is None for l in lines if l.kind == "nature")


def test_solver_refuses_genuine_ambiguity():
    # un seul opérateur, un seul total : « 100 200 300 400 » reste lisible mais on ajoute une vraie ambiguïté
    page = """RECAPITULATION DES CREDITS ALLOUES PAR LE PROGRAMME AUX OPERATEURS
Alpha (P100) 100 200 300 400 500 600
Subvention pour charges de service public 100 200 300 400 500 600
Total 100 200 300 400 500 600
Total des subventions pour charges de service public 100 200 300 400 500 600
"""
    lines, _, _ = parse_lines(1, page, False)
    assert solve(lines) != "somme"
