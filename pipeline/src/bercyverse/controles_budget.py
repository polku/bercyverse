"""Observations des notes d'exécution budgétaire (NEB) de la Cour des comptes sur une mission ou un programme.

Une NEB analyse une mission. On lit sa synthèse et ses recommandations (début de la note) ; chaque observation vise
la mission entière, ou un programme quand le texte le nomme. Même règle d'or que pour les organismes (`controles.py`) :
extrait recopié MOT POUR MOT de la page citée, résumé sans chiffre nouveau ; un programme doit être nommé dans
l'extrait ou juste avant (« programme 150 », « P150 »).

Étapes : `prepare-controles-budget` (pages à lire, par note) -> lecture -> `load-controles-budget` (validation, chargement).
"""

import json
import re
from collections import Counter
from pathlib import Path

import psycopg

from .controles import KINDS
from .extract_validate import norm
from .performance import norm as norm_mots  # minuscules, sans accents ni ponctuation

_PROG = re.compile(r"(?:programmes?|prog\.?|\bP)\s*(?:n°\s*)?(\d{3})\b", re.I)
# « programme 150 », « P150 », « programme budgétaire 141 », « les programmes 380 et 113 », « programmes 751, 752 et 753 »
_PROGS = re.compile(r"(?:\bprogrammes?(?:\s+budg[ée]taires?)?|\bprog\.?|\bP)\s*(?:n°\s*)?(\d{3}(?:\s*(?:,|et|ou)\s*\d{3})*)\b", re.I)
_STOP = set("de des du la le les l et a au aux en pour ou d sur etat".split())


def programmes_nommes(texte: str) -> set[int]:
    return {int(n) for g in _PROGS.findall(texte) for n in re.findall(r"\d{3}", g)}


def _mots(s: str) -> set[str]:
    return {w[:6] for w in norm_mots(s).split() if w not in _STOP and len(w) > 1}


def mission_de(titre: str, texte: str, missions: list[str], prog_mission: dict[int, str]) -> str | None:
    """Mission analysée par une NEB : nom très proche de celui du titre (au moins la moitié des mots en commun), sinon
    mission dont relèvent au moins 80 % des programmes cités (30 citations au moins). None pour les notes hors graphe
    (comptes de commerce, recettes…)."""
    a = _mots(titre.split(" - ")[-1])
    if a and missions:
        best = max(missions, key=lambda m: len(a & _mots(m)) / len(a | _mots(m)))
        if len(a & _mots(best)) / len(a | _mots(best)) >= 0.5:
            return best
    cites = Counter(prog_mission[int(k)] for k in _PROG.findall(texte) if int(k) in prog_mission)
    total = sum(cites.values())
    if total >= 30:
        m, n = cites.most_common(1)[0]
        if n / total >= 0.8:
            return m
    return None


def pages_a_lire(pages: list[tuple[int, str]]) -> list[int]:
    """Synthèse et recommandations : de l'en-tête « Synthèse » ou « Recommandations » jusqu'à « Introduction »."""
    out, dedans = [], False
    for no, tx in pages:
        tete = tx.strip()[:200]
        if no <= 4 and "Sommaire" in tete:
            continue
        if re.match(r"\s*(Synth[èe]se|SYNTH[ÈE]SE|Recommandations)\b", tete):
            dedans = True
        elif re.match(r"\s*(Introduction|INTRODUCTION)\b", tete):
            dedans = False
        if dedans and no < 20:
            out.append(no)
    return out


def _contexte(conn: psycopg.Connection) -> tuple[list[str], dict[int, str], dict[int, str]]:
    pm, pt = {}, {}
    for code, titre, mission in conn.execute("select code, title, mission from programmes"):
        pm[code], pt[code] = mission, titre
    return sorted({m for m in pm.values() if m}), pm, pt


