"""Observations des organes de contrôle : préparation des candidats, validation mécanique, chargement.

Règle d'or : une observation n'est retenue que si son extrait existe MOT POUR MOT dans la page citée, que
l'organisme y est nommé (dans l'extrait ou juste avant), et que son résumé n'introduit aucun chiffre nouveau.
"""

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from .extract_validate import norm
from .referentiel import split_sigle

KINDS = {"dysfonctionnement", "redondance", "recommandation", "alerte", "constat"}
_EVAL = re.compile(r"recommand|constat|insuffisan|défaillan|dysfonction|redondan|doublon|alerte|critique|dérive|"
                   r"retard|non[- ]respect|irrégularit|fragilit|chevauchement|complexit|manque|difficult", re.I)


# Sigles homonymes d'autres entités : la page doit contenir un indice de l'organisme visé, sinon on ne rattache pas.
# (BPI = aussi Bpifrance / BPI Assurance Export ; CNES = aussi Crédit national des épiceries solidaires ;
#  CEA = aussi un sigle de congés.) Liste à compléter au fil des faux positifs constatés.
CONTEXTE_REQUIS = {
    "bpi": re.compile(r"Biblioth[eè]que publique d.information|Centre Pompidou|Pompidou", re.I),
    "cnes": re.compile(r"spatia|Centre national d.[ée]tudes spatiales|Toulouse|Kourou|Ariane", re.I),
    "cea": re.compile(r"[ée]nergie atomique|nucl[ée]aire|CEA[- ](?:Saclay|Cadarache|DAM|List|Leti)|Commissariat", re.I),
    # sigles constatés ambigus par les agents d'extraction (IPP = Institut des politiques publiques, MNS = montant net
    # social, GIP = groupement d'intérêt public, FNAP = fonds pour l'archéologie préventive, ANS = agence du numérique
    # en santé, etc.)
    "ipp": re.compile(r"Polytechnique", re.I),
    "mns": re.compile(r"Mus[ée]e national du sport", re.I),
    "gip": re.compile(r"biologique|Agence BIO", re.I),
    "fnap": re.compile(r"aides? [àa] la pierre|logement social|logement", re.I),
    "ans": re.compile(r"sport|Agence nationale du sport", re.I),
    "ini": re.compile(r"Invalides", re.I),
    "asc": re.compile(r"service civique", re.I),
    "ecole-nationale-des-sports-de-montagne": re.compile(r"montagne|alpinisme|ski\b", re.I),
    "cnc": re.compile(r"cin[ée]ma|image anim[ée]e", re.I),
    "cnm": re.compile(r"musique", re.I),
}


# Noms courts sans sigle, trop brefs pour la règle générale (≥ 3 mots) mais sans homonyme courant : à compléter.
NOMS_COURTS = {
    "franceagrimer": r"FranceAgriMer",
    "pass-culture": r"pass Culture",
    "cinematheque-francaise": r"Cin[ée]math[èe]que",
    # ENSM désigne aussi l'École nationale supérieure maritime : voir CONTEXTE_REQUIS (clé = slug).
    "ecole-nationale-des-sports-de-montagne": r"[ÉE]cole nationale des sports de montagne|\bENSM\b",
    # « l'École » ou « Centrale Marseille » ; ECN/ECM sont repris des rapports de la Cour qui leur sont consacrés
    "ecole-centrale-de-marseille": r"[ÉE]cole centrale de Marseille|Centrale Marseille|(?-i:\bECM\b)",
    "ecole-centrale-de-nantes": r"[ÉE]cole centrale de Nantes|Centrale Nantes|(?-i:\bECN\b)",
}


_VARIANTES = {"a": "aàâä", "c": "cç", "e": "eéèêë", "i": "iîï", "o": "oôö", "u": "uùûü", "'": "'’"}


def _souple(s: str, casse: bool = False) -> str:
    """Motif qui tolère les accents (« EPIDE » trouve « ÉPIDE ») et les deux apostrophes ; casse ignorée sauf `casse`."""
    out = []
    for ch in s:
        v = _VARIANTES.get(ch.lower())
        if v:
            if casse and ch.isupper():
                v = v.upper()
            elif not casse:
                v = v + v.upper()
            out.append("[" + re.escape(v) + "]")
        else:
            out.append(re.escape(ch) if casse or not ch.isalpha() else f"[{ch.lower()}{ch.upper()}]")
    return "".join(out)


