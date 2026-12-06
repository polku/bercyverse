"""Commissions et instances consultatives ou délibératives placées auprès du Premier ministre ou des ministres, d'après
le jaune budgétaire qui les recense chaque année (annexe au projet de loi de finances).

Le jaune est un tableau à dix colonnes : instance, texte institutif, nombre de membres, coût de fonctionnement
(milliers d'euros) 2022-2024, nombre de réunions 2022-2024, observations. Ses bordures sont dessinées dans le PDF :
on les lit (`pdftocairo -svg`), puis chaque mot (`pdftotext -bbox`) est placé dans la cellule qui le contient. Une
ligne du tableau coupée par un saut de page (première ligne de page sans nom ni chiffres) complète la précédente.
Rien n'est recalculé : les chiffres sont recopiés tels qu'imprimés.
"""

import html
import re
import subprocess
import tempfile
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

NOMBRE = re.compile(r"^(?:\d{1,3}(?: \d{3})+|\d+)(?:,\d+)?$")
SECTION = re.compile(r"^(\d{1,2})\. (\S.*)$")
PAGE = re.compile(r"<page [^>]*>(.*?)</page>", re.S)
MOT = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>')
RECT = re.compile(r'<path [^>]*d="M ([\d.]+) ([\d.]+) L ([\d.]+) ([\d.]+) L ([\d.]+) ([\d.]+) L ([\d.]+) ([\d.]+) Z')
NB_COLONNES = 10


@dataclass
class Mot:
    x0: float
    y0: float
    x1: float
    y1: float
    texte: str


@dataclass
class Instance:
    ministere: str
    page: int
    nom: str = ""
    texte: str = ""
    membres: str | None = None
    couts: list[str | None] = field(default_factory=lambda: [None] * 3)  # 2022, 2023, 2024 (milliers d'euros)
    reunions: list[str | None] = field(default_factory=lambda: [None] * 3)  # 2022, 2023, 2024
    observations: str = ""
    base: str = ""  # voir base_legale
    plus_ancien: int | None = None  # voir plus_ancien_texte


