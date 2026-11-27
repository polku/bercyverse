"""Destination des dépenses d'intervention (titre 6) d'un programme, par catégorie de bénéficiaires.

Source : tableau « Présentation des crédits par titre et catégorie » de chaque programme (PAP). Sous « 6 – Dépenses
d'intervention », les lignes 61 à 66 donnent : transferts aux ménages, aux entreprises, aux collectivités territoriales,
aux autres collectivités, appels en garantie, transferts aux autres collectivités…
Lecture stricte : chaque ligne doit avoir exactement 8 montants (AE 2025, AE 2026, FdC/AdP, FdC/AdP, CP 2025, CP 2026,
FdC/AdP, FdC/AdP) ; les catégories doivent sommer la ligne « 6 – Dépenses d'intervention » du même tableau, pour 2025 comme
pour 2026, et cette ligne doit égaler le titre 6 déjà chargé (`credits_programmes_titres`). Sinon le programme est écarté.
"""

import re
from dataclasses import dataclass

import psycopg

_LIGNE = re.compile(r"^(\d{1,2}) – (\D+?)\s+(\d{1,3}(?: \d{3})*)$")
_LIGNE_SEULE = re.compile(r"^(\d{1,2}) – (\D+?)\s*$")
_INT = re.compile(r"\d{1,3}(?: \d{3})*")


@dataclass
class Categorie:
    code: int
    categorie: int
    libelle: str
    cp25: int
    cp26: int
    doc: int
    page: int


def _lignes(texte: str) -> dict[int, tuple[str, list[int]]] | None:
    """{code de ligne: (libellé, montants)} du tableau, ou None si une ligne n'a pas 8 montants."""
    out: dict[int, tuple[str, list[int]]] = {}
    cur: tuple[int, str, list[int]] | None = None
    for l in texte.split("\n"):
        l = l.strip()
        m = _LIGNE.match(l)
        m0 = None if m else _LIGNE_SEULE.match(l)
        if m or m0 or l.startswith("Totaux"):
            if cur:
                out[cur[0]] = (cur[1], cur[2])
            if l.startswith("Totaux"):
                return out if all(len(v) == 8 for _, v in out.values()) else None
            code = int((m or m0).group(1))
            cur = (code, (m or m0).group(2).strip(), [int(m.group(3).replace(" ", ""))] if m else [])
        elif cur and _INT.fullmatch(l):
            cur[2].append(int(l.replace(" ", "")))
        elif l and re.fullmatch(r"[a-zàâéèêîôû' ,’-]+", l):
            continue  # suite d'un libellé coupé sur deux lignes
        elif l and cur and not re.match(r"^(\d+\s+)?(PLF – PAP|LFI|PLF|Ouvertures|attendus|Titre|Autorisations|PRESENTATION|POUR 20|Crédits|CREDITS)", l):
            return None  # texte inattendu au milieu du tableau
    return None


def extraire(conn: psycopg.Connection) -> tuple[list[Categorie], dict[int, str]]:
    t6 = {r[0]: (int(r[1]), int(r[2])) for r in conn.execute(
        "select programme_code, cp_lfi_2025, cp_plf_2026 from credits_programmes_titres where titre = 6")}
    progs = conn.execute("select code, document_id, start_page from programmes order by document_id, start_page").fetchall()
    pages = {(d, p): t for d, p, t in conn.execute("select document_id, page_no, text from pages")}
    out: list[Categorie] = []
    refus: dict[int, str] = {}
    for i, (code, doc, start) in enumerate(progs):
        if code not in t6:
            continue
        fin = next((s for c, d, s in progs[i + 1:] if d == doc), 10**6)
        for pg in range(start, min(fin, start + 40)):
            t = pages.get((doc, pg))
            if t is None or not re.search(r"TITRE ET CAT[ÉE]GORIE", t):
                continue
            texte = t + "".join("\n" + pages.get((doc, pg + j), "") for j in range(1, 3))
            texte = texte[re.search(r"TITRE ET CAT[ÉE]GORIE", texte).end():]
            lg = _lignes(texte)
            if lg is None:
                refus[code] = "tableau par titre et catégorie illisible (lignes sans 8 montants)"
                break
            if 6 not in lg:
                refus[code] = "ligne du titre 6 absente"
                break
            _, v6 = lg[6]
            if (v6[4], v6[5]) != t6[code]:
                refus[code] = "titre 6 différent de la ventilation par titre"
                break
            cats = {c: x for c, x in lg.items() if 60 < c < 70}
            if sum(v[4] for _, v in cats.values()) != v6[4] or sum(v[5] for _, v in cats.values()) != v6[5]:
                refus[code] = "les catégories ne somment pas le titre 6"
                break
            out += [Categorie(code, c, lib, v[4], v[5], doc, pg) for c, (lib, v) in sorted(cats.items())]
            refus.pop(code, None)
            break
        else:
            refus.setdefault(code, "tableau par titre et catégorie introuvable")
    return out, refus


def charger(conn: psycopg.Connection, cats: list[Categorie]) -> int:
    conn.execute("truncate credits_interventions")
    for x in cats:
        conn.execute("insert into credits_interventions (programme_code, categorie, libelle, cp_lfi_2025, cp_plf_2026, "
                     "document_id, page_no) values (%s,%s,%s,%s,%s,%s,%s)",
                     (x.code, x.categorie, x.libelle, x.cp25, x.cp26, x.doc, x.page))
    return len(cats)