def prepare(conn: psycopg.Connection, out_dir: Path) -> dict[str, int]:
    missions, pm, pt = _contexte(conn)
    out_dir.mkdir(parents=True, exist_ok=True)
    st: Counter = Counter()
    for doc, titre in conn.execute("select id, title from documents where doc_type = 'NEB' order by id").fetchall():
        pages = conn.execute("select page_no, text from pages where document_id = %s order by page_no", (doc,)).fetchall()
        mission = mission_de(titre, " ".join(t for _, t in pages), missions, pm)
        if not mission:
            st["notes hors graphe"] += 1
            continue
        sel = pages_a_lire(pages)
        if not sel:
            st["notes sans synthèse repérée"] += 1
            continue
        (out_dir / f"doc{doc}.json").write_text(json.dumps({
            "document_id": doc, "titre": titre, "mission": mission,
            "programmes": [{"code": c, "titre": pt[c]} for c in sorted(pm) if pm[c] == mission],
            "pages": [{"page_no": no, "texte": t} for no, t in pages if no in sel],
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        st["notes"] += 1
        st["pages"] += len(sel)
    return dict(st)


def validate(conn: psycopg.Connection, data: dict) -> tuple[list[dict], list[str]]:
    """Observations valides et erreurs. Cible : "mission" ou "P150" (programme de la mission, nommé près de l'extrait)."""
    missions, pm, _ = _contexte(conn)
    doc = data["document_id"]
    titre = conn.execute("select title from documents where id = %s", (doc,)).fetchone()[0]
    brut = conn.execute("select page_no, text from pages where document_id = %s", (doc,)).fetchall()
    mission = mission_de(titre, " ".join(t for _, t in brut), missions, pm)
    pages = {p: norm(t) for p, t in brut}
    ok, err, vus = [], [], set()
    for i, o in enumerate(data.get("observations", [])):
        tag = f"obs #{i} ({o.get('cible')}, p.{o.get('page_no')})"
        try:
            if mission is None:
                raise ValueError("note sans mission du graphe")
            page = pages.get(o["page_no"])
            if page is None:
                raise ValueError("page inexistante")
            if o["kind"] not in KINDS:
                raise ValueError(f"kind inconnu : {o['kind']}")
            ex, summ = norm(o["excerpt"]), norm(o["summary"])
            if not 40 <= len(ex) <= 700:
                raise ValueError(f"extrait de {len(ex)} caractères (attendu 40 à 700)")
            if ex not in page:
                raise ValueError("extrait absent de la page (non recopié mot pour mot)")
            if sum(c.isalpha() for c in ex) / len(ex) < 0.6:
                raise ValueError("extrait essentiellement numérique")
            if not 15 <= len(summ) <= 320:
                raise ValueError("résumé de longueur invalide")
            nums = set(re.findall(r"\d[\d  ,.]*", summ)) - set(re.findall(r"\d[\d  ,.]*", ex))
            if any(re.sub(r"\D", "", n) and re.sub(r"\D", "", n) not in re.sub(r"\D", "", ex) for n in nums):
                raise ValueError("le résumé contient un chiffre absent de l'extrait")
            cible = str(o["cible"])
            prog = None
            if cible != "mission":
                m = re.fullmatch(r"P(\d{3})", cible)
                if not m or int(m.group(1)) not in pm:
                    raise ValueError("cible inconnue (attendu « mission » ou « P150 »)")
                prog = int(m.group(1))
                if pm[prog] != mission:
                    raise ValueError("programme d'une autre mission")
                pos = page.index(ex)
                if prog not in programmes_nommes(page[max(0, pos - 500): pos + len(ex)]):
                    raise ValueError("le programme n'est pas nommé dans l'extrait ni juste avant")
            k = (cible, o["page_no"], ex)
            if k in vus:
                raise ValueError("doublon")
            vus.add(k)
            ok.append(dict(mission=None if prog else mission, programme_code=prog, document_id=doc, page_no=o["page_no"],
                           kind=o["kind"], summary=o["summary"], excerpt=o["excerpt"]))
        except (ValueError, KeyError, TypeError) as e:
            err.append(f"{tag} : {e}")
    return ok, err


def load_all(conn: psycopg.Connection, directory: Path) -> dict:
    """Valide tous les fichiers ; ne charge rien si une observation est rejetée (on corrige d'abord)."""
    st: dict = {"fichiers": 0, "valides": 0, "rejetees": [], "chargees": 0}
    garder: list[dict] = []
    for f in sorted(directory.glob("doc*.json")):
        ok, err = validate(conn, json.loads(f.read_text(encoding="utf-8")))
        st["fichiers"] += 1
        st["valides"] += len(ok)
        st["rejetees"] += [f"{f.name}: {e}" for e in err]
        garder += ok
    if not st["rejetees"]:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("delete from observations_budget")
            for o in garder:
                cur.execute("""insert into observations_budget (mission, programme_code, document_id, page_no, kind,
                                 summary, excerpt)
                               values (%(mission)s, %(programme_code)s, %(document_id)s, %(page_no)s, %(kind)s,
                                 %(summary)s, %(excerpt)s) on conflict do nothing""", o)
                st["chargees"] += cur.rowcount
    return st
