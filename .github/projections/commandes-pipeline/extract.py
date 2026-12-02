"""Projection « commandes-pipeline » : les commandes du CLI `bercyverse` et les modules qu'elles appellent.

Lu par analyse syntaxique (ast), sans exécuter le code :
- chaque fonction décorée @app.command(...) de cli.py devient une commande ;
- ses imports internes (`from . import x`, `from .x import y`, au niveau du module ou dans
  la fonction) deviennent des relations commande → module ;
- les imports entre modules du paquet deviennent des relations module → module.
"""

import ast
import os

from projections import request, result

PAQUET = "pipeline/src/bercyverse"


def fichiers():
    # fichiers .py directement dans le paquet ; une autre révision est extraite dans une copie sans git
    d = os.path.join(request.root, PAQUET)
    return sorted(f"{PAQUET}/{f}" for f in os.listdir(d) if f.endswith(".py"))


def imports_internes(noeud):
    """Modules du paquet importés dans ce nœud (relatifs : `from . import x` ou `from .x import y`)."""
    mods = set()
    for n in ast.walk(noeud):
        if isinstance(n, ast.ImportFrom) and n.level == 1:
            if n.module:
                mods.add(n.module.split(".")[0])
            else:
                mods.update(a.name for a in n.names)
    return mods


def nom_commande(f):
    for d in f.decorator_list:
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "command":
            if d.args and isinstance(d.args[0], ast.Constant):
                return d.args[0].value
            return f.name.replace("_", "-")
    return None


src = fichiers()
modules = {os.path.basename(f)[:-3]: f for f in src if not f.endswith("__init__.py")}
entites, relations = {}, {}

for nom, chemin in modules.items():
    if nom == "cli":
        continue
    entites[f"module:{nom}"] = {"kind": "module", "label": nom, "evidence": [{"kind": "file", "source": chemin}]}

arbres = {}
for nom, chemin in modules.items():
    with open(os.path.join(request.root, chemin), encoding="utf-8") as f:
        arbres[nom] = ast.parse(f.read(), filename=chemin)

for nom, arbre in arbres.items():
    if nom == "cli":
        continue
    for m in sorted(imports_internes(arbre)):
        if m in modules and m != nom and m != "cli":
            relations[f"imports:{nom}->{m}"] = {"kind": "imports", "from": f"module:{nom}", "to": f"module:{m}"}

cli = arbres.get("cli")
if cli is None:
    raise SystemExit(f"{PAQUET}/cli.py introuvable")
communs = imports_internes(ast.Module(body=[n for n in cli.body if isinstance(n, ast.ImportFrom)], type_ignores=[]))
for f in cli.body:
    if not isinstance(f, ast.FunctionDef):
        continue
    cmd = nom_commande(f)
    if not cmd:
        continue
    doc = (ast.get_docstring(f) or "").split("\n")[0]
    entites[f"command:{cmd}"] = {
        "kind": "command",
        "label": cmd,
        "data": {"description": doc},
        "evidence": [{"kind": "file", "source": f"{PAQUET}/cli.py", "location": {"line": f.lineno, "column": 1}}],
    }
    # les imports du haut de cli.py ne valent que s'ils sont utilisés dans la commande
    noms_utilises = {n.id for n in ast.walk(f) if isinstance(n, ast.Name)}
    utilises = imports_internes(f) | {m for m in communs if m in noms_utilises}
    for m in sorted(utilises):
        # db (connexion à PostgreSQL) sert à presque toutes les commandes : le relier partout noierait le dessin
        if m in modules and m not in ("cli", "db"):
            relations[f"uses:{cmd}->{m}"] = {"kind": "uses", "from": f"command:{cmd}", "to": f"module:{m}"}

if not any(e["kind"] == "command" for e in entites.values()):
    raise SystemExit("aucune commande @app.command trouvée dans cli.py")

result(entities=entites, relationships=relations)
