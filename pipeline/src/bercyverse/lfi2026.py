"""Loi de finances pour 2026, texte définitif (Assemblée nationale, texte adopté n° 227 ; loi n° 2026-103 du
19 février 2026) : crédits votés par mission et programme — budget général (état B, p. 383 à 388), budgets annexes
(état C, p. 391-392), comptes d'affectation spéciale et comptes de concours financiers (état D, p. 393 à 396).

La carte de l'État repose sur le projet de loi (PAP) ; ces montants votés s'affichent à côté.

Lecture mécanique de la page mise en colonnes (`pdftotext -layout`) : une ligne se termine par deux montants (AE puis
CP) séparés par au moins deux espaces ; un intitulé trop long continue sur les lignes précédentes, sans montant. Le
titre d'une mission est centré (indenté), celui d'un programme commence en marge ; les lignes « Dont titre 2 » et
« (ligne supprimée) » sont ignorées.

Validé : pour chaque mission, somme des programmes = total imprimé de la mission (AE et CP) ; somme des missions =
« Total » de chacun des quatre tableaux. Chaque programme est rapproché par son intitulé d'un programme connu de la même mission ; un
intitulé qui ne correspond à rien lève une erreur.
"""

from __future__ import annotations

import re
import subprocess
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

URL = "https://www.assemblee-nationale.fr/dyn/17/textes/l17t0227_texte-adopte-provisoire.pdf"
PAGES = [*range(383, 389), 391, 392, *range(393, 397)]
# tableaux qui se terminent chacun par une ligne « Total » : état B (budget général), état C (budgets annexes), état D
# (I. comptes d'affectation spéciale, II. comptes de concours financiers)
TABLEAUX = ["budget général", "budgets annexes", "comptes d'affectation spéciale", "comptes de concours financiers"]

_MONTANTS = re.compile(r"^(?P<lib>.*?)\s{2,}(?P<ae>\d{1,3}(?: \d{3})*)\s{2,}(?P<cp>\d{1,3}(?: \d{3})*)\s*$")


@dataclass
class Credit:
    mission: str
    libelle: str          # intitulé imprimé (programme), ou celui de la mission pour son total
    programme: bool       # False : ligne de total de la mission
    ae: int
    cp: int
    page: int


def _euros(s: str) -> int:
    return int(s.replace(" ", ""))


def lignes(pages: dict[int, str]) -> tuple[list[Credit], list[tuple[int, int]]]:
    """Lignes des états B, C et D, et le « Total » de chacun de leurs tableaux (AE, CP). Lève ValueError à la moindre
    incohérence."""
    out: list[Credit] = []
    totaux: list[tuple[int, int]] = []
    debut = 0             # première ligne du tableau en cours
    mission = None
    for no, texte in sorted(pages.items()):
        attente: list[str] = []
        for brut in texte.splitlines():
            ligne = brut.replace(" ", " ").rstrip()
            s = ligne.strip()
            if not s or s.startswith("–") or s in ("(En euros)", "Mission / Programme", "Autorisations    Crédits de") \
                    or s.startswith(("Autorisations", "d’engagement", "(AN NL)", "(Article", "RÉPARTITION", "DES CRÉDITS")):
                attente = []
                continue
            m = _MONTANTS.match(ligne)
            if not m:
                attente.append(s)
                if "(ligne supprimée)" in " ".join(attente):  # intitulé parfois coupé sur plusieurs lignes
                    attente = []
                continue
            lib = re.sub(r"\s*\.{3,}\s*$", "", " ".join(attente + [m["lib"].strip()])).strip()
            attente = []
            ae, cp = _euros(m["ae"]), _euros(m["cp"])
            if lib.startswith("Dont titre 2"):
                continue
            if lib.startswith("Total"):
                _verifier(out[debut:], (ae, cp))
                totaux.append((ae, cp))
                debut, mission = len(out), None
                continue
            # mission : intitulé centré (donc décalé de la marge), sans points de conduite
            centre = ligne[:1] == " " and not re.search(r"\.{3,}", m["lib"])
            if centre:
                mission = lib
                out.append(Credit(mission, lib, False, ae, cp, no))
            else:
                if mission is None:
                    raise ValueError(f"loi de finances p. {no} : programme avant toute mission : {lib!r}")
                out.append(Credit(mission, lib, True, ae, cp, no))
    if debut != len(out) or len(totaux) != len(TABLEAUX):
        raise ValueError(f"loi de finances : {len(totaux)} lignes « Total » lues, {len(TABLEAUX)} attendues")
    return out, totaux


