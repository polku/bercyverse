"""Ventilation des crédits de paiement d'un programme par titre (personnel, fonctionnement, investissement, intervention…).

Source : tableau « Présentation des crédits par titre » de chaque programme (PAP), ligne « Totaux » : pour chaque titre,
les crédits de paiement LFI 2025 puis PLF 2026, puis le total et les fonds de concours.
Lecture stricte : une ventilation n'est retenue que si
  - le nombre de montants est exactement celui attendu d'après les colonnes de l'en-tête ;
  - les titres sommant exactement le total, pour 2025 comme pour 2026 ;
  - ce total 2026 est celui déjà lu dans le tableau par action (`credits_programmes`).
Sinon le programme est laissé de côté et signalé. Pour un programme dont le total n'avait pas pu être lu dans le
tableau par action, la somme des titres (qui doit retomber sur la colonne « Total ») fournit son total (méthode « titres »).
"""

import re
from dataclasses import dataclass

import psycopg

TITRES = {1: "Dotations des pouvoirs publics", 2: "Dépenses de personnel", 3: "Dépenses de fonctionnement",
          4: "Charge de la dette de l'État", 5: "Dépenses d'investissement", 6: "Dépenses d'intervention",
          7: "Dépenses d'opérations financières"}
_INT = re.compile(r"\d{1,3}(?: \d{3})*")


@dataclass
class Titre:
    code: int
    titre: int
    cp25: int
    cp26: int
    doc: int
    page: int


def _tableau(texte: str) -> tuple[list[int], list[int]] | None:
    """(numéros de titre de l'en-tête, montants après « Totaux ») pour le tableau des crédits de paiement."""
    m = re.search(r"CR[ÉE]DITS DE PAIEMENTS?", texte)
    if not m:
        return None
    t = texte[m.end():]
    tot = re.search(r"^Totaux?\b(.*)$", t, re.M)
    if not tot:
        return None
    entete = t[:re.search(r"^\d{2} – ", t, re.M).start()] if re.search(r"^\d{2} – ", t, re.M) else t[:tot.start()]
    titres = [int(x) for x in re.findall(r"Titre (\d)", entete)]
    if not titres:
        return None
    vals: list[int] = []
    tail = re.search(r"(\d{1,3}(?: \d{3})*)$", tot.group(1).strip())
    if tail:
        vals.append(int(tail.group(1).replace(" ", "")))
    for l in t[tot.end():].split("\n"):
        l = l.strip()
        if _INT.fullmatch(l):
            vals.append(int(l.replace(" ", "")))
        elif l:
            break
    return titres, vals


def extraire(conn: psycopg.Connection) -> tuple[list[Titre], dict[int, str], dict[int, tuple]]:
    totaux = {r[0]: (int(r[1]), int(r[2])) for r in conn.execute(
        "select programme_code, cp_lfi_2025, cp_plf_2026 from credits_programmes")}
    progs = conn.execute("select code, document_id, start_page from programmes order by document_id, start_page").fetchall()
    pages = {}
    for d, p, t in conn.execute("select document_id, page_no, text from pages order by 1, 2"):
        pages[(d, p)] = t
    out: list[Titre] = []
    refus: dict[int, str] = {}
    nouveaux: dict[int, tuple] = {}
    for i, (code, doc, start) in enumerate(progs):
        fin = next((s for c, d, s in progs[i + 1:] if d == doc), 10**6)
        trouve = False
        for pg in range(start, min(fin, start + 40)):
            t = pages.get((doc, pg))
            if t is None or not re.search(r"CR[ÉE]DITS DE PAIEMENTS?\s*\n", t) or "Titre" not in t:
                continue
            m0 = re.search(r"CR[ÉE]DITS DE PAIEMENTS?\s*\n", t)
            texte = t[m0.start():] + "".join("\n" + pages.get((doc, pg + j), "") for j in range(1, 6))  # tableau sur plusieurs pages
            tb = _tableau(texte)
            if not tb:
                continue
            titres, vals = tb
            trouve = True
            k = len(titres)
            pairs = [(vals[2 * j], vals[2 * j + 1]) for j in range(min(k, len(vals) // 2))]
            ok = None
            if len(vals) in (2 * k + 2, 2 * k + 4) and len(pairs) == k:
                t25, t26 = vals[2 * k], vals[2 * k + 1]
                if sum(a for a, _ in pairs) == t25 and sum(b for _, b in pairs) == t26:
                    ok = (t25, t26)
            if ok is None and k == 1 and len(vals) == 4 and code in totaux and totaux[code] == (vals[0], vals[1]):
                ok = (vals[0], vals[1])  # un seul titre : la colonne « Total » est omise, confirmée par le tableau par action
            if ok is None:
                refus[code] = "les titres ne somment pas le total (ou colonnes non reconnues)"
                break
            t25, t26 = ok
            if code in totaux and totaux[code] != (t25, t26):
                refus[code] = "total différent du tableau par action"
                break
            if code not in totaux:
                nouveaux[code] = (t25, t26, doc, pg)
            out += [Titre(code, tt, a, b, doc, pg) for tt, (a, b) in zip(titres, pairs)]
            refus.pop(code, None)
            break
        if not trouve and code not in refus:
            refus[code] = "tableau par titre introuvable"
    return out, refus, nouveaux


def charger(conn: psycopg.Connection, titres: list[Titre], nouveaux: dict[int, tuple] | None = None) -> int:
    conn.execute("truncate credits_programmes_titres")
    for code, (a, b, doc, pg) in (nouveaux or {}).items():
        conn.execute("""insert into credits_programmes (programme_code, cp_lfi_2025, cp_plf_2026, methode, document_id, page_no)
                        values (%s,%s,%s,'titres',%s,%s) on conflict (programme_code) do nothing""", (code, a, b, doc, pg))
    for x in titres:
        conn.execute("insert into credits_programmes_titres (programme_code, titre, libelle, cp_lfi_2025, cp_plf_2026, "
                     "document_id, page_no) values (%s,%s,%s,%s,%s,%s,%s)",
                     (x.code, x.titre, TITRES.get(x.titre, f"Titre {x.titre}"), x.cp25, x.cp26, x.doc, x.page))
    return len(titres)
