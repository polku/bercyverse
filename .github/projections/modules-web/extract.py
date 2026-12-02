"""Projection « modules-web » : les modules de l'interface (web/src) et leurs imports.

Chaque fichier .ts/.tsx est un module ; un import relatif (`from './carte/couche'`) devient
une relation module → module ; un import de paquet npm (`react`, `sigma`…) une relation
module → paquet. Les imports de style (.css) et de ressources sont ignorés.
Lecture du texte source : pas de compilation, donc les imports dynamiques calculés échappent.
"""

import os
import re

from projections import request, result

RACINE = "web/src"
EXT = (".ts", ".tsx")
IMPORT = re.compile(
    r"""(?:^|\n)\s*(?:import|export)\s+(?:type\s+)?(?:[^'";]*?\s+from\s+)?['"]([^'"]+)['"]"""
    r"""|new\s+URL\(\s*['"]([^'"]+)['"]\s*,\s*import\.meta\.url"""
    r"""|import\(\s*['"]([^'"]+)['"]\s*\)""",
)


def fichiers():
    # parcours du dossier : une autre révision est extraite dans une copie qui n'est pas un dépôt git
    out = []
    for d, sous, fs in os.walk(os.path.join(request.root, RACINE)):
        sous[:] = [s for s in sous if s not in ("node_modules", "proto")]  # proto : prototypes jamais versionnés
        rel = os.path.relpath(d, request.root).replace(os.sep, "/")
        out += [f"{rel}/{f}" for f in fs if f.endswith(EXT) and not f.endswith(".d.ts")]
    return sorted(out)


def nom(f):
    return f[len(RACINE) + 1:].rsplit(".", 1)[0]


src = fichiers()
if not src:
    raise SystemExit(f"aucun fichier .ts/.tsx dans {RACINE}")
connus = {nom(f): f for f in src}
entites, relations = {}, {}

for f in src:
    n = nom(f)
    entites[f"module:{n}"] = {
        "kind": "component" if f.endswith(".tsx") else "module",
        "label": n,
        "evidence": [{"kind": "file", "source": f}],
    }

for f in src:
    n = nom(f)
    with open(os.path.join(request.root, f), encoding="utf-8") as h:
        texte = h.read()
    for m in IMPORT.finditer(texte):
        cible = next(g for g in m.groups() if g)
        if cible.startswith("."):
            base = os.path.normpath(os.path.join(os.path.dirname(n), cible)).replace(os.sep, "/")
            base = re.sub(r"\.(tsx?|js|mjs)$", "", base)
            for c in (base, base + "/index"):
                if c in connus and c != n:
                    relations[f"imports:{n}->{c}"] = {"kind": "imports", "from": f"module:{n}", "to": f"module:{c}"}
                    break
        else:
            paquet = "/".join(cible.split("/")[:2]) if cible.startswith("@") else cible.split("/")[0]
            if cible.endswith(".css"):
                continue
            entites[f"package:{paquet}"] = {"kind": "package", "label": paquet}
            relations[f"imports:{n}->{paquet}"] = {"kind": "imports", "from": f"module:{n}", "to": f"package:{paquet}"}

result(entities=entites, relationships=relations)