def _verifier(out: list[Credit], total: tuple[int, int]) -> None:
    missions = [c for c in out if not c.programme]
    for m in missions:
        progs = [c for c in out if c.programme and c.mission == m.mission]
        if not progs:
            raise ValueError(f"état B : mission sans programme : {m.mission}")
        s = (sum(c.ae for c in progs), sum(c.cp for c in progs))
        if s != (m.ae, m.cp):
            raise ValueError(f"état B : {m.mission} : programmes {s} ≠ mission {(m.ae, m.cp)}")
    s = (sum(m.ae for m in missions), sum(m.cp for m in missions))
    if s != total:
        raise ValueError(f"état B : somme des missions {s} ≠ total {total}")


def lire_pdf(chemin: Path) -> dict[int, str]:
    return {n: subprocess.run(["pdftotext", "-layout", "-f", str(n), "-l", str(n), str(chemin), "-"],
                              capture_output=True, text=True, check=True).stdout for n in PAGES}


def cle(s: str) -> str:
    """Clé de rapprochement d'un intitulé : sans accents, casse, ponctuation ni mention « (crédits évaluatifs) »."""
    s = re.sub(r"\((?:crédits évaluatifs|ligne nouvelle)\)", "", s, flags=re.I)
    s = re.sub(r"\s+MINISTRE CONCERN.*$", "", s)  # en-tête de page du PAP resté collé à certains intitulés
    s = unicodedata.normalize("NFKD", s.replace("’", "'")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def rapprocher(credits: list[Credit], programmes: list[tuple[int, str, str | None]]) -> dict[int, Credit]:
    """{code programme : crédit voté}. `programmes` : (code, intitulé, mission) connus. Lève ValueError si un programme
    voté ne correspond à aucun programme connu, ou à plusieurs. Une mission dont aucun programme n'est connu (dotations
    des pouvoirs publics, sans projet annuel de performances) est laissée de côté."""
    par_cle: dict[str, list[int]] = {}
    mission_de = {code: cle(m or "") for code, _, m in programmes}
    for code, titre, _ in programmes:
        par_cle.setdefault(cle(titre), []).append(code)
    connues = {cle(m) for _, _, m in programmes if m}
    out: dict[int, Credit] = {}
    inconnus = []
    for c in credits:
        # la loi écrit parfois l'intitulé complet d'une mission que les PAP abrègent (« … et aux collectivités régies
        # par les articles 73, 74 et 76 de la Constitution ») : préfixe accepté
        if not c.programme or not any(cle(c.mission).startswith(k) for k in connues):
            continue
        codes = par_cle.get(cle(c.libelle), [])
        if not codes:
            # écart de rédaction minime entre la loi et le PAP (« affectés » / « affectées ») : intitulé quasi
            # identique d'un programme de la même mission, seul candidat
            proches = [code for code, titre, _ in programmes
                       if cle(c.mission).startswith(mission_de[code]) and mission_de[code]
                       and SequenceMatcher(None, cle(titre), cle(c.libelle)).ratio() >= 0.97]
            codes = proches if len(proches) == 1 else []
        if len(codes) != 1:
            inconnus.append(f"{c.mission} / {c.libelle} ({len(codes)} correspondance(s))")
            continue
        if not (cle(c.mission).startswith(mission_de[codes[0]]) and mission_de[codes[0]]):
            raise ValueError(f"état B : {c.libelle} : mission {c.mission!r} ≠ mission du programme {codes[0]}")
        if codes[0] in out:
            raise ValueError(f"état B : programme {codes[0]} rapproché deux fois")
        out[codes[0]] = c
    if inconnus:
        raise ValueError("état B : programmes non rapprochés :\n  " + "\n  ".join(inconnus))
    return out


def charger(conn, data_dir: Path) -> tuple[int, int]:
    """Lit l'état B du document déjà indexé (`add-pdf` de URL) et remplace la table credits_lfi_2026."""
    row = conn.execute("select id, local_path from documents where url = %s", (URL,)).fetchone()
    if row is None:
        raise ValueError(f"document absent de la base : lancer d'abord « add-pdf {URL} »")
    doc, chemin = row
    credits, _ = lignes(lire_pdf(data_dir / chemin))
    programmes = conn.execute("select code, title, mission from programmes").fetchall()
    codes = {id(c): k for k, c in rapprocher(credits, programmes).items()}
    mission_de = {code: m for code, _, m in programmes}
    # mission de la carte : celle des programmes rapprochés (toujours une seule)
    carte: dict[str, str | None] = {}
    for c in credits:
        if id(c) in codes:
            m = mission_de[codes[id(c)]]
            if carte.setdefault(c.mission, m) != m:
                raise ValueError(f"loi de finances : {c.mission} répartie sur deux missions de la carte")
    conn.execute("delete from credits_lfi_2026")
    for c in credits:
        conn.execute("""insert into credits_lfi_2026 (mission, mission_carte, libelle, programme_code, est_programme,
                        ae, cp, document_id, page_no) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                     (c.mission, carte.get(c.mission), c.libelle, codes.get(id(c)), c.programme, c.ae, c.cp, doc,
                      c.page))
    conn.commit()
    return len(credits), len(codes)
