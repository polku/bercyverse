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

DATASETS = {2025: "https://www.data.gouv.fr/datasets/performance-de-la-depense-rap-2025"}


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


def _valeur(r: dict[str, str], col: str, col_abs: str) -> str | None:
    return r.get(col) or r.get(col_abs) or None  # « Sans objet », « Non déterminé »… quand il n'y a pas de chiffre


def charger(conn: psycopg.Connection, path: Path, annee: int) -> Counter:
    if annee not in DATASETS:  # les noms de colonnes (« Exec 2025 »…) sont ceux du RAP 2025
        raise ValueError(f"jeu de données RAP {annee} inconnu")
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
    vus: set[tuple[str, str]] = set()
    lignes = []
    for r in lire(path):
        if r.get("Type de secteur") != "Programme":
            continue
        m = re.match(r"P(\d+)-\d+-\d+$", r["Code Externe Indicateur"])
        if not m:
            stats["code d'indicateur illisible"] += 1
            continue
        cle = (r["Code Externe Indicateur"], r["Libellé Sous Indicateur"])
        if cle in vus:
            raise ValueError(f"indicateur en double dans le jeu de données : {cle}")
        vus.add(cle)
        rap = raps.get(r["Code Mission"]) or titres.get(norm(r["Mission"]))
        page = trouver_page(pages_de(rap), r["Libellé Indicateur"], r["Libellé Sous Indicateur"],
                            r.get("Exec 2025")) if rap else None
        stats["page du RAP" if page else ("RAP absent du corpus" if not rap else "tableau introuvable")] += 1
        lignes.append((
            annee, int(m.group(1)), r["Code Externe Objectif"], r["Libellé Objectif"], r["Code Externe Indicateur"],
            r["Libellé Indicateur"], r["Libellé Sous Indicateur"], r.get("Unité") or None, r.get("Évolution ?") or None,
            _valeur(r, "Exec 2023", "absExec 2023"), _valeur(r, "Exec 2024", "absExec 2024"),
            _valeur(r, "2025 Cible", "abs 2025 Cible"), _valeur(r, "Exec 2025", "abs Exec 2025"),
            r.get("Atteinte de la cible 2025") or None, _valeur(r, "2026 Cible", "abs 2026 Cible"),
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
