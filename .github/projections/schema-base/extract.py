"""Projection « schema-base » : tables, colonnes et clés étrangères de la base PostgreSQL.

Source unique : pipeline/src/bercyverse/schema.sql (create table et alter table … add column).
Les identifiants sont des noms (table:organismes, column:organismes/nom) : réordonner
les colonnes ou reformater le fichier ne change rien.
"""

import os
import re

from projections import request, result

SQL = "pipeline/src/bercyverse/schema.sql"
MOTS_CLES = {"primary", "foreign", "unique", "constraint", "check", "exclude"}
FIN_TYPE = re.compile(r"\s+(not\s+null|null|references|primary\s+key|default|unique|generated|check|collate)\b", re.I)


def morceaux(corps):
    """Découpe le corps d'un create table aux virgules de premier niveau."""
    out, prof, cur = [], 0, ""
    for c in corps:
        if c == "(":
            prof += 1
        elif c == ")":
            prof -= 1
        if c == "," and prof == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += c
    if cur.strip():
        out.append(cur.strip())
    return out


def cols(s):
    return [x.strip() for x in s.split(",")]


chemin = os.path.join(request.root, SQL)
with open(chemin, encoding="utf-8") as f:
    texte = re.sub(r"--[^\n]*", "", f.read())

entites, relations = {}, {}
preuve = [{"kind": "file", "source": SQL}]


def table(nom):
    entites[f"table:{nom}"] = {"kind": "table", "label": nom, "evidence": preuve}


def colonne(t, ligne, pk_table):
    nom, reste = ligne.split(None, 1)
    m = FIN_TYPE.search(" " + reste)
    typ = (" " + reste)[: m.start()].strip() if m else reste.strip()
    bas = reste.lower()
    entites[f"column:{t}/{nom}"] = {
        "kind": "column",
        "label": nom,
        "data": {
            "type": typ,
            "nullable": "not null" not in bas and "primary key" not in bas and nom not in pk_table,
            "primaryKey": "primary key" in bas or nom in pk_table,
        },
        "evidence": preuve,
    }
    relations[f"contains:{t}/{nom}"] = {"kind": "contains", "from": f"table:{t}", "to": f"column:{t}/{nom}"}
    r = re.search(r"references\s+(\w+)\s*\(([^)]*)\)", reste, re.I)
    if r:
        cle_etrangere(t, [nom], r.group(1), cols(r.group(2)))


def cle_etrangere(t, colonnes, cible, principales):
    rid = f"foreign-key:{t}({','.join(colonnes)})->{cible}"
    relations[rid] = {
        "kind": "foreign-key",
        "from": f"table:{t}",
        "to": f"table:{cible}",
        "data": {"columns": colonnes, "principalColumns": principales},
    }


for instr in texte.split(";"):
    m = re.match(r"\s*create\s+table\s+(?:if\s+not\s+exists\s+)?(\w+)\s*\((.*)\)\s*$", instr, re.I | re.S)
    if m:
        t, corps = m.group(1), m.group(2)
        table(t)
        parts = morceaux(corps)
        pk = set()
        for p in parts:
            k = re.match(r"primary\s+key\s*\(([^)]*)\)", p, re.I)
            if k:
                pk |= set(cols(k.group(1)))
        for p in parts:
            premier = p.split(None, 1)[0].lower()
            if premier not in MOTS_CLES:
                colonne(t, p, pk)
                continue
            fk = re.match(r"(?:constraint\s+\w+\s+)?foreign\s+key\s*\(([^)]*)\)\s*references\s+(\w+)\s*\(([^)]*)\)", p, re.I)
            if fk:
                cle_etrangere(t, cols(fk.group(1)), fk.group(2), cols(fk.group(3)))
        continue
    a = re.match(r"\s*alter\s+table\s+(\w+)\s+add\s+column\s+(?:if\s+not\s+exists\s+)?(.*)$", instr, re.I | re.S)
    if a:
        colonne(a.group(1), a.group(2).strip(), set())

if not entites:
    raise SystemExit(f"aucune table trouvée dans {SQL}")

# une clé étrangère vers une table absente du fichier serait une relation sans extrémité
for rid, r in list(relations.items()):
    if r["to"] not in entites:
        raise SystemExit(f"{rid} : table cible absente de {SQL}")

result(entities=entites, relationships=relations, schema="database/v0")