def org_patterns(conn: psycopg.Connection) -> dict[str, tuple[str, re.Pattern]]:
    """slug -> (nom, motif de mention). Sigle (≥3 car., casse respectée) ou nom complet (casse ignorée),
    sans tenir compte des accents ni du type d'apostrophe."""
    out = {}
    for slug, name in conn.execute("select slug, name from organismes where kind <> 'categorie'"):
        s, rest = split_sigle(name)
        alts = []
        if s and len(s) >= 3 and not s.islower():
            alts.append(r"\b" + _souple(s, casse=True) + r"\b")
            if len(s) >= 4 and s.isalpha():  # la Cour écrit « Céreq », « Andra », « Onisep » : sigle lu comme un nom
                alts.append(r"\b" + _souple(s.capitalize(), casse=True) + r"\b")
        if len(rest.split()) >= 3:
            alts.append(_souple(rest))
        if slug in NOMS_COURTS:
            out[slug] = (name, re.compile(NOMS_COURTS[slug], re.I))
        elif alts:
            out[slug] = (name, re.compile("|".join(alts)))
    return out


_PATS: dict[int, dict] = {}


def organismes_nommes(conn: psycopg.Connection, extrait: str, doc: int, page: int) -> list[str]:
    """Slugs des organismes nommés dans un extrait (motifs de `org_patterns`) ; pour un sigle homonyme
    (`CONTEXTE_REQUIS`), la page citée doit contenir l'indice de l'organisme visé."""
    pats = _PATS.setdefault(id(conn), org_patterns(conn))
    out = []
    for s, (_, rx) in pats.items():
        if rx.search(extrait):
            if s in CONTEXTE_REQUIS:
                tx = conn.execute("select text from pages where document_id=%s and page_no=%s", (doc, page)).fetchone()
                if not tx or not CONTEXTE_REQUIS[s].search(tx[0]):
                    continue
            out.append(s)
    return out


def prepare(conn: psycopg.Connection, out_dir: Path) -> dict[int, int]:
    """Écrit un fichier de pages candidates par document (organisme cité + vocabulaire évaluatif)."""
    pats = org_patterns(conn)
    cand: dict[int, list[dict]] = defaultdict(list)
    for doc, pg, tx, typ in conn.execute(
            """select p.document_id, p.page_no, p.text, d.doc_type from pages p join documents d on d.id=p.document_id
               where d.doc_type in ('NEB','SENAT_SYN','CC_ORGANISME') order by 1,2""").fetchall():
        # rapport consacré à un organisme : la synthèse et les recommandations (premières pages) l'évaluent
        # d'un bout à l'autre, même sans le vocabulaire de `_EVAL`
        if not _EVAL.search(tx) and not (typ == "CC_ORGANISME" and pg <= 12):
            continue
        ms = [{"slug": s, "nom": n} for s, (n, rx) in pats.items()
              if rx.search(tx) and (s not in CONTEXTE_REQUIS or CONTEXTE_REQUIS[s].search(tx))]
        if ms:
            cand[doc].append({"page_no": pg, "organismes": ms})
    out_dir.mkdir(parents=True, exist_ok=True)
    titles = dict(conn.execute("select id, title from documents").fetchall())
    for doc, pages in cand.items():
        (out_dir / f"doc{doc}.json").write_text(
            json.dumps({"document_id": doc, "titre": titles[doc], "pages": pages}, ensure_ascii=False, indent=1),
            encoding="utf-8")
    return {d: len(p) for d, p in cand.items()}


