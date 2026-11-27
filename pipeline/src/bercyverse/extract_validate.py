"""Validation mécanique des extractions faites par un agent, puis chargement en base.

Principe : on ne fait pas confiance à l'extracteur. Un fait n'est chargé que si
1. sa ligne source (`excerpt`) existe mot pour mot dans la page citée ;
2. le nombre se trouve bien à la colonne annoncée (AE/CP, LFI 2025/PLF 2026) ;
3. il n'est pas un doublon et ses champs sont dans les valeurs autorisées.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

# metric, period -> position du nombre parmi les N dernières colonnes de la ligne
CREDIT_COLS = {("credits_ae", "LFI 2025"): 0, ("credits_cp", "LFI 2025"): 1,
               ("credits_ae", "PLF 2026"): 2, ("credits_cp", "PLF 2026"): 3}
ETPT_COLS = {("LFI 2025"): 0, ("PLF 2026"): 1}
_NUM = re.compile(r"\d{1,3}(?: \d{3})*")


def norm(s: str) -> str:
    """Espaces (y compris insécables) réduits à un seul espace."""
    return re.sub(r"[\s  ]+", " ", s).strip()


def _segmentations(tokens: list[str], n: int) -> list[list[int]]:
    """Toutes les façons de découper `tokens` en `n` nombres français (groupes de 3 chiffres
    séparés par des espaces : un nombre = 1 à 3 chiffres, puis des groupes de exactement 3)."""
    if n == 0:
        return [[]] if not tokens else []
    out = []
    for end in range(1, len(tokens) + 1):
        group = tokens[:end]
        if len(group[0]) > 3 or any(len(t) != 3 for t in group[1:]):
            break
        if group[0] == "0" and len(group) > 1:
            break  # « 0 206 000 » n'est pas un nombre : zéro ne se suit jamais d'autres groupes
        if len(group[0]) > 1 and group[0].startswith("0"):
            continue
        for rest in _segmentations(tokens[end:], n - 1):
            out.append([int("".join(group))] + rest)
    return out


def column_values(line: str, n: int) -> list[int] | None:
    """Les `n` derniers nombres de la ligne, ou None si la découpe est impossible ou ambiguë."""
    tokens = re.sub(r"\(P\d+\)", " ", line).split()
    run: list[str] = []
    for t in reversed(tokens):
        if not t.isdigit():
            break
        run.append(t)
    run.reverse()
    if len(run) < n:
        return None
    found = _segmentations(run, n)
    return found[0] if len(found) == 1 else None


@dataclass
class Report:
    valid_facts: list[dict] = field(default_factory=list)
    valid_missions: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def derive_programme(page: str, f: dict) -> tuple[int | None, str | None]:
    """Code programme LITTÉRAL : le dernier « (Pxxx) » qui précède la ligne source dans la page.
    Renvoie (code, avertissement). Ne devine rien : si la ligne est répétée dans la page ou si
    aucun « (Pxxx) » ne la précède (suite de tableau), renvoie (None, …) et on garde la valeur déclarée."""
    ex = norm(f["excerpt"])
    if page.count(ex) != 1:
        return None, "ligne source répétée dans la page : rattachement à l'opérateur non vérifiable"
    before = page[: page.index(ex)]
    codes = list(re.finditer(r"\(P(\d+)\)", before))
    if not codes:
        return None, None  # suite de tableau d'une page précédente
    last = codes[-1]
    window = before[max(0, last.start() - 260): last.start()].lower()
    token = re.sub(r"[^\w]", "", norm(f["operateur"]).split(" ")[0].lower())
    warn = None
    if token and token not in re.sub(r"[^\w\s]", "", window):
        warn = "opérateur non retrouvé sur la ligne d'en-tête du programme"
    return int(last.group(1)), warn


def validate(conn: psycopg.Connection, data: dict) -> Report:
    rep = Report()
    doc_id = data["document_id"]
    pages = {p: norm(t) for p, t in conn.execute(
        "select page_no, text from pages where document_id = %s", (doc_id,))}
    seen: set[tuple] = set()

    for i, f in enumerate(data.get("facts", [])):
        tag = f"fait #{i} ({f.get('operateur')}, p.{f.get('page_no')}, {f.get('metric')} {f.get('period')})"
        try:
            page = pages.get(f["page_no"])
            if page is None:
                raise ValueError("page inexistante")
            ex = norm(f["excerpt"])
            if ex not in page:
                raise ValueError("excerpt absent du texte de la page")
            metric, period, value = f["metric"], f["period"], f["value"]
            last_line = norm(f["excerpt"].splitlines()[-1]) if f["excerpt"].strip() else ""
            if metric in ("credits_ae", "credits_cp"):
                idx = CREDIT_COLS.get((metric, period))
                cols = column_values(last_line, 4) if idx is not None else None
                if cols is None:
                    raise ValueError("ligne ambiguë ou incomplète : 4 colonnes non déterminables")
                expected = cols[idx]
                unit = "EUR"
                code, warn = derive_programme(page, f)
                if warn:
                    rep.warnings.append(f"{tag} : {warn}")
                if code is not None and f.get("programme_code") != code:
                    rep.warnings.append(f"{tag} : code programme {f.get('programme_code')} remplacé par le libellé du document (P{code})")
                    f = {**f, "programme_code": code}
            elif metric in ("etpt_sous_plafond", "etpt_hors_plafond"):
                idx = ETPT_COLS.get(period)
                cols = column_values(last_line, 2) if idx is not None else None
                if cols is None:
                    raise ValueError("ligne ambiguë ou incomplète : 2 colonnes non déterminables")
                expected = cols[idx]
                unit = "ETPT"
            else:
                raise ValueError("metric inconnue")
            if f.get("unit") != unit:
                raise ValueError(f"unité {f.get('unit')} au lieu de {unit}")
            if int(value) != expected:
                raise ValueError(f"valeur {value} ≠ {expected} lu à la colonne attendue")
            key = (f["page_no"], f["operateur"], f.get("programme_code"), metric,
                   f.get("nature") or "", period)
            if key in seen:
                raise ValueError("doublon")
            seen.add(key)
            rep.valid_facts.append({**f, "document_id": doc_id})
        except (ValueError, KeyError, TypeError) as e:
            rep.errors.append(f"{tag} : {e}")

    for i, m in enumerate(data.get("missions", [])):
        page = pages.get(m.get("page_no"))
        if page is None or norm(m.get("excerpt", "")) not in page or not m.get("summary"):
            rep.errors.append(f"mission #{i} ({m.get('operateur')}) : excerpt absent de la page ou résumé vide")
        else:
            rep.valid_missions.append({**m, "document_id": doc_id})
    return rep


def unconfirmed_attributions(conn: psycopg.Connection, rep: Report) -> list[str]:
    """Recoupe l'attribution des emplois : pour chaque opérateur, la paire (LFI 2025, PLF 2026) de
    « sous plafond » doit aussi apparaître dans une AUTRE page (tableau consolidé) qui cite
    l'opérateur. Avertissement seulement : un défaut ne rejette pas le fait, mais doit être relu."""
    if not rep.valid_facts:
        return []
    doc_id = rep.valid_facts[0]["document_id"]
    pages = {p: norm(t) for p, t in conn.execute(
        "select page_no, text from pages where document_id = %s", (doc_id,))}
    pairs: dict[tuple[str, int], dict[str, int]] = {}
    for f in rep.valid_facts:
        if f["metric"] == "etpt_sous_plafond":
            pairs.setdefault((f["operateur"], f["page_no"]), {})[f["period"]] = int(f["value"])
    warn = []
    for (op, pg), v in pairs.items():
        if len(v) < 2:
            continue
        fa, fb = (f"{v[k]:,}".replace(",", " ") for k in ("LFI 2025", "PLF 2026"))
        key = re.escape(re.split(r"\s+-\s+|\s", op.strip())[0])
        if not any(p != pg and re.search(key, t, re.I) and fa in t and fb in t for p, t in pages.items()):
            warn.append(f"{op} (p.{pg}) : sous plafond {v['LFI 2025']}/{v['PLF 2026']} non retrouvé sur une autre page")
    return warn


def load(conn: psycopg.Connection, rep: Report) -> tuple[int, int]:
    nf = nm = 0
    with conn.transaction(), conn.cursor() as cur:
        for f in rep.valid_facts:
            cur.execute(
                """insert into faits_operateurs (document_id, page_no, operateur, programme_code,
                       metric, nature, period, value, unit, excerpt)
                   values (%(document_id)s, %(page_no)s, %(operateur)s, %(programme_code)s, %(metric)s,
                       %(nature)s, %(period)s, %(value)s, %(unit)s, %(excerpt)s)
                   on conflict do nothing""", f)
            nf += cur.rowcount
        for m in rep.valid_missions:
            cur.execute(
                """insert into missions_operateurs (document_id, page_no, operateur, summary, excerpt)
                   values (%(document_id)s, %(page_no)s, %(operateur)s, %(summary)s, %(excerpt)s)
                   on conflict do nothing""", m)
            nm += cur.rowcount
    return nf, nm


def validate_file(conn: psycopg.Connection, path: Path, do_load: bool = False) -> Report:
    rep = validate(conn, json.loads(path.read_text(encoding="utf-8")))
    if do_load:
        load(conn, rep)
    return rep
