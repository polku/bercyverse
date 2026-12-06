"""Indicateurs de performance des programmes, d'après le jeu de données « Performance de la dépense (RAP) » publié par
le ministère (data.gouv.fr), tiré des rapports annuels de performances.

On reprend tel quel ce que publie le ministère, y compris son appréciation de chaque résultat (« cible atteinte »,
« amélioration », « absence amélioration », …) : aucun jugement n'est recalculé ici. Chaque indicateur est rattaché à
la page du RAP où figure son tableau, pour que la fiche cite le document officiel ; à défaut (RAP absent du corpus,
tableau introuvable), la source citée est le jeu de données.

Seules les lignes « Programme » sont chargées : les lignes « Mission » reprennent des indicateurs de programme sous un
autre code (« Indicateur du P206 ») et les compter fausserait les totaux.
"""

import csv
import hashlib
import re
import unicodedata
from collections import Counter
from pathlib import Path

import psycopg

from . import ingest

DATASETS = {2024: "https://www.data.gouv.fr/datasets/performance-de-la-depense-rap-2024",
            2025: "https://www.data.gouv.fr/datasets/performance-de-la-depense-rap-2025"}

# Colonnes de chaque millésime (le format du jeu a changé entre 2024 et 2025). Une valeur absente peut être portée par
# une colonne « abs… » (« Sans objet », « Non déterminé »…), qui n'existe qu'à partir de 2025.
COLONNES = {
    2024: dict(code_obj="Code Objectif", code_ind="Code Indicateur", sens=None,
               n2=("Exec 2022", ""), n1=("Exec 2023", ""), cible=("2024 Cible", ""), realise=("Exec 2024", ""),
               atteinte="Atteinte de la cible 2024", cible_s=("2025 Cible", "")),
    2025: dict(code_obj="Code Externe Objectif", code_ind="Code Externe Indicateur", sens="Évolution ?",
               n2=("Exec 2023", "absExec 2023"), n1=("Exec 2024", "absExec 2024"),
               cible=("2025 Cible", "abs 2025 Cible"), realise=("Exec 2025", "abs Exec 2025"),
               atteinte="Atteinte de la cible 2025", cible_s=("2026 Cible", "abs 2026 Cible")),
}


def manquee(atteinte: str | None) -> bool:
    """Cible non atteinte selon l'appréciation publiée par le ministère (avec ou sans amélioration)."""
    return atteinte in ("amélioration", "absence amélioration")


