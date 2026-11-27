"""Totaux de crédits par programme (AE/CP, LFI 2025 et PLF 2026), lus dans le tableau « Récapitulation des crédits
par programme et action » de chaque mission des PAP.

Lecture mécanique, sans modèle de langage, et volontairement stricte : une ligne n'est retenue que si elle est
confirmée par l'arithmétique du tableau lui-même.
  - « variation » : la variation annuelle imprimée (en %) est recalculée à partir des deux montants (AE puis CP) ;
  - « egalite »   : variation vide (montants identiques), ligne réduite à exactement quatre montants a, a, b, b.
Toute autre ligne est laissée de côté et signalée : un montant ambigu n'est jamais deviné.
"""

import re
from dataclasses import dataclass

import psycopg

_HEAD = re.compile(r"R[ÉE]CAPITULATION DES CR[ÉE]DITS PAR PROGRAMME ET ACTION", re.I)
_STOP = re.compile(r"PAR PROGRAMME ET TITRE", re.I)
_PCT = re.compile(r"^([+-]\d+,\d+) ?%$")
_INT = re.compile(r"\d{1,3}(?: \d{3})*")


@dataclass
class Ligne:
    code: int
    ae: tuple[int, int]
    cp: tuple[int, int]
    methode: str
    doc: int
    page: int


def _blocs(text: str, codes: set[int]) -> dict[int, list]:
    out: dict[int, list] = {}
    cur: list | None = None
    for raw in text.split("\n"):
        l = raw.strip()
        m = re.match(r"^(\d{3}) – (.*)$", l)
        if m and int(m.group(1)) in codes:
            cur = out.setdefault(int(m.group(1)), [])
            tail = re.search(r"(?<![\d,])(\d{1,3}(?: \d{3})+)$", m.group(2))  # montant collé au libellé
            if tail:
                cur.append(int(tail.group(1).replace(" ", "")))
            continue
        if re.match(r"^\d{2} – ", l):
            cur = None
            continue
        if cur is None:
            continue
        p = _PCT.match(l)
        if p:
            cur.append(float(p.group(1).replace(",", ".")))
        elif _INT.fullmatch(l):
            cur.append(int(l.replace(" ", "")))
    return out


def decode(t: list) -> tuple[tuple[int, int], tuple[int, int], str] | None:
    pcts = [i for i, x in enumerate(t) if isinstance(x, float)]
    if len(pcts) == 2 and pcts[0] == 2:
        a, b = pcts
        ae, cp = (t[0], t[1]), tuple(t[a + 1:b][-2:])
        if len(cp) == 2 and all(
                x > 0 and abs(round(100 * (y / x - 1), 2) - pc) <= 0.011 for (x, y), pc in ((ae, t[a]), (cp, t[b]))):
            return ae, cp, "variation"
        return None
    if not pcts and len(t) == 4 and t[0] == t[1] and t[2] == t[3]:
        return (t[0], t[1]), (t[2], t[3]), "egalite"
    return None


def extraire(conn: psycopg.Connection) -> tuple[list[Ligne], dict[int, list]]:
    codes = {r[0] for r in conn.execute("select code from programmes")}
    lignes: dict[int, Ligne] = {}
    refus: dict[int, list] = {}
    pages = conn.execute("select document_id, page_no, text from pages order by document_id, page_no").fetchall()
    par_doc: dict[int, dict[int, str]] = {}
    for d, p, t in pages:
        par_doc.setdefault(d, {})[p] = t
    for d, pgs in par_doc.items():
        for p, t in pgs.items():
            m = _HEAD.search(t)
            if not m:
                continue
            for q in (p, p + 1, p + 2):
                tx = t[m.end():] if q == p else pgs.get(q, "")
                stop = _STOP.search(tx)
                if stop:
                    tx = tx[:stop.start()]
                for code, toks in _blocs(tx, codes).items():
                    dec = decode(toks)
                    if dec:
                        lignes.setdefault(code, Ligne(code, dec[0], dec[1], dec[2], d, q))
                    else:
                        refus.setdefault(code, [d, q, toks])
                if stop:
                    break
    for c in list(refus):
        if c in lignes:
            del refus[c]
    return sorted(lignes.values(), key=lambda x: x.code), refus


def charger(conn: psycopg.Connection, lignes: list[Ligne]) -> int:
    conn.execute("truncate credits_programmes")
    for l in lignes:
        conn.execute(
            """insert into credits_programmes(programme_code, ae_lfi_2025, ae_plf_2026, cp_lfi_2025, cp_plf_2026,
                                              methode, document_id, page_no) values (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (l.code, l.ae[0], l.ae[1], l.cp[0], l.cp[1], l.methode, l.doc, l.page))
    return len(lignes)
