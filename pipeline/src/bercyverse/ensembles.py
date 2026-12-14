"""Grands ensembles de la dépense publique hors budget de l'État : Sécurité sociale et collectivités territoriales.

Sources (téléchargées avec l'accord de l'utilisateur, `data/raw/secu_collectivites/`) :
  - PLFSS 2026, annexe 3, tableau 5 « Charges et produits nets des régimes de base, par branche, en 2026 » (p. 14) ;
  - rapport sur la situation des finances publiques locales (PLF 2026), p. 9 (dépenses des APUL 2024) et
    figure 23 p. 31 (transferts financiers de l'État aux collectivités, PLF 2026, en M€).
Validation stricte : chaque ligne du tableau 5 a 6 montants ; prestations légales + extralégales = prestations nettes et
produits − charges = résultat (à l'arrondi près, 0,15 Md€) pour chaque branche ; les composantes de la figure 23
somment (à l'arrondi du Md€ près) les totaux imprimés 53, 108 et 155 Md€. Aucune valeur n'est reprise de mémoire.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import psycopg

from .ingest import DATA_DIR, DocMeta, ingest_local_pdf

DIR = DATA_DIR / "raw" / "secu_collectivites"
SOURCES = {
    "secu": ("PLFSS2026-Annexe3.pdf",
             "https://www.assemblee-nationale.fr/dyn/contenu/visualisation/1089896/file/PLFSS2026-Annexe3-20251015-103900-55-4.pdf",
             "PLFSS 2026 - Annexe 3 (équilibre financier de la Sécurité sociale)"),
    "ondam": ("PLFSS2026-Annexe5.pdf",
              "https://www.assemblee-nationale.fr/dyn/contenu/visualisation/1088682/file/PLFSS2026-Annexe5-2025-10-14_avec%20couverture-2.pdf",
              "PLFSS 2026 - Annexe 5 (ONDAM et dépenses de santé)"),
    "ofgl_annexes": ("OFGL-2026-Annexes-1-2.pdf",
                     "https://www.collectivites-locales.gouv.fr/files/files/Etudes-et-statistiques/OFGL/rapport%202026/Annexes%201-2.pdf",
                     "OFGL - Rapport 2026 sur les finances locales, annexes 1 et 2 (exercice 2025)"),
    "ofgl_vue": ("OFGL-pre-rapport-2026-Vue-ensemble.pdf",
                 "https://www.collectivites-locales.gouv.fr/files/files/Etudes-et-statistiques/OFGL/pre%20rapport%202026/1-%20Vue%20d%27ensemble.pdf",
                 "OFGL - Pré-rapport 2026, vue d'ensemble sur l'année 2025"),
    "cor": ("COR-RA2026-Part2-Chap1-depenses.pdf",
            "https://www.cor-retraites.fr/sites/default/files/2026-06/RA_Part2_Chap1.pdf",
            "COR - Rapport annuel juin 2026, partie 2 chapitre 1 : les dépenses du système de retraite"),
    "agirc": ("20260331_CP_Resultats-Agirc-Arrco-2025.pdf",
              "https://www.agirc-arrco.fr/storage/20260331_CP_Resultats-Agirc-Arrco-2025.pdf",
              "Agirc-Arrco - Communiqué de presse du 31 mars 2026 : résultats 2025"),
    "ccss": ("CCSS-octobre-2025.pdf",
             "https://www.securite-sociale.fr/files/live/sites/SSFR/files/medias/CCSS/2025/CCSS_octobre%202025_VDEF.pdf",
             "Rapport à la Commission des comptes de la Sécurité sociale, octobre 2025 (résultats 2024, prévisions 2025 et 2026)"),
    # téléchargé par `add-pdf` (rangé à la racine de data/raw, d'où le chemin relatif)
    "senat_placss": ("../www.senat.fr_rap_a25-747_a25-7471.pdf",
                     "https://www.senat.fr/rap/a25-747/a25-7471.pdf",
                     "Sénat - Avis sur le projet de loi d'approbation des comptes de la sécurité sociale 2025 (commission des finances)"),
    "lfss2026": ("../www.assemblee-nationale.fr_dyn_17_textes_l17t0199_texte-adopte-provisoire.pdf",
                 "https://www.assemblee-nationale.fr/dyn/17/textes/l17t0199_texte-adopte-provisoire.pdf",
                 "Loi de financement de la sécurité sociale pour 2026 - texte définitif adopté le 16 décembre 2025 (TA n° 199)"),
    "collectivites": ("Rapport-organique-finances-locales-PLF2026.pdf",
                      "https://www.assemblee-nationale.fr/dyn/contenu/visualisation/1087927/file/Rapport%20organique%20finances%20locales%20PLF%202026%20VF-1.pdf",
                      "PLF 2026 - Rapport sur la situation des finances publiques locales"),
}
EDITEURS = {"ccss": "Direction de la Sécurité sociale (securite-sociale.fr)", "senat_placss": "Sénat"}
BRANCHES = ["Maladie", "Vieillesse", "Famille", "AT-MP", "Autonomie", "Régimes de base"]
TOL = 0.15


@dataclass
class Ligne:
    ensemble: str
    section: str
    libelle: str
    meur: float
    annee: int
    page: int
    extrait: str
    source: str = ""  # clé de SOURCES si différente de la valeur par défaut de l'ensemble


def _nombres(s: str) -> list[float]:
    return [float(x.replace(",", ".").replace("−", "-").replace("­", "-")) for x in re.findall(r"[-−­]?\d+(?:,\d+)?", s)]


def secu(texte: str, page: int) -> list[Ligne]:
    """Lignes du tableau 5 (en Md€, converties en M€). Lève ValueError si une validation échoue."""
    def row(prefix: str) -> tuple[list[float], str]:
        m = re.search(rf"^{prefix}\s+(.*)$", texte, re.M)
        if not m:
            raise ValueError(f"ligne introuvable : {prefix}")
        v = _nombres(m.group(1).replace("%", ""))
        v = v[:6]
        if len(v) != 6:
            raise ValueError(f"{prefix} : {len(v)} montants au lieu de 6")
        return v, m.group(0).strip()

    ch, x_ch = row(r"CH ARGES N ETTES")
    pr, x_pr = row(r"Prestations sociales nettes")
    lg, _ = row(r"Prestations légales nettes")
    ex, _ = row(r"Prestations extralégales nettes")
    pn, x_pn = row(r"PRODUITS N ETS")
    rs, x_rs = row(r"RESULTAT N ET")
    re_, x_re = row(r"Reçus de l'Etat")
    for i, b in enumerate(BRANCHES):
        if abs(lg[i] + ex[i] - pr[i]) > TOL:
            raise ValueError(f"{b} : prestations légales + extralégales ≠ prestations nettes")
        if abs(pn[i] - ch[i] - rs[i]) > TOL:
            raise ValueError(f"{b} : produits − charges ≠ résultat")
        if pr[i] > ch[i] + TOL:
            raise ValueError(f"{b} : prestations > charges")
    out = []
    for i, b in enumerate(BRANCHES):
        out += [Ligne("secu", "charges", b, round(ch[i] * 1000), 2026, page, x_ch),
                Ligne("secu", "prestations", b, round(pr[i] * 1000), 2026, page, x_pr),
                Ligne("secu", "produits", b, round(pn[i] * 1000), 2026, page, x_pn),
                Ligne("secu", "resultat", b, round(rs[i] * 1000), 2026, page, x_rs)]
    out.append(Ligne("secu", "recu_etat", "Régimes de base", round(re_[5] * 1000), 2026, page, x_re))
    return out


# Tableau 5 complet : (code, libellé imprimé, code du parent). Les lignes « C… » sont lues avant « PRODUITS N ETS », les « P… » après
# (« Transferts nets » figure dans les deux moitiés). Chaque parent doit égaler la somme de ses enfants, branche par branche.
TABLEAU5 = [
    ("C", "CH ARGES N ETTES", None),
    ("C1", "Prestations sociales nettes", "C"),
    ("C1a", "Prestations légales nettes", "C1"),
    ("C1b", "Prestations extralégales nettes", "C1"),
    ("C2", "Transferts nets", "C"),
    ("C2a", "Transferts avec d'autres régimes de base", "C2"),
    ("C2b", "Transfert avec des fonds", "C2"),
    ("C2c", "Autres transferts versés", "C2"),
    ("C3", "Charges de gestion courante", "C"),
    ("C4", "Autres charges", "C"),
    ("C4a", "Charges financières", "C4"),
    ("C4b", "Charges diverses", "C4"),
    ("P", "PRODUITS N ETS", None),
    ("P1", "Cotisations, contributions et recettes fiscales nettes", "P"),
    ("P1a", "Cotisations sociales", "P1"),
    ("P1b", "Cotisations prises en charge par l’État", "P1"),
    ("P1c", "Contribution de l'employeur", "P1"),
    ("P1d", "CSG", "P1"),
    ("P1e", "Autres contributions sociales", "P1"),
    ("P1f", "Recettes fiscales", "P1"),
    ("P1g", "Charges liées au non-recouvrement", "P1"),
    ("P2", "Transferts nets", "P"),
    ("P2a", "Reçus des régimes de base", "P2"),
    ("P2b", "Reçus des fonds de financement", "P2"),
    ("P2c", "Reçus de l'Etat", "P2"),
    ("P2d", "Autres", "P2"),
    ("P3", "Autres produits", "P"),
    ("P3a", "Produits financiers", "P3"),
    ("P3b", "Produits divers", "P3"),
]


def tableau5(texte: str, page: int) -> list[Ligne]:
    """Toutes les lignes du tableau 5, par branche (section « t5_<code> », libellé = branche). Lève ValueError si un parent ne
    retombe pas sur la somme de ses enfants (à l'arrondi de 0,05 Md€ par terme près) ou si produits − charges ≠ résultat."""
    i = texte.index("PRODUITS N ETS")
    moities = {"C": texte[:i], "P": texte[i:]}
    val: dict[str, tuple[list[float], str]] = {}
    for code, lib, _ in TABLEAU5:
        m = re.search(rf"^{re.escape(lib)}\s+([-−­]?\d.*)$", moities[code[0]], re.M)
        if not m:
            raise ValueError(f"tableau 5 : ligne introuvable : {lib}")
        v = _nombres(m.group(1).replace("%", ""))[:6]
        if len(v) != 6:
            raise ValueError(f"tableau 5 : {lib} : {len(v)} montants au lieu de 6")
        val[code] = (v, m.group(0).strip())
    for code, lib, _ in TABLEAU5:
        enfants = [c for c, _, p in TABLEAU5 if p == code]
        if not enfants:
            continue
        for k, b in enumerate(BRANCHES):
            s = sum(val[c][0][k] for c in enfants)
            if abs(s - val[code][0][k]) > 0.05 * (len(enfants) + 1) + 1e-9:
                raise ValueError(f"tableau 5 : {b} : {lib} ({val[code][0][k]}) ≠ somme des sous-lignes ({s:.3f})")
    m = re.search(r"^RESULTAT N ET\s+(.*)$", texte, re.M)
    if not m:
        raise ValueError("tableau 5 : ligne du résultat introuvable")
    rs = _nombres(m.group(1))[:6]
    for k, b in enumerate(BRANCHES):
        if abs(val["P"][0][k] - val["C"][0][k] - rs[k]) > TOL:
            raise ValueError(f"tableau 5 : {b} : produits − charges ≠ résultat")
    return [Ligne("secu", f"t5_{code}", b, round(val[code][0][k] * 1000), 2026, page, val[code][1])
            for code, _, _ in TABLEAU5 for k, b in enumerate(BRANCHES)]


_MONTANT = re.compile(r"[-−]?\d{1,3}(?: \d{3})*,\d")  # « 1 167,9 » : séparateur de milliers = espace, une décimale


def tableau17(texte: str, page: int) -> list[Ligne]:
    """Subventions d'équilibre de l'État aux régimes spéciaux, PLF 2026 (tableau 17 de l'annexe 3, en M€ ; section
    « regimes_speciaux »). Un libellé peut s'étendre sur plusieurs lignes : il court jusqu'à la ligne qui porte les 9 montants
    (2018 à PLF 2026). Lève ValueError si une ligne n'a pas 9 montants ou si, pour une année, les régimes ne somment pas le
    total imprimé (à 0,05 M€ par terme près)."""
    debut = re.search(r"^2018 2019 .*PLF2026\s*$", texte, re.M)
    if not debut:
        raise ValueError("tableau 17 : en-tête des années introuvable")
    lignes: list[tuple[str, list[float], str]] = []
    tampon: list[str] = []
    for l in texte[debut.end():].splitlines():
        l = l.strip()
        if not l:
            continue
        m = _MONTANT.search(l)
        if not m:
            tampon.append(l)
            continue
        v = [float(x.replace(" ", "").replace(",", ".").replace("−", "-")) for x in _MONTANT.findall(l[m.start():])]
        if len(v) != 9:
            raise ValueError(f"tableau 17 : {l} : {len(v)} montants au lieu de 9")
        lib = " ".join(tampon + [l[:m.start()].strip()]).strip()
        lignes.append((lib, v, " ".join(tampon + [l])))
        tampon = []
        if lib.startswith("Total"):
            break
    if not lignes or not lignes[-1][0].startswith("Total"):
        raise ValueError("tableau 17 : ligne du total introuvable")
    *regimes, total = lignes
    for k in range(9):
        s = sum(v[k] for _, v, _ in regimes)
        if abs(s - total[1][k]) > 0.05 * len(regimes) + 1e-9:
            raise ValueError(f"tableau 17 : colonne {k + 1} : somme des régimes {s:.1f} ≠ total {total[1][k]}")
    return [Ligne("secu", "regimes_speciaux", lib, v[8], 2026, page, ex) for lib, v, ex in lignes]


ONDAM = ["ONDAM total", "Soins de ville", "Établissements de santé", "Établissements et services médico-sociaux",
         "Établissements et services pour personnes âgées", "Établissements et services pour personnes handicapées",
         "Fonds d'intervention régional et Soutien national à l'investissement", "Autres prises en charge"]


def ondam(texte: str, page: int) -> list[Ligne]:
    """ONDAM 2026 par sous-objectif (tableau 8 de l'annexe 5). Validé : six sous-objectifs = total, médico-social = âgées + handicapées,
    taux d'évolution imprimé compatible avec les montants (aux arrondis près), 2025 comme 2026."""
    t = texte.replace("\u202f", " ").replace("\u00a0", " ")
    t = t[t.index("Tableau 8"):]
    t = t[t.index("ONDAM TOTAL"):]
    trip = re.findall(r"(\d+,\d)\s+(-?\d+,\d)\s*%\s+(\d+,\d)", re.sub(r"\s+", " ", t))[:8]
    if len(trip) != 8:
        raise ValueError(f"tableau 8 : {len(trip)} lignes chiffrées au lieu de 8")
    v = [(float(a.replace(",", ".")), float(r.replace(",", ".")), float(b.replace(",", "."))) for a, r, b in trip]
    for an, i in (("2025", 0), ("2026", 2)):
        feuilles = [v[k][i] for k in (1, 2, 4, 5, 6, 7)]
        if abs(sum(feuilles) - v[0][i]) > 0.05 * (len(feuilles) + 1) + 1e-9:  # arrondi à 0,1 Md€ de chaque terme
            raise ValueError(f"ONDAM {an} : sous-objectifs ≠ total")
        if abs(v[4][i] + v[5][i] - v[3][i]) > 0.15 + 1e-9:
            raise ValueError(f"ONDAM {an} : âgées + handicapées ≠ médico-social")
    for a, r, b in v:
        lo, hi = ((b - 0.05) / (a + 0.05) - 1) * 100 - 0.05, ((b + 0.05) / (a - 0.05) - 1) * 100 + 0.05  # bornes dues à l'arrondi
        if not lo <= r <= hi:
            raise ValueError("ONDAM : taux d'évolution incohérent")
    out = []
    for k, nom in enumerate(ONDAM):
        a, r, b = v[k]
        if k == 3:
            continue  # le médico-social est la somme des deux lignes suivantes (vérifiée) : pas de double compte
        out.append(Ligne("secu", "ondam", nom, round(b * 1000), 2026, page, f"{a} {r}% {b}".replace(".", ",")))
    return out


def economies(texte: str, page: int) -> list[Ligne]:
    """Économies de l'ONDAM 2026 (texte de l'annexe 5, p. 30) : total 7,1 Md€ = 3,7 (maîtrise tarifaire) + 3,4 (transferts de charges),
    chaque groupe étant la somme de ses mesures aux arrondis près (0,1 Md€ par terme). Refus si un montant manque ou ne somme pas."""
    t = re.sub(r"\s+", " ", texte.replace("\u202f", " ").replace("\u00a0", " "))
    m = re.search(r"économies de (\d,\d) Md€", t)
    g1 = re.search(r"(\d,\d) Md€ au titre des mesures de maîtrise tarifaire", t)
    g2 = re.search(r"(\d,\d) Md€ au titre des transferts de charges", t)
    if not (m and g1 and g2):
        raise ValueError("économies de l'ONDAM : totaux introuvables")
    mesures = [
        ("tarifaire", "Baisse de prix et bon usage des produits de santé", r"produits de santé pour (\d,\d) ?Md€"),
        ("tarifaire", "Efficience sur les achats en établissements de santé et médico-sociaux", r"intérim…\) pour (\d,\d) ?Md€"),
        ("tarifaire", "Protocoles de maîtrise des dépenses en ville et lutte contre les rentes", r"rentes pour (\d,\d) ?Md€"),
        ("tarifaire", "Baisse du remboursement des cures thermales", r"cures thermales par l.assurance -?maladie obligatoire pour (\d,\d) ?Md€"),
        ("transferts", "Franchises et participations forfaitaires (plafonds et montants)", r"participations forfaitaires pour (\d,\d) ?Md€"),
        ("transferts", "Plafond des revenus pris en compte pour les indemnités journalières maladie", r"calcul des IJ maladie pour (\d,\d) ?Md€"),
        ("transferts", "Part des complémentaires santé à l'hôpital", r"à l.hôpital pour (\d,\d) ?Md€"),
        ("transferts", "Fin de l'exemption de ticket modérateur (médicaments à faible service médical rendu, ALD)", r"rendu pour les assurés en affection de longue durée pour (\d,\d) ?Md€"),
    ]
    num = lambda x: float(x.replace(",", "."))
    out = [Ligne("secu", "ondam_economies", "Économies totales", round(num(m.group(1)) * 1000), 2026, page, m.group(0))]
    sommes = {"tarifaire": 0.0, "transferts": 0.0}
    for g, lib, rx in mesures:
        x = re.search(rx, t)
        if not x or not x.groups() or x.group(1) is None:
            raise ValueError(f"économies de l'ONDAM : mesure introuvable ({lib})")
        sommes[g] += num(x.group(1))
        out.append(Ligne("secu", f"ondam_economies_{g}", lib, round(num(x.group(1)) * 1000), 2026, page, x.group(0)))
    for g, gm in (("tarifaire", g1), ("transferts", g2)):
        if abs(sommes[g] - num(gm.group(1))) > 0.05 * 5 + 1e-9:
            raise ValueError(f"économies de l'ONDAM : mesures {g} ≠ total du groupe")
        out.append(Ligne("secu", "ondam_economies_groupe", g, round(num(gm.group(1)) * 1000), 2026, page, gm.group(0)))
    if abs(num(g1.group(1)) + num(g2.group(1)) - num(m.group(1))) > 0.1 + 1e-9:
        raise ValueError("économies de l'ONDAM : groupes ≠ total")
    return out


FIG23 = [("MRCT", "Mission « Relations avec les collectivités territoriales »", "concours"),
         ("PSR-CT hors DGF", "Prélèvements sur recettes hors DGF", "concours"),
         (r"DGF(?= \d)", "Dotation globale de fonctionnement", "concours"),
         ("DGF des régions", "DGF des régions", "concours"),
         ("Fraction de TVA des départements", "Fraction de TVA des départements (fonds de sauvegarde)", "divers"),
         ("Contreparties fiscales", "Contreparties fiscales (dégrèvements, frais de gestion et de recouvrement)", "divers"),
         ("Produit des amendes de police de la", "Produit des amendes de police de la circulation et des radars", "divers"),
         ("Subventions ministérielles", "Subventions ministérielles", "divers"),
         ("Fractions de fiscalités transférées", "Fractions de fiscalités transférées (TCIV, DMTO, ex-TICPE, TSCA, TASCOM)", "transferee"),
         ("Fractions de TVA", "Fractions de TVA (réformes TH, TFPB et CVAE)", "tva")]


def collectivites(figure: str, page: int, p9: str, page9: int) -> list[Ligne]:
    """Transferts de l'État 2026 (M€) de la figure 23, validés par les totaux 53 / 108 / 155 Md€, et dépenses des APUL 2024."""
    figure = figure.replace("\u202f", " ").replace("\u00a0", " ")
    out: list[Ligne] = []
    tot: dict[str, float] = {}
    for debut, libelle, groupe in FIG23:
        # le libellé peut être coupé sur deux lignes : le montant termine la première ligne (ou la suivante) du bloc
        lignes = figure.split("\n")
        idx = next((i for i, l in enumerate(lignes) if re.match(debut if debut.startswith("DGF") else re.escape(debut), l)), None)
        if idx is None:
            raise ValueError(f"composante introuvable : {debut}")
        bloc = lignes[idx]
        if not re.search(r"\d$", bloc.strip()):
            bloc = bloc.rstrip() + " " + lignes[idx + 1].strip()
        m = re.search(r"(\d{1,3}(?: \d{3})*)$", bloc.strip())
        if not m:
            raise ValueError(f"montant introuvable : {debut}")
        v = float(m.group(1).replace(" ", ""))
        tot[groupe] = tot.get(groupe, 0) + v
        out.append(Ligne("collectivites", f"transferts_{groupe}", libelle, v, 2026, page, bloc.strip()))
    concours = tot["concours"]
    transferts = concours + tot["divers"] + tot["transferee"]
    elargis = transferts + tot["tva"]
    for calc, imprime, nom in [(concours, 53, "concours financiers"), (transferts, 108, "transferts de l'État"),
                               (elargis, 155, "transferts élargis")]:
        if round(calc / 1000) != imprime:
            raise ValueError(f"{nom} : somme {calc} M€ ≠ {imprime} Md€ imprimés")
    m = re.search(r"à (\d{3},\d) Md€ en (2024)", p9.replace("\n", " "))
    if not m:
        raise ValueError("dépenses des APUL introuvables")
    out.append(Ligne("collectivites", "depenses_apul", "Dépenses des administrations publiques locales", float(m.group(1).replace(",", ".")) * 1000,
                     int(m.group(2)), page9, re.sub(r"\s+", " ", m.group(0))))
    return out


NIVEAUX = [("communes", "Communes", 8), ("gfp", "Groupements de communes à fiscalité propre", 9),
           ("departements", "Départements", 12), ("regions", "Régions et collectivités territoriales uniques", 13)]
METRIQUES = [("fonctionnement", r"DÉPENSES DE FONCTIONNEMENT \(1\)"), ("personnel", r"Frais de personnel"),
             ("intervention", r"Dépenses d'intervention"), ("concours", r"Concours de l'État"),
             ("investissement", r"DÉPENSES D'INVESTISSEMENT hors remboursements \(4\)"),
             ("total", r"DÉPENSES TOTALES hors remboursements \(6\) = \(1\)\+\(4\)")]
_SEPT = r"(\d+,\d+) ([+-]\d+,\d) ?% (\d+,\d+) ([+-]\d+,\d) ?% (\d+,\d+) ([+-]\d+,\d) ?% (\d+,\d+)$"


def _niveau(texte: str, nom: str, croissance: bool = True) -> dict[str, tuple[float, str]]:
    """{métrique: (montant 2025 en Md€, ligne imprimée)} d'une fiche financière (budgets principaux). La croissance imprimée
    2025/2024 doit être compatible avec les deux montants (arrondis) : garde contre une colonne mal lue. Désactivée pour les régions et
    l'ensemble : la note (b) de leurs fiches précise que les évolutions sont calculées hors CTU de Martinique et hors recettes
    ferroviaires, donc sur un autre champ que les montants imprimés (les sommes restent contrôlées)."""
    t = texte.replace("\u202f", " ").replace("\u00a0", " ")
    out = {}
    for cle, debut in METRIQUES:
        m = next((re.match(debut + r" " + _SEPT, l.strip()) for l in t.split("\n") if re.match(debut + " ", l.strip())), None)
        if not m:
            raise ValueError(f"{nom} : ligne « {cle} » introuvable ou illisible")
        v24, g, v25 = (float(m.group(k).replace(",", ".")) for k in (5, 6, 7))
        e = 0.0051 if "," in m.group(7) and len(m.group(7).split(",")[1]) == 2 else 0.0006
        lo, hi = ((v25 - e) / (v24 + e) - 1) * 100 - 0.05, ((v25 + e) / (v24 - e) - 1) * 100 + 0.05
        if croissance and not lo <= g <= hi:
            raise ValueError(f"{nom} : croissance imprimée {g} % incompatible avec {v24} → {v25} ({cle})")
        out[cle] = (v25, m.group(0))
    if abs(out["fonctionnement"][0] + out["investissement"][0] - out["total"][0]) > 0.0151:
        raise ValueError(f"{nom} : fonctionnement + investissement ≠ dépenses totales")
    return out


def niveaux(pages: dict[int, str]) -> list[Ligne]:
    """Dépenses 2025 des budgets principaux par niveau (annexe 2A de l'OFGL), en M€. Les quatre niveaux doivent sommer la fiche
    « ensemble des collectivités locales (hors syndicats) » (p. 14) pour le fonctionnement, l'investissement, le total et les concours de l'État."""
    out: list[Ligne] = []
    cumul = {c: 0.0 for c, _ in METRIQUES}
    for code, nom, pg in NIVEAUX:
        d = _niveau(pages[pg], nom, croissance=code != "regions")
        for cle, _ in METRIQUES:
            cumul[cle] += d[cle][0]
            out.append(Ligne("collectivites", f"niveau_{code}", cle, round(d[cle][0] * 1000), 2025, pg, d[cle][1], "ofgl_annexes"))
    ens = _niveau(pages[14], "ensemble des collectivités", croissance=False)
    for cle, _ in METRIQUES:
        if cle != "personnel" and cle != "intervention" and abs(cumul[cle] - ens[cle][0]) > 0.031:
            raise ValueError(f"niveaux : somme {cumul[cle]:.2f} ≠ {ens[cle][0]} Md€ de l'ensemble ({cle})")
    return out


def retraites(texte: str, page: int) -> list[Ligne]:
    """Dépenses de retraite 2025 de l'ensemble des régimes obligatoires (COR, rapport annuel 2026, p. 65 imprimée) : dépenses brutes
    422,2 Md€ (14,1 % du PIB), dont prestations de base et complémentaire 401 Md€ = droit direct 361 + droit dérivé 39 (arrondis),
    et dépenses nettes de prélèvements 394 Md€ (13,2 % du PIB). Contrôles : 361 + 39 = 401 à 1 Md€ près ; 401 < 422,2 ; les deux
    parts de PIB impliquent le même PIB à 1,5 % près."""
    t = re.sub(r"\s+", " ", texte.replace("\u202f", " ").replace("\u00a0", " ")).replace("’", "'")
    f = lambda x: float(x.replace(",", "."))
    b = re.search(r"dépenses brutes du système de retraite s'élèvent à (\d+,\d) milliards d'euros \(Md€\), soit (\d+,\d) ?% du PIB", t)
    p = re.search(r"(\d+) Md€ sont consacrés aux prestations de retraite de base et complémentaire \(hors Aspa\), dont (\d+) Md€ aux pensions de droit direct .{0,40}? et (\d+) Md€ aux pensions de droit dérivé", t)
    n = re.search(r"dépenses nettes de prélèvements du système de retraite s'élevaient à (\d+) milliards d'euros en \d{4}, soit (\d+,\d) ?% du PIB", t)
    if not (b and p and n):
        raise ValueError("retraites COR : un montant est introuvable")
    brut, pib_b, prest, dd, dder, net, pib_n = f(b.group(1)), f(b.group(2)), f(p.group(1)), f(p.group(2)), f(p.group(3)), f(n.group(1)), f(n.group(2))
    if abs(dd + dder - prest) > 1 or prest >= brut:
        raise ValueError("retraites COR : droit direct + droit dérivé ≠ prestations, ou prestations ≥ dépenses brutes")
    if abs((brut / pib_b) / (net / pib_n) - 1) > 0.015:
        raise ValueError("retraites COR : les parts de PIB impliquent des PIB différents")
    lig = lambda lib, v, m: Ligne("secu", "retraites_cor", lib, round(v * 1000), 2025, page, m.group(0), "cor")
    return [lig("Dépenses brutes du système de retraite", brut, b), lig("Prestations de retraite de base et complémentaire (hors Aspa)", prest, p),
            lig("dont pensions de droit direct", dd, p), lig("dont pensions de droit dérivé", dder, p),
            lig("Dépenses nettes de prélèvements", net, n)]


def agirc_arrco(p1: str, p2: str) -> list[Ligne]:
    """Communiqué de presse officiel de l'Agirc-Arrco (31 mars 2026) : résultat 2025 de 1,4 Md€ = technique 0,3 + financier 1,1 ;
    réserves 91,2 Md€ au 31/12/2025 ; allocations annuelles « 101 Md€ » (arrondi, formule « aujourd'hui »). Le tableau des opérations
    est une image : seuls les montants du texte sont repris."""
    t1 = re.sub(r"\s+", " ", p1.replace("\u202f", " ")).replace("’", "'")
    t2 = re.sub(r"\s+", " ", p2.replace("\u202f", " ")).replace("’", "'")
    f = lambda x: float(x.replace(",", "."))
    g = re.search(r"résultat de (\d,\d) milliards? d'euros au titre de la retraite complémentaire", t1)
    te = re.search(r"À hauteur de (\d,\d) milliard d'euros, du résultat technique", t1)
    fi = re.search(r"À hauteur d.(\d,\d) milliard d'euros, du résultat financier", t1)
    rs = re.search(r"s'élevaient, à la clôture de l'exercice, à (\d+,\d) milliards d'euros", t1)
    al = re.search(r"montant total annuel des allocations versées s'élève aujourd'hui à (\d+) Md€", t2)
    if not all((g, te, fi, rs, al)):
        raise ValueError("Agirc-Arrco : un montant est introuvable")
    if abs(f(te.group(1)) + f(fi.group(1)) - f(g.group(1))) > 0.05:
        raise ValueError("Agirc-Arrco : technique + financier ≠ résultat global")
    lig = lambda lib, v, m, pg, an=2025: Ligne("secu", "agirc_arrco", lib, round(v * 1000), an, pg, m.group(0), "agirc")
    return [lig("Allocations annuelles versées (montant arrondi cité par le communiqué)", float(al.group(1)), al, 2, 2026),
            lig("Résultat global 2025", f(g.group(1)), g, 1), lig("dont résultat technique", f(te.group(1)), te, 1),
            lig("dont résultat financier", f(fi.group(1)), fi, 1), lig("Réserves au 31 décembre 2025 (valeur de marché)", f(rs.group(1)), rs, 1)]


GROUPES_FONCTION = ["Services généraux", "Sécurité et salubrité publiques", "Enseignement, formation et apprentissage",
                    "Culture, vie sociale, sport et jeunesse", "Santé, action sociale", "Aménagement des territoires et habitat",
                    "Environnement", "Transports, routes et voiries", "Action économique"]
FONCTION_PAGES = [("communes", "Communes de 3 500 habitants ou plus", 46), ("gfp", "Groupements à fiscalité propre dans le champ", 47),
                  ("departements", "Départements", 48), ("regions", "Régions et CTU", 49)]
_N = r"(\d{1,3}(?:\u202f\d{3})*)"


def _fonction(texte: str, nom: str) -> dict[str, tuple[int, int, int, str]]:
    """{groupe: (fonctionnement, investissement, total en M€, ligne imprimée)} d'une fiche F (annexe 2F). Chaque groupe est lu sur
    sa ligne (« fonctionnement hors charges financières, investissement hors remboursements, total, [€/hab.], part, évolution ») ;
    fonctionnement + investissement = total (à 1 M€ près) et les neuf groupes somment la ligne TOTAL (à 5 M€ près)."""
    t = texte.replace("\u00a0", " ")
    out = {}
    for g in GROUPES_FONCTION:
        m = re.search(re.escape(g) + rf" {_N} {_N} {_N}(?: {_N})? [\d,]+ ?% [+-]?[\d,]+ ?%", t)
        if not m:
            raise ValueError(f"{nom} : groupe « {g} » introuvable")
        f, i, tot = (int(m.group(k).replace("\u202f", "")) for k in (1, 2, 3))
        if abs(f + i - tot) > 1:
            raise ValueError(f"{nom} : {g} : fonctionnement + investissement ≠ total")
        out[g] = (f, i, tot, re.sub(r"\s+", " ", m.group(0)).replace("\u202f", " "))
    mt = re.search(rf"\n(?:TOTAL|Total)[^\n]*? {_N} {_N} {_N}(?: {_N})? [\d,]+ ?% [+-]?[\d,]+ ?%", t)
    if not mt:
        raise ValueError(f"{nom} : ligne TOTAL introuvable")
    for k, idx in ((1, 0), (2, 1), (3, 2)):
        if abs(sum(v[idx] for v in out.values()) - int(mt.group(k).replace("\u202f", ""))) > 5:
            raise ValueError(f"{nom} : les neuf groupes ne somment pas le total imprimé")
    return out


def fonctions(pages: dict[int, str]) -> list[Ligne]:
    """Dépenses 2025 par fonction (neuf groupes de la nomenclature commune de l'OFGL), par niveau, en M€ (hors charges financières
    et remboursements de dette). Champ : collectivités tenues de ventiler (communes d'au moins 3 500 habitants, groupements dans le champ)."""
    out: list[Ligne] = []
    for code, nom, pg in FONCTION_PAGES:
        for g, (f, i, tot, ligne) in _fonction(pages[pg], nom).items():
            out.append(Ligne("collectivites", f"fonction_{code}", g, tot, 2025, pg, ligne, "ofgl_annexes"))
    return out


def soldes(texte: str, page: int) -> list[Ligne]:
    """Soldes 2025 en comptabilité nationale (vue d'ensemble de l'OFGL, p. 1 du PDF, p. 7 imprimée) : collectivités locales, ODAL, APUL,
    et par niveau. Les niveaux ne somment pas les collectivités (le texte n'en détaille que trois) : seule la cohérence
    collectivités + ODAL = APUL (arrondi) est exigée."""
    t = re.sub(r"\s+", " ", texte.replace("\u202f", " ").replace("\u00a0", " "))
    f = lambda x: float(x.replace("−", "-").replace(",", ".").replace(" ", ""))
    apul = re.search(r"Le solde des APUL est en déficit de (\d+,\d) Md€", t)
    coll = re.search(r"Le solde des collectivités locales se réduit de [\d,]+ Md€, à (-\s?\d+,\d) Md€", t)
    odal = re.search(r"déficit des ODAL .{0,320}? à (\d+,\d) Md€ en 2025", t)
    com = re.search(r"déficit des communes se creuse et \((-\s?\d+,\d) Md€", t)
    dep = re.search(r"celui des départements se réduit \((-\s?\d+,\d) Md€", t)
    reg = re.search(r"tout comme celui des régions \((-\s?\d+,\d) Md€", t)
    if not all((apul, coll, odal, com, dep, reg)):
        raise ValueError("soldes 2025 : un montant est introuvable")
    v = {"Administrations publiques locales": (-f(apul.group(1)), apul), "Collectivités locales": (f(coll.group(1)), coll),
         "ODAL": (-f(odal.group(1)), odal), "Communes": (f(com.group(1)), com), "Départements": (f(dep.group(1)), dep), "Régions": (f(reg.group(1)), reg)}
    if abs(v["Administrations publiques locales"][0] - v["Collectivités locales"][0] - v["ODAL"][0]) > 0.15:
        raise ValueError("soldes 2025 : collectivités + ODAL ≠ APUL")
    out = [Ligne("collectivites", "solde_cn", lib, round(x * 1000), 2025, page, m.group(0), "ofgl_vue") for lib, (x, m) in v.items()]
    return out


def charger(conn: psycopg.Connection) -> tuple[list[Ligne], dict[str, int]]:
    docs = {}
    for k, (fichier, url, titre) in SOURCES.items():
        docs[k] = ingest_local_pdf(conn, DIR / fichier, DocMeta(url=url, title=titre, publisher=EDITEURS.get(k, "Assemblée nationale (annexe au PLF/PLFSS)"), doc_type="annexe_budgetaire"))
    page = lambda d, n: conn.execute("select text from pages where document_id=%s and page_no=%s", (d, n)).fetchone()[0]
    lignes = secu(page(docs["secu"], 14), 14) + tableau5(page(docs["secu"], 14), 14) + tableau17(page(docs["secu"], 18), 18) + ondam(page(docs["ondam"], 31), 31) + economies(page(docs["ondam"], 31), 31) + collectivites(page(docs["collectivites"], 31), 31, page(docs["collectivites"], 9), 9)
    lignes += niveaux({n: page(docs["ofgl_annexes"], n) for n in (8, 9, 12, 13, 14)}) + fonctions({n: page(docs["ofgl_annexes"], n) for n in (46, 47, 48, 49)}) + soldes(page(docs["ofgl_vue"], 1), 1) + retraites(page(docs["cor"], 3), 3) + agirc_arrco(page(docs["agirc"], 1), page(docs["agirc"], 2))
    from .ccss import dette as ccss_dette, dette_annexe3, famille as ccss_famille, hors_ondam as ccss_hors_ondam

    lignes += ccss_famille(page(docs["ccss"], 102), 102) + ccss_hors_ondam(page(docs["ccss"], 92), 92)
    lignes += ccss_dette(page(docs["ccss"], 34), 34, page(docs["ccss"], 226), 226, page(docs["ccss"], 227), 227) + dette_annexe3(page(docs["secu"], 39), 39)
    from .senat_placss import lignes as senat_dette

    lignes += senat_dette(page(docs["senat_placss"], 18), page(docs["senat_placss"], 19), page(docs["senat_placss"], 21))
    from .lfss2026 import equilibre as vote_equilibre, ondam as vote_ondam

    lignes += vote_equilibre(page(docs["lfss2026"], 49), 49) + vote_ondam(page(docs["lfss2026"], 134), 134)
    conn.execute("truncate ensemble_lignes")
    for x in lignes:
        d = docs[x.source] if x.source else docs["ondam"] if x.section.startswith("ondam") else docs["secu"] if x.ensemble == "secu" else docs["collectivites"]
        conn.execute("insert into ensemble_lignes values (%s,%s,%s,%s,%s,%s,%s,%s)",
                     (x.ensemble, x.section, x.libelle, x.meur, x.annee, d, x.page, x.extrait))
    from .impositions import lire as lire_impositions

    conn.execute("truncate impositions_affectees")
    for k, i in enumerate(lire_impositions(DIR / SOURCES["secu"][0])):
        conn.execute("insert into impositions_affectees values (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                     (k, i.libelles, i.categorie, i.recouvrement, i.m2026, i.m2025, docs["secu"], i.page, i.extrait))
    return lignes, docs