@dataclass
class Report:
    valid: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def validate(conn: psycopg.Connection, data: dict) -> Report:
    rep = Report()
    doc = data["document_id"]
    pats = org_patterns(conn)
    pages = {p: norm(t) for p, t in conn.execute("select page_no, text from pages where document_id=%s", (doc,))}
    ids = dict(conn.execute("select slug, id from organismes").fetchall())
    # rapport consacré à un organisme (nommé dans le titre) : « l'établissement » ou « l'Office » le désigne lui
    titre, typ = conn.execute("select coalesce(title, ''), doc_type from documents where id=%s", (doc,)).fetchone()
    sujet = {s for s, (_, rx) in pats.items() if typ == "CC_ORGANISME" and rx.search(titre)}
    seen = set()
    for i, o in enumerate(data.get("observations", [])):
        tag = f"obs #{i} ({o.get('organisme')}, p.{o.get('page_no')})"
        try:
            page = pages.get(o["page_no"])
            if page is None:
                raise ValueError("page inexistante")
            ex, summ = norm(o["excerpt"]), norm(o["summary"])
            if o["kind"] not in KINDS:
                raise ValueError(f"kind inconnu : {o['kind']}")
            if o["organisme"] not in ids or o["organisme"] not in pats:
                raise ValueError("organisme inconnu ou non repérable par son nom")
            if not 40 <= len(ex) <= 700:
                raise ValueError(f"extrait de {len(ex)} caractères (attendu 40 à 700)")
            if page.count(ex) < 1:
                raise ValueError("extrait absent de la page (non recopié mot pour mot)")
            letters = sum(c.isalpha() for c in ex)
            if letters / max(1, len(ex)) < 0.6:
                raise ValueError("extrait essentiellement numérique (tableau, pas une observation)")
            if o["organisme"] in CONTEXTE_REQUIS and not CONTEXTE_REQUIS[o["organisme"]].search(page):
                raise ValueError("sigle ambigu : la page ne contient aucun indice de l'organisme visé")
            pos = page.index(ex)
            if o["organisme"] not in sujet and not pats[o["organisme"]][1].search(page[max(0, pos - 500): pos + len(ex)]):
                raise ValueError("l'organisme n'est pas nommé dans l'extrait ni juste avant")
            if not 15 <= len(summ) <= 320:
                raise ValueError("résumé de longueur invalide")
            new_nums = set(re.findall(r"\d[\d  ,.]*", summ)) - set(re.findall(r"\d[\d  ,.]*", ex))
            if any(re.sub(r"\D", "", n) and re.sub(r"\D", "", n) not in re.sub(r"\D", "", ex) for n in new_nums):
                raise ValueError("le résumé contient un chiffre absent de l'extrait")
            k = (o["organisme"], o["page_no"], ex)
            if k in seen:
                raise ValueError("doublon")
            seen.add(k)
            rep.valid.append({**o, "document_id": doc, "organisme_id": ids[o["organisme"]]})
        except (ValueError, KeyError, TypeError) as e:
            rep.errors.append(f"{tag} : {e}")
    return rep


def load(conn: psycopg.Connection, rep: Report) -> int:
    n = 0
    with conn.transaction(), conn.cursor() as cur:
        for o in rep.valid:
            cur.execute(
                """insert into observations_controle (organisme_id, document_id, page_no, kind, summary, excerpt)
                   values (%(organisme_id)s, %(document_id)s, %(page_no)s, %(kind)s, %(summary)s, %(excerpt)s)
                   on conflict do nothing""", o)
            n += cur.rowcount
    return n


def _match(o: dict, doc: int, rule: dict) -> bool:
    if rule["document_id"] != doc or rule["page_no"] != o.get("page_no") or rule["organisme"] != o.get("organisme"):
        return False
    return "debut" not in rule or norm(o.get("excerpt", "")).startswith(norm(rule["debut"]))


def load_all(conn: psycopg.Connection, directory: Path, review_path: Path) -> dict:
    """Valide tous les fichiers d'observations, applique la relecture manuelle (exclusions / corrections), charge."""
    review = json.loads(review_path.read_text(encoding="utf-8")) if review_path.exists() else {}
    excl, corr = review.get("exclure", []), review.get("corriger", [])
    st = {"fichiers": 0, "valides": 0, "rejetees": [], "exclues": 0, "corrigees": 0, "chargees": 0, "regles_inutilisees": []}
    used: set[int] = set()
    keep: list[dict] = []
    for f in sorted(directory.glob("doc*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        doc = data["document_id"]
        st["fichiers"] += 1
        for o in data.get("observations", []):
            for i, c in enumerate(corr):
                if _match(o, doc, c):
                    o["excerpt"], o["summary"] = c["excerpt"], c["summary"]
                    st["corrigees"] += 1
                    used.add(("c", i))
        rep = validate(conn, data)
        st["rejetees"] += [f"{f.name}: {e}" for e in rep.errors]
        for o in rep.valid:
            hit = [i for i, r in enumerate(excl) if _match(o, doc, r)]
            if hit:
                st["exclues"] += 1
                used.update(("e", i) for i in hit)
            else:
                keep.append(o)
        st["valides"] += len(rep.valid)
    st["regles_inutilisees"] = [f"exclure[{i}]" for i in range(len(excl)) if ("e", i) not in used] + \
                               [f"corriger[{i}]" for i in range(len(corr)) if ("c", i) not in used]
    if not st["rejetees"]:
        st["chargees"] = load(conn, Report(valid=keep))
    return st