def cle_indicateur(programme: int, indicateur: str, sous_indicateur: str | None) -> tuple[int, str, str]:
    """Identité d'un indicateur d'une année sur l'autre : les codes sont parfois renumérotés, pas les libellés."""
    return programme, norm(indicateur), norm(sous_indicateur)


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def lire(path: Path) -> list[dict[str, str]]:
    """Lignes du CSV (séparateur « ; », en-tête parfois précédé de deux marques d'ordre d'octets)."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    return [{k.lstrip("﻿"): (v or "").strip() for k, v in r.items()} for r in rows]


def trouver_page(pages: list[tuple[int, str]], indicateur: str, sous_indicateur: str, realise: str | None = None) -> int | None:
    """Page du tableau de l'indicateur dans le RAP de sa mission. `pages` = [(n°, texte normalisé)].

    Un tableau s'ouvre par « INDICATEUR 1.2 : <libellé> » (ou « INDICATEUR mission 2.1 »), suivi de « du point de vue
    du citoyen / de l'usager / du contribuable ». Le récapitulatif en tête de programme est écarté. Un tableau peut
    déborder sur la page suivante. Parmi les pages possibles, on préfère celle qui porte le sous-indicateur et sa
    réalisation, puis le sous-indicateur seul, puis la première."""
    lib, ss, val = norm(indicateur)[:30], norm(sous_indicateur)[:40], norm(realise)
    if not lib:
        return None
    texte = dict(pages)
    rx = re.compile(r"indicateur (?:mission )?\d+ \d+ " + re.escape(lib))
    cands = [(no, t, m) for no, t in pages if "recapitulation des objectifs" not in t and (m := rx.search(t))]
    tableaux = [no for no, t, m in cands if "du point de vue" in t[m.start():m.start() + 400]]
    autres = [no for no, _, _ in cands]

    def porte(no: int, avec_valeur: bool) -> bool:
        t = texte.get(no, "")
        return (not ss or ss in t) and (not avec_valeur or not val or f" {val} " in f" {t} ")

    for groupe in (tableaux, autres):
        if not groupe:
            continue
        for avec_valeur in (True, False):
            for no in groupe:
                for p in (no, no + 1):  # tableau qui déborde sur la page suivante
                    if porte(p, avec_valeur) and (p == no or not rx.search(texte.get(p, ""))):
                        return p
        return groupe[0]
    return None


def _valeur(r: dict[str, str], cols: tuple[str, str]) -> str | None:
    col, col_abs = cols
    return r.get(col) or (r.get(col_abs) if col_abs else None) or None


def charger(conn: psycopg.Connection, path: Path, annee: int) -> Counter:
    if annee not in DATASETS:
        raise ValueError(f"jeu de données RAP {annee} inconnu")
    c = COLONNES[annee]
    data = path.read_bytes()
    with conn.transaction():
        csv_doc = conn.execute(
            """insert into documents (url, title, publisher, doc_type, sha256, local_path)
               values (%s, %s, 'Ministères économiques et financiers', 'jeu_de_donnees', %s, %s)
               on conflict (url) do update set sha256 = excluded.sha256 returning id""",
            (DATASETS[annee], f"Performance de la dépense (RAP) {annee} - jeu de données",
             hashlib.sha256(data).hexdigest(), str(path.resolve().relative_to(ingest.DATA_DIR))),
        ).fetchone()[0]

    # RAP du corpus, par code de mission (fin du nom de fichier : « …_TB.pdf ») ou, à défaut, par titre
    raps: dict[str, int] = {}
    titres: dict[str, int] = {}
    for doc_id, url, titre in conn.execute(
            "select id, url, title from documents where doc_type = 'RAP' and title like %s", (f"RAP {annee} %",)):
        m = re.search(r"_([A-Z]{2})\.pdf$", url)
        if m:
            raps[m.group(1)] = doc_id
        titres[norm(titre.removeprefix(f"RAP {annee} - "))] = doc_id
    cache: dict[int, list[tuple[int, str]]] = {}

    def pages_de(doc_id: int) -> list[tuple[int, str]]:
        if doc_id not in cache:
            cache[doc_id] = [(no, norm(t)) for no, t in conn.execute(
                "select page_no, text from pages where document_id = %s order by page_no", (doc_id,))]
        return cache[doc_id]

    stats: Counter = Counter()
    rows = [r for r in lire(path) if r.get("Type de secteur") == "Programme"]
    # Un même indicateur ne doit porter qu'une fois un libellé de sous-indicateur. Le jeu 2024 en contient quelques-uns
    # en double, distingués par un seul code interne : indiscernables pour le lecteur, ils sont écartés.
    occurrences = Counter((r[c["code_ind"]], r["Libellé Sous Indicateur"]) for r in rows)
    lignes = []
    for r in rows:
        m = re.match(r"P(\d+)-\d+-\d+$", r[c["code_ind"]])
        if not m:
            stats["code d'indicateur illisible"] += 1
            continue
        if occurrences[(r[c["code_ind"]], r["Libellé Sous Indicateur"])] > 1:
            stats["libellé de sous-indicateur en double, écarté"] += 1
            continue
        rap = raps.get(r["Code Mission"]) or titres.get(norm(r["Mission"]))
        page = trouver_page(pages_de(rap), r["Libellé Indicateur"], r["Libellé Sous Indicateur"],
                            r.get(c["realise"][0])) if rap else None
        stats["page du RAP" if page else ("RAP absent du corpus" if not rap else "tableau introuvable")] += 1
        lignes.append((
            annee, int(m.group(1)), r[c["code_obj"]], r["Libellé Objectif"], r[c["code_ind"]],
            r["Libellé Indicateur"], r["Libellé Sous Indicateur"], r.get("Unité") or None,
            (r.get(c["sens"]) if c["sens"] else None) or None,
            _valeur(r, c["n2"]), _valeur(r, c["n1"]), _valeur(r, c["cible"]), _valeur(r, c["realise"]),
            r.get(c["atteinte"]) or None, _valeur(r, c["cible_s"]),
            rap if page else csv_doc, page,
        ))
    with conn.transaction():
        conn.execute("delete from indicateurs_performance where annee = %s", (annee,))
        with conn.cursor() as cur:
            cur.executemany(
                """insert into indicateurs_performance (annee, programme_code, objectif_code, objectif,
                     indicateur_code, indicateur, sous_indicateur, unite, sens, realise_n2, realise_n1, cible, realise,
                     atteinte, cible_suivante, document_id, page_no)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", lignes)
    stats["chargés"] = len(lignes)
    return stats
