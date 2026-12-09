"""Impositions affectées à la Sécurité sociale : tableau 31 de l'annexe 3 du PLFSS 2026 (p. 44 à 49 du PDF).

Pour chaque imposition : libellé, organisme chargé du recouvrement, montants prévus 2026 et 2025 (M€), page. La répartition
entre affectataires (colonnes par année, en pourcentages rédigés) n'est pas lue.

Méthode (comme `instances.py`) : les bordures du tableau sont lues dans le PDF (`pdftocairo -svg`), chaque mot
(`pdftotext -bbox`) est placé dans sa cellule. Les colonnes sont identifiées par l'en-tête de chaque page (« NATURE
IMPOSITION », « … recouvrement », puis les montants 2026 et 2025). Les lignes sont découpées par les traits qui traversent
la colonne du libellé ; une cellule de montant que ne coupe aucun trait couvre plusieurs impositions (cellule fusionnée) :
elles forment alors un groupe, avec un seul montant. Un montant 2026 non numérique lève une erreur ; une cellule vide est
gardée comme imposition non chiffrée. Le tableau n'imprime aucun total : pas de contrôle d'ensemble possible.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

from .instances import NOMBRE, Mot, bordures, mots

PAGES = range(44, 50)


def _texte(ms: list[Mot]) -> str:
    """Mots d'une cellule dans l'ordre de lecture. Fin de ligne en « - » : césure recollée sans tiret, sauf devant un
    chiffre (références d'articles : « L 138-⏎9 » reste « L 138-9 »)."""
    lignes: list[list[Mot]] = []
    for m in sorted(ms, key=lambda m: (m.y0, m.x0)):
        if lignes and abs(lignes[-1][0].y0 - m.y0) < 2:
            lignes[-1].append(m)
        else:
            lignes.append([m])
    s = ""
    for l in lignes:
        t = " ".join(m.texte for m in sorted(l, key=lambda m: m.x0))
        if s.endswith("-") and t[:1].isdigit():
            s += t
        elif re.search(r"[a-zé]-$", s) and re.match(r"[a-zé]", t):
            s = s[:-1] + t
        else:
            s = f"{s} {t}" if s else t
    return s


@dataclass
class Imposition:
    libelles: list[str]  # plusieurs : cellule de montant fusionnée
    categorie: str
    recouvrement: str
    m2026: float | None  # None : cellule vide dans le document (imposition non chiffrée)
    m2025: float | None
    page: int
    extrait: str


def _montant(s: str) -> float | None:
    s = s.strip()
    return float(s.replace(" ", "").replace(",", ".")) if NOMBRE.match(s) else None


def _colonne(ms: list[Mot], vs: list[float], motif: str) -> int:
    m = next((m for m in ms if re.fullmatch(motif, m.texte)), None)
    if m is None:
        raise ValueError(f"tableau 31 : en-tête « {motif} » introuvable")
    return bisect_right(vs, (m.x0 + m.x1) / 2) - 1


def lire(pdf: Path, pages: range = PAGES) -> list[Imposition]:
    toutes = mots(pdf)
    out: list[Imposition] = []
    categorie = ""
    for no in pages:
        # texte écrit à la verticale (sous-catégories en marge : « JEUX », « AUTRE »…) : hors des cellules lues
        # (un mot vertical est plus haut que large ; un mot court de la même pile, presque carré, en partage les abscisses)
        vert = [m for m in toutes[no - 1] if len(m.texte) >= 2 and m.y1 - m.y0 > 2 * (m.x1 - m.x0)]
        ms = [m for m in toutes[no - 1]
              if not any(abs(m.x0 - v.x0) < 0.2 and abs(m.x1 - v.x1) < 0.2 for v in vert)]
        _, vs = bordures(pdf, no, ms, nb_colonnes=40)
        c_nat = _colonne(ms, vs, "NATURE")
        c_rec = _colonne(ms, vs, r"recouvremen?t?")
        c26, c25 = c_rec + 1, c_rec + 2
        hs, _ = bordures(pdf, no, ms, nb_colonnes=40, col_nom=c_nat)
        hm, _ = bordures(pdf, no, ms, nb_colonnes=40, col_nom=c26)
        hr, _ = bordures(pdf, no, ms, nb_colonnes=40, col_nom=c_rec)
        y_entete = max(m.y1 for m in ms if m.texte in ("NATURE", "IMPOSITION") or re.fullmatch(r"recouvremen?t?|prévisions", m.texte))
        cell: dict[tuple[int, int], list[Mot]] = {}
        for m in ms:
            xc, yc = (m.x0 + m.x1) / 2, (m.y0 + m.y1) / 2
            if yc <= y_entete:
                continue
            r, c = bisect_right(hs, yc) - 1, bisect_right(vs, xc) - 1
            if 0 <= r < len(hs) - 1:
                cell.setdefault((r, c), []).append(m)
        groupes: dict[int, dict] = {}
        for r in range(len(hs) - 1):
            lib = _texte(cell.get((r, c_nat), []))
            if not lib:
                continue
            if not re.search(r"[a-zé]", lib):  # titre de catégorie, en capitales, sur toute la largeur de la ligne
                categorie = _texte([m for (rr, _), l in cell.items() if rr == r for m in l])
                continue
            g = bisect_right(hm, (hs[r] + hs[r + 1]) / 2) - 1  # cellule de montant qui contient cette ligne
            e = groupes.setdefault(g, dict(libelles=[], rec=[], categorie=categorie, r=[]))
            e["libelles"].append(lib)
            e["r"].append(r)
            k = bisect_right(hr, (hs[r] + hs[r + 1]) / 2) - 1  # cellule du recouvreur (peut couvrir plusieurs lignes)
            if 0 <= k < len(hr) - 1 and (t := _texte([m for m in ms if bisect_right(vs, (m.x0 + m.x1) / 2) - 1 == c_rec
                                                       and hr[k] < (m.y0 + m.y1) / 2 < hr[k + 1]])):
                e["rec"].append(t)
        for g, e in groupes.items():
            y0, y1 = (hm[g], hm[g + 1]) if 0 <= g < len(hm) - 1 else (hs[min(e["r"])], hs[max(e["r"]) + 1])
            dans = lambda c: _texte([m for m in ms if bisect_right(vs, (m.x0 + m.x1) / 2) - 1 == c and y0 < (m.y0 + m.y1) / 2 < y1])  # noqa: E731
            t26, t25 = dans(c26), dans(c25)
            m26 = _montant(t26)
            if m26 is None and t26:
                raise ValueError(f"tableau 31 p. {no} : {e['libelles']} : montant 2026 illisible ({t26!r})")
            rec = " / ".join(dict.fromkeys(e["rec"]))
            out.append(Imposition(e["libelles"], e["categorie"], rec, m26, _montant(t25), no,
                                  f"{' ; '.join(e['libelles'])} {rec} {t26} {t25}"))
    return out
