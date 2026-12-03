"""Actions et sous-actions des programmes (PAP 2026) : montants et texte de présentation.

Montants : tableau « Éléments de synthèse du programme » (Justification au premier euro). Chaque ligne d'action ou de
sous-action porte 6 montants : AE titre 2, AE autres titres, AE total, puis les mêmes en CP. Les nombres sont écrits
avec des espaces entre milliers et collés les uns aux autres (« 350 000 000 0 350 000 000 ») : le découpage retenu est
le seul qui respecte titre 2 + autres = total, en AE comme en CP ; s'il y en a zéro ou plusieurs, la ligne est refusée.
Contrôles : les actions somment la ligne « Total » ; ce total égale les CP 2026 du programme (`credits_programmes`) ;
les sous-actions somment leur action (sinon elles sont écartées, l'action reste).

Texte : pages « Justification par action », passage qui suit le tableau de l'action ou « Contenu de la sous-action »,
jusqu'au premier intertitre en capitales. Recopié tel quel et en entier (seuls les sauts de ligne sont recollés) ;
l'export n'en met que le début dans la fiche (`couper`), le texte complet sert à la recherche.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import psycopg


_ENTETE_PAGE = re.compile(r"^\s*(\d+\s+)?PLF\s+–\s+PAP\b.*$|^\s*\d+\s*$")
_CODE = r"\d{2}(?:\.\d{2})?"
_LIGNE_ACTION = re.compile(rf"^({_CODE}) – (.*)$")
_ENTETE_TABLEAU = re.compile(r"Titre 2|Action / Sous-action|Autorisations d|Crédits de paiement|^Dépenses$|^de personnel$|"
                             r"^Autres titres|SYNTH[ÈE]SE DU PROGRAMME", re.I)


@dataclass
class Action:
    programme: int
    code: str                       # « 03 » ou « 03.31 »
    libelle: str
    ae_t2: int
    ae_autres: int
    ae: int
    cp_t2: int
    cp_autres: int
    cp: int
    doc: int
    page: int
    description: str | None = None
    description_page: int | None = None
    tronque: bool = False

    @property
    def parent(self) -> str | None:
        return self.code.split(".")[0] if "." in self.code else None


def _nombres(jetons: list[str], n: int) -> list[list[int]]:
    """Toutes les façons de lire `jetons` (groupes de 1 à 3 chiffres) comme `n` nombres écrits avec espaces de milliers."""
    if n == 0:
        return [[]] if not jetons else []
    out = []
    for fin in range(1, len(jetons) + 1):
        tete, suite = jetons[0], jetons[1:fin]
        if any(len(g) != 3 for g in suite) or (tete == "0" and suite):
            break
        v = int("".join(jetons[:fin]))
        out += [[v] + r for r in _nombres(jetons[fin:], n - 1)]
    return out


def lire_montants(jetons: list[str]) -> tuple[int, int, int, int, int, int] | None:
    sols = [s for s in _nombres(jetons, 6) if s[0] + s[1] == s[2] and s[3] + s[4] == s[5]]
    return tuple(sols[0]) if len(sols) == 1 else None  # type: ignore[return-value]


def _decouper(texte: str) -> tuple[list[tuple[str, str, list[str]]], list[str] | None]:
    """Lignes du tableau de synthèse : [(code, libellé, jetons numériques)], jetons de la ligne Total."""
    entrees: list[tuple[str, str, list[str]]] = []
    cur: list | None = None
    total = None
    for l in texte.split("\n"):
        l = l.strip()
        if not l or _ENTETE_PAGE.match(l) or _ENTETE_TABLEAU.search(l):
            continue  # en-têtes répétés quand le tableau passe à la page suivante (« … Titre 2 » n'est pas un montant)
        m = _LIGNE_ACTION.match(l)
        mt = re.match(r"^Total ([\d ]+)$", l)
        if m or mt:
            if cur:
                entrees.append(tuple(cur))  # type: ignore[arg-type]
                cur = None
            if mt:
                total = mt.group(1).split()
                break
            cur = [m.group(1), m.group(2), []]
            reste = cur[1]
        elif cur is None:
            continue
        else:
            reste = l
        # les montants sont en fin de ligne ; ce qui précède prolonge le libellé
        mm = re.match(r"^(.*?)((?:\s*\b\d{1,3}\b)+)\s*$", reste)
        lib, num = (mm.group(1), mm.group(2)) if mm else (reste, "")
        if not m:
            cur[1] = (cur[1] + " " + lib).strip() if lib.strip() else cur[1]
        else:
            cur[1] = lib.strip()
        cur[2] += num.split()
    return entrees, total


def _synthese(conn, code: int, doc: int, debut: int, fin: int, cp_programme) -> tuple[list[Action], str | None]:
    for p in range(debut, fin):
        t = _page(conn, doc, p)
        if t is None:
            break
        m = re.search(r"SYNTH[ÈE]SE DU PROGRAMME", t, re.I)
        if not m:
            continue
        # le tableau peut couvrir plusieurs pages (Défense : une ligne par sous-action) ; la lecture s'arrête à « Total »
        texte = t[m.end():] + "".join("\n" + (_page(conn, doc, p + j) or "") for j in range(1, 5))
        entrees, total = _decouper(texte)
        if not entrees or total is None:
            return [], "tableau de synthèse illisible"
        actions = []
        for c, lib, jetons in entrees:
            v = lire_montants(jetons)
            for k in (1, 2):  # libellé terminé par un nombre (« … 2030 » coupé, renvoi de note) : il n'appartient pas aux montants
                if v is None and len(jetons) > k:
                    v = lire_montants(jetons[k:])
                    if v is not None:
                        lib = lib + " " + " ".join(jetons[:k])
            if v is None:
                return [], f"montants de l'action {c} illisibles ({' '.join(jetons)})"
            actions.append(Action(code, c, re.sub(r"\s+", " ", lib).strip(), *v, doc=doc, page=p))
        vt = lire_montants(total)
        if vt is None:
            return [], "ligne Total illisible"
        racines = [a for a in actions if a.parent is None]
        if (sum(a.ae for a in racines), sum(a.cp for a in racines)) != (vt[2], vt[5]):
            return [], "les actions ne somment pas le total"
        if cp_programme is not None and int(cp_programme) != vt[5]:
            return [], f"total {vt[5]} ≠ CP 2026 du programme {int(cp_programme)}"
        for r in racines:
            sous = [a for a in actions if a.parent == r.code]
            if sous and (sum(a.ae for a in sous), sum(a.cp for a in sous)) != (r.ae, r.cp):
                actions = [a for a in actions if a.parent != r.code]
        return actions, None
    return [], "tableau de synthèse introuvable"


def _page(conn, doc: int, p: int) -> str | None:
    r = conn.execute("select text from pages where document_id=%s and page_no=%s", (doc, p)).fetchone()
    return r[0] if r else None


_TITRE_ACTION = re.compile(r"(?m)^\s*ACTION(?:[ \t]+(?:\(\s*[\d,]+\s*%\s*\)|\d+))?[ \t]*\n\s*(\d{2}) – ")
_TITRE_SOUS = re.compile(r"(?m)^\s*SOUS-ACTION\s*\n\s*(\d{2})[.-](\d{2}) – ")
_INTERTITRE = re.compile(r"^[A-ZÀÂÉÈÊÎÔÛÇ0-9 '’,()–-]{8,}$")


def _texte(segment: str) -> tuple[str | None, bool]:
    """Passage de présentation d'un segment d'action ou de sous-action."""
    m = re.search(r"CONTENU DE L[A’' ]+\s*(?:SOUS-)?ACTION\s*\n", segment)
    if m:
        corps = segment[m.end():]
    else:
        mt = list(re.finditer(r"(?m)^\s*Total [\d ]+$", segment))
        if mt:
            corps = segment[mt[0].end():]
        else:  # second titre « ACTION 1 » après le tableau : le texte suit directement le libellé
            m2 = re.search(r"(?m)^\s*\d{2}(?:[.-]\d{2})? – .*$", segment)
            corps = segment[m2.end():] if m2 else ""
    lignes, para = [], []
    for l in corps.split("\n"):
        s = l.strip()
        if _ENTETE_PAGE.match(l) and s:
            continue
        if not s:
            if para:
                lignes.append(para)
                para = []
            continue
        if _INTERTITRE.match(s) or re.match(r"(Titre et catégorie|Niveau (Opérations|Description)|TBF\d|Récapitulation des crédits|"
                                                 r"Synthèse des opérateurs|Opérateurs\s*$|Dépenses pluriannuelles)", s):
            break
        if s.startswith(("•", "- ", "– ")) and para:  # une puce ouvre une nouvelle ligne
            lignes.append(para)
            para = []
        para.append(s)
    if para:
        lignes.append(para)
    paras = []
    for p in lignes:
        t = p[0]
        for s in p[1:]:
            t = t + s if t.endswith("-") and t[-2:-1].isalpha() and s[:1].isalpha() else t + " " + s  # « Île-de-⏎France »
        t = re.sub(r"\s+", " ", t).strip()
        lettres = [ch for ch in t if ch.isalpha()]
        if re.match(r"^\d+(\.\d+)+ – ", t) or (lettres and sum(ch.isupper() for ch in lettres) > 0.5 * len(lettres)):
            continue  # titre de tableau numéroté (« 5.2 – Tableau des AE… ») ou ligne en capitales (« OPÉRATION : … »)
        paras.append(t)
    texte = "\n".join(paras).strip()
    if len(texte) < 40:
        return None, False
    return texte, False


def _descriptions(conn, doc: int, debut: int, fin: int) -> dict[str, tuple[str, int, bool]]:
    pages = [(p, t) for p, t in conn.execute(
        "select page_no, text from pages where document_id=%s and page_no >= %s and page_no < %s order by page_no",
        (doc, debut, fin))]
    i0 = next((i for i, (_, t) in enumerate(pages) if "Justification par action" in t and "Sommaire" not in t), None)
    if i0 is None:
        return {}
    texte, reperes = "", []
    for p, t in pages[i0:]:
        reperes.append((len(texte), p))
        texte += t + "\n"
    titres = sorted([(m.start(), m.group(1)) for m in _TITRE_ACTION.finditer(texte)]
                    + [(m.start(), f"{m.group(1)}.{m.group(2)}") for m in _TITRE_SOUS.finditer(texte)])
    out = {}
    for k, (pos, code) in enumerate(titres):
        fin_seg = titres[k + 1][0] if k + 1 < len(titres) else len(texte)
        desc, tronque = _texte(texte[pos:fin_seg])
        if desc and code not in out:
            page = max(p for off, p in reperes if off <= pos)
            out[code] = (desc, page, tronque)
    return out


def extraire(conn: psycopg.Connection) -> tuple[list[Action], dict[int, str]]:
    cp = {r[0]: r[1] for r in conn.execute("select programme_code, cp_plf_2026 from credits_programmes")}
    progs = conn.execute("select code, document_id, start_page from programmes order by document_id, start_page").fetchall()
    out: list[Action] = []
    refus: dict[int, str] = {}
    for i, (code, doc, start) in enumerate(progs):
        fin = next((s for c, d, s in progs[i + 1:] if d == doc), start + 400)
        actions, why = _synthese(conn, code, doc, start, fin, cp.get(code))
        if why:
            refus[code] = why
            continue
        desc = _descriptions(conn, doc, start, fin)
        for a in actions:
            if a.code in desc:
                a.description, a.description_page, a.tronque = desc[a.code]
        out += actions
    return out, refus


def charger(conn: psycopg.Connection, actions: list[Action]) -> int:
    conn.execute("truncate actions_programmes")
    for a in actions:
        conn.execute(
            "insert into actions_programmes (programme_code, code, libelle, ae_t2, ae_autres, ae, cp_t2, cp_autres, cp, "
            "document_id, page_no, description, description_page, description_tronquee) "
            "values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (a.programme, a.code, a.libelle, a.ae_t2, a.ae_autres, a.ae, a.cp_t2, a.cp_autres, a.cp, a.doc, a.page,
             a.description, a.description_page, a.tronque))
    return len(actions)


def couper(texte: str, longueur: int = 1000) -> tuple[str, bool]:
    """Début du texte, arrêté à une fin de phrase avant `longueur` caractères ; True s'il a été coupé."""
    if len(texte) <= longueur:
        return texte, False
    coupe = max(texte.rfind(". ", 0, longueur), texte.rfind(".\n", 0, longueur))
    return (texte[:coupe + 1] if coupe > 200 else texte[:longueur]).strip(), True