def mots(pdf: Path) -> list[list[Mot]]:
    xml = subprocess.run(["pdftotext", "-bbox", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    return [[Mot(*(float(m.group(i)) for i in range(1, 5)), texte=html.unescape(m.group(5)))
             for m in MOT.finditer(p.group(1))] for p in PAGE.finditer(xml)]


def _fusion(vals: list[float], tol: float) -> list[float]:
    out: list[float] = []
    for v in sorted(vals):
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def bordures(pdf: Path, page: int, ms: list[Mot], nb_colonnes: int = NB_COLONNES,
             col_nom: int = 0) -> tuple[list[float], list[float]]:
    """Ordonnées des séparations de lignes et abscisses des séparations de colonnes du tableau de la page.

    Les traits doublés (quelques points d'écart) comptent pour un ; un trait vertical à gauche de tout texte (cadre de
    page) est écarté. Seuls les traits horizontaux qui traversent la colonne du nom (`col_nom`) séparent deux lignes :
    les autres subdivisent une cellule."""
    with tempfile.TemporaryDirectory() as d:
        svg = Path(d) / "p.svg"
        subprocess.run(["pdftocairo", "-svg", "-f", str(page), "-l", str(page), str(pdf), str(svg)], check=True)
        contenu = svg.read_text()
    hs: list[tuple[float, float, float]] = []
    vs: list[float] = []
    for m in RECT.finditer(contenu.split("</defs>", 1)[-1]):
        xs, ys = [float(m.group(i)) for i in (1, 3, 5, 7)], [float(m.group(i)) for i in (2, 4, 6, 8)]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        if h < 1.5 and w > 10:
            hs.append(((min(ys) + max(ys)) / 2, min(xs), max(xs)))
        elif w < 1.5 and h > 5:
            vs.append((min(xs) + max(xs)) / 2)
    vs = _fusion(vs, 10)
    gauche = min(((m.x0 + m.x1) / 2 for m in ms), default=0)
    while len(vs) > nb_colonnes + 1 and vs[1] < gauche:
        vs = vs[1:]
    if len(vs) < col_nom + 2:
        return [], vs
    milieu = (vs[col_nom] + vs[col_nom + 1]) / 2
    return _fusion([y for y, x0, x1 in hs if x0 - 1 <= milieu <= x1 + 1], 2), vs


def _texte(ms: list[Mot]) -> str:
    """Mots d'une cellule dans l'ordre de lecture, césures de fin de ligne recollées."""
    lignes: list[list[Mot]] = []
    for m in sorted(ms, key=lambda m: (m.y0, m.x0)):
        if lignes and abs(lignes[-1][0].y0 - m.y0) < 2:
            lignes[-1].append(m)
        else:
            lignes.append([m])
    s = ""
    for l in lignes:
        t = " ".join(m.texte for m in sorted(l, key=lambda m: m.x0))
        if re.search(r"[\da-zé]-$", s) and re.match(r"[\da-zé]", t):
            s = s[:-1] + t
        else:
            s = f"{s} {t}" if s else t
    return s


def lire(pdf: Path, premiere: int, derniere: int) -> tuple[list[Instance], Counter]:
    """Instances du tableau, des pages `premiere` à `derniere` (numérotation du PDF, à partir de 1)."""
    stats: Counter = Counter()
    toutes = mots(pdf)
    out: list[Instance] = []
    ministere = ""
    for no in range(premiere, derniere + 1):
        hs, vs = bordures(pdf, no, toutes[no - 1])
        if len(vs) != NB_COLONNES + 1 or len(hs) < 2:
            stats["page sans tableau lisible"] += 1
            continue
        cellules: dict[tuple[int, int], list[Mot]] = {}
        hors: list[Mot] = []
        for m in toutes[no - 1]:
            xc, yc = (m.x0 + m.x1) / 2, (m.y0 + m.y1) / 2
            r, c = bisect_right(hs, yc) - 1, bisect_right(vs, xc) - 1
            if 0 <= r < len(hs) - 1 and 0 <= c < NB_COLONNES:
                cellules.setdefault((r, c), []).append(m)
            else:
                hors.append(m)
        # titre de section hors tableau (« 7. Économie, finances… »), au-dessus des lignes qu'il annonce
        sections = [(min(m.y0 for m in grp), _texte(grp)) for grp in _lignes(hors)]
        debut_page = True  # jusqu'à la première ligne de données (l'en-tête répété ne compte pas)
        for r in range(len(hs) - 1):
            c = [_texte(cellules.get((r, k), [])) for k in range(NB_COLONNES)]
            if not any(c):
                continue
            for y, t in sections:
                if y < hs[r] and (s := SECTION.match(t)):
                    ministere = s.group(2).strip()
            sections = [(y, t) for y, t in sections if y >= hs[r]]
            if any(e in " ".join(c) for e in ("Texte institutif", "Coût de", "Nombre de réunions")) \
                    or c[2] in ("Nombre", "membres"):
                continue  # en-tête du tableau, répété sur certaines pages
            joint = " ".join(x for x in c if x)
            if SECTION.match(c[0]) and (s := SECTION.match(joint)) and not any(NOMBRE.match(x) for x in c[2:9]):
                ministere = s.group(2).strip()  # titre de section dans le tableau, parfois étalé sur ses colonnes
                continue
            premiere_ligne, debut_page = debut_page, False
            if not any(c[2:9]) and out and premiere_ligne:
                prec = out[-1]  # suite d'une ligne coupée par le saut de page
                if c[0][:1].isupper():
                    stats[f"nom en tête de page sans chiffres, p.{no} : {c[0][:50]}"] += 1
                prec.nom = _joindre(prec.nom, c[0])
                prec.texte = _joindre(prec.texte, c[1])
                prec.observations = _joindre(prec.observations, c[9])
                stats["ligne continuée sur la page suivante"] += 1
                continue
            vals = [None if v in ("", "-") else re.sub(r",\s+(?=\d)", ",", v) for v in c[2:9]]  # « 11, 56 »
            mal = [v for v in vals if v is not None and not NOMBRE.match(v)]
            if mal:
                stats["valeur non numérique"] += 1
            out.append(Instance(ministere=ministere, page=no, nom=c[0], texte=c[1], membres=vals[0],
                                couts=vals[1:4], reunions=vals[4:7], observations=c[9]))
            stats["instances"] += 1
    for i in out:
        i.base = base_legale(i.texte)
        i.plus_ancien = plus_ancien_texte(i.texte)
    return out, stats


def _lignes(ms: list[Mot]) -> list[list[Mot]]:
    lignes: list[list[Mot]] = []
    for m in sorted(ms, key=lambda m: (m.y0, m.x0)):
        if lignes and abs(lignes[-1][0].y0 - m.y0) < 2:
            lignes[-1].append(m)
        else:
            lignes.append([m])
    return lignes


def _joindre(a: str, b: str) -> str:
    return f"{a} {b}".strip() if b else a


# Début d'une référence dans un texte institutif. Un décret ou un arrêté en ouvre toujours une ; une loi ou une
# ordonnance seulement si elle n'est pas complément d'un autre texte (« décret pris pour l'application de la loi… »).
_DEBUT = re.compile(r"\b(?:d[ée]crets?|arr[êe]t[ée]s?|circulaires?|d[ée]lib[ée]rations?)\b"
                    r"|(?<!\bla )(?<!\bl')(?<!\bl’)\b(?:lois?|ordonnances?|articles?)\b", re.I)
_LEGISLATIF = re.compile(r"\bde la loi\b|\bde l['’]ordonnance\b|\bloi organique\b|\bL\.? ?O?\.? ?\*? ?\d"
                         r"|\bLO\.? ?\d|\bConstitution\b", re.I)
_REGLEMENTAIRE = re.compile(r"\b[RD]\.? ?\*? ?\d|\bR\*", re.I)


def base_legale(texte: str) -> str:
    """« législative » si le texte institutif cite une loi, une ordonnance ou un article législatif (L., LO.) d'un code ;
    « réglementaire » s'il ne cite que des décrets, arrêtés ou articles réglementaires (R., D.) ; sinon « indéterminée ».

    Le texte est découpé en références, chacune commençant par son type (« Loi n°… », « Décret n°… », « Articles L. … »).
    Une loi nommée dans l'intitulé d'un décret (« décret pris pour l'application de la loi… ») ne compte pas : le texte
    cité est le décret. Citer une loi ne prouve pas qu'elle crée l'instance (elle peut seulement l'autoriser) ; c'est
    l'indice que sa suppression passerait en principe par le Parlement."""
    debuts = [m.start() for m in _DEBUT.finditer(texte)]
    if not debuts or debuts[0] > 0:
        debuts = [0, *debuts]
    leg = reg = False
    for a, b in zip(debuts, [*debuts[1:], len(texte)]):
        seg = texte[a:b].strip()
        tete = seg.split(" ", 1)[0].lower()
        if tete.startswith(("loi", "ordonnance")):
            leg = True
        elif tete.startswith(("décret", "decret", "arrêté", "arrete", "circulaire", "délibération", "deliberation")):
            reg = True
        else:  # « Articles … du code … » ou fragment
            leg |= bool(_LEGISLATIF.search(seg))
            reg |= bool(_REGLEMENTAIRE.search(seg))
    return "législative" if leg else "réglementaire" if reg else "indéterminée"


_DATE = re.compile(r"\b(?:1er|\d{1,2}) (?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre"
                   r"|novembre|d[ée]cembre) ((?:1[89]|20)\d\d)\b", re.I)


def annoncees(pdf: Path) -> int | None:
    """Nombre d'instances annoncé par l'introduction du jaune (« … s'élève actuellement à 318 »)."""
    txt = " ".join(subprocess.run(["pdftotext", "-l", "3", str(pdf), "-"], capture_output=True, text=True,
                                  check=True).stdout.split())
    m = re.search(r"s['’]él[eè]ve (?:actuellement )?à (\d+)", txt)
    return int(m.group(1)) if m else None


@dataclass
class Supprimee:
    page: int
    ministere: str = ""
    nom: str = ""
    texte: str = ""
    suppression: str = ""


NB_COLONNES_SUPPR = 4  # ministère, intitulé, texte(s) institutif(s), texte ou mode de suppression


def lire_supprimees(pdf: Path, premiere: int, derniere: int) -> list[Supprimee]:
    """Liste des instances supprimées, en fin de jaune : tableau à quatre colonnes, reconnu à ses bordures.

    Le ministère n'est souvent écrit qu'une fois pour plusieurs lignes (cellule fusionnée) : une ligne sans ministère
    reprend celui de la précédente. La première ligne d'une page dont l'intitulé est vide ou commence par une minuscule
    complète la dernière ligne de la page précédente."""
    toutes = mots(pdf)
    out: list[Supprimee] = []
    for no in range(premiere, derniere + 1):
        hs, vs = bordures(pdf, no, toutes[no - 1], NB_COLONNES_SUPPR, col_nom=1)
        if len(vs) != NB_COLONNES_SUPPR + 1 or len(hs) < 2:
            continue
        cellules: dict[tuple[int, int], list[Mot]] = {}
        for m in toutes[no - 1]:
            r = bisect_right(hs, (m.y0 + m.y1) / 2) - 1
            c = bisect_right(vs, (m.x0 + m.x1) / 2) - 1
            if 0 <= r < len(hs) - 1 and 0 <= c < NB_COLONNES_SUPPR:
                cellules.setdefault((r, c), []).append(m)
        debut_page = True
        for r in range(len(hs) - 1):
            c = [_texte(cellules.get((r, k), [])) for k in range(NB_COLONNES_SUPPR)]
            if not any(c) or "Intitulé" in c[1] or c[0] == "Ministère" or "supprimées depuis" in " ".join(c):
                continue  # en-tête ou titre du tableau
            premiere_ligne, debut_page = debut_page, False
            if out and premiere_ligne and (not c[1] or not c[1][:1].isupper()):
                p = out[-1]
                p.nom, p.texte, p.suppression = _joindre(p.nom, c[1]), _joindre(p.texte, c[2]), \
                    _joindre(p.suppression, c[3])
                continue
            ministere = c[0] or (out[-1].ministere if out else "")
            out.append(Supprimee(page=no, ministere=ministere, nom=c[1], texte=c[2], suppression=c[3]))
    return out


def cle_nom(nom: str) -> str:
    """Nom réduit à ses lettres et chiffres, sans accents ni casse ni apostrophes typographiques."""
    import unicodedata
    s = unicodedata.normalize("NFD", nom.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s)


def rapprocher(anciens: list[str], nouveaux: list[str], seuil: float = 0.85) -> dict[int, tuple[int, str]]:
    """Associe chaque nouveau nom à un ancien : {indice nouveau: (indice ancien, « nom identique » | « nom proche »)}.

    D'abord les noms identiques (à la ponctuation, aux accents et à la casse près) ; puis, parmi les restants, la paire
    la plus ressemblante tant que la ressemblance (difflib) atteint `seuil`, ou que l'un des noms (25 caractères au
    moins) commence l'autre (« Comité éthique de la plateforme Parcoursup » → « … Parcoursup et Mon Master »)."""
    from difflib import SequenceMatcher
    ka, kn = [cle_nom(x) for x in anciens], [cle_nom(x) for x in nouveaux]
    out: dict[int, tuple[int, str]] = {}
    libres: dict[str, list[int]] = {}
    for i, k in enumerate(ka):
        libres.setdefault(k, []).append(i)
    for j, k in enumerate(kn):
        if libres.get(k):
            out[j] = (libres[k].pop(0), "nom identique")
    pris = {i for i, _ in out.values()}
    paires = []
    for j, b in enumerate(kn):
        if j in out or not b:
            continue
        for i, a in enumerate(ka):
            if i in pris or not a:
                continue
            court, long_ = sorted((a, b), key=len)
            prefixe = len(court) >= 25 and long_.startswith(court)
            r = SequenceMatcher(None, a, b, autojunk=False).ratio()
            if prefixe or r >= seuil:
                paires.append((1.0 if prefixe else r, j, i))
    for _, j, i in sorted(paires, reverse=True):
        if j not in out and i not in pris:
            out[j] = (i, "nom proche")
            pris.add(i)
    return out


def plus_ancien_texte(texte: str) -> int | None:
    """Année du plus ancien texte daté (« du 31 août 1945 ») cité par le texte institutif. Ce n'est pas forcément l'année
    de création : l'instance peut être plus ancienne (articles de code, non datés) ou plus récente (loi d'habilitation)."""
    ans = [int(m.group(1)) for m in _DATE.finditer(texte)]
    return min(ans) if ans else None
