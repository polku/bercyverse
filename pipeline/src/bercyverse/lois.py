"""Instances consultatives supprimées par une loi : rapprochement entre les articles qu'elle abroge et les textes
institutifs du jaune budgétaire.

La loi est lue dans son texte adopté (HTML du Sénat) ; les paragraphes déclarés contraires à la Constitution sont
retirés d'après la décision du Conseil constitutionnel. Dans chaque paragraphe, une phrase qui « abroge » désigne :

- des articles de code (« L'article L. 312-8 du code de l'éducation est abrogé ») ;
- une division de code (« Le titre IV du livre IV de la sixième partie du code des transports est abrogé ») : les
  articles qu'elle contient commencent par les numéros de la partie, du livre, du titre et du chapitre (L. 644…) ;
- des articles d'une loi non codifiée (« L'article 2 de la loi n° 93-20 … est abrogé »).

Une instance est rapprochée d'une abrogation quand son texte institutif cite le même article du même code, un article
de la division abrogée, ou la même loi (« article cité » si le numéro d'article y figure, « loi citée » sinon). Une
suppression écrite autrement (mots retirés d'une phrase) n'est pas détectée.
"""

import html
import re
from dataclasses import dataclass, field

ROMAINS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
ORDINAUX = {"premier": 1, "première": 1, "deuxième": 2, "troisième": 3, "quatrième": 4, "cinquième": 5,
            "sixième": 6, "septième": 7, "huitième": 8, "neuvième": 9}


def romain(s: str) -> int:
    s = s.upper()
    if s in ("IER", "ER", "1ER"):
        return 1
    n = 0
    for a, b in zip(s, s[1:] + " "):
        v = ROMAINS[a]
        n += -v if b in ROMAINS and ROMAINS[b] > v else v
    return n


def texte_html(contenu: str) -> str:
    t = re.sub(r"<(?:br|/p|/div|/li|/h\d)[^>]*>", "\n", contenu)
    t = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)[\s\S]*?</\1>", " ", t)))
    t = re.sub(r"[-]", " ", t)  # numéros d'alinéa (police à symboles)
    t = re.sub(r"[ \t\xa0 ]+", " ", t)
    return re.sub(r"\n\s*", "\n", t)


def articles(texte: str) -> dict[str, str]:
    """{« 1 » : texte de l'article 1er, …}"""
    reperes = [(m.start(), m.group(1)) for m in re.finditer(r"\n ?Article (\d+)(?: ?er)? ?\n", texte)]
    return {n: texte[a:b] for (a, n), (b, _) in zip(reperes, reperes[1:] + [(len(texte), "")])}


def paragraphes(article: str) -> list[tuple[str, str]]:
    """[(« I », texte), (« II », texte)…] ; un article sans paragraphe numéroté donne [(« », texte)]."""
    reperes = [(m.start(), m.group(1)) for m in re.finditer(r"\n ?([IVXLC]+)\. ?[–-]", article)]
    if not reperes:
        return [("", article)]
    return [(p, article[a:b]) for (a, p), (b, _) in zip(reperes, reperes[1:] + [(len(article), "")])]


def censures(decision: str) -> dict[str, set[str] | None]:
    """Dispositions contraires à la Constitution : {article : paragraphes censurés, ou None si tout l'article}."""
    m = re.search(r"Sont contraires à la Constitution les dispositions suivantes[^:]*:(.*?)\.", texte_html(decision), re.S)
    out: dict[str, set[str] | None] = {}
    if not m:
        return out
    for morceau in m.group(1).split(";"):
        morceau = morceau.strip()
        if p := re.match(r"les? paragraphes? (.+?) de l[’']article (\d+)", morceau):
            paras: set[str] = set()
            for bloc in re.split(r",| et ", p.group(1)):
                bornes = [romain(x) for x in re.findall(r"[IVXLC]+", bloc)]
                if len(bornes) == 2 and " à " in bloc:
                    paras |= {_vers_romain(i) for i in range(bornes[0], bornes[1] + 1)}
                elif bornes:
                    paras.add(_vers_romain(bornes[0]))
            out.setdefault(p.group(2), set()).update(paras)  # type: ignore[union-attr]
        elif morceau.startswith(("l’article", "l'article", "les articles")):
            for bloc in re.split(r",| et ", re.sub(r"^les? articles? ", "", morceau)):
                nums = [int(x) for x in re.findall(r"\d+", bloc)]
                for i in (range(nums[0], nums[1] + 1) if len(nums) == 2 and " à " in bloc else nums[:1]):
                    out[str(i)] = None
    return out


def _vers_romain(n: int) -> str:
    out = ""
    for v, s in ((50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out, n = out + s, n - v
    return out


@dataclass
class Abrogation:
    article: str
    paragraphe: str
    texte: str
    code: str | None = None  # « code de la défense »
    articles_code: list[str] = field(default_factory=list)  # « 4261-1 »
    prefixe: str | None = None  # division abrogée : « 644 » pour L. 644…
    loi: str | None = None  # « 93-20 »
    articles_loi: list[str] = field(default_factory=list)


CODE = re.compile(r"\b(code (?:de la |de l[’']|du |des |général de la |général des |général du |général )?[a-zéèêàç’' -]+?)"
                  r"(?= est | sont |[,;.:)]|$)", re.I)
LOI = re.compile(r"loi(?: organique)? n° ?(\d{2,4}-\d+)", re.I)


def _niveaux(s: str) -> dict[str, int]:
    """Partie, livre, titre, chapitre nommés dans une phrase (« le titre IV du livre IV de la sixième partie »)."""
    out: dict[str, int] = {}
    if m := re.search(r"(\w+) partie", s):
        if m.group(1).lower() in ORDINAUX:
            out["partie"] = ORDINAUX[m.group(1).lower()]
    for niveau in ("livre", "titre", "chapitre"):
        if re.search(rf"\b{niveau} préliminaire", s, re.I):
            out[niveau] = 0
        elif m := re.search(rf"\b{niveau} ?([IVXLC]+|I ?er)\b", s):
            out[niveau] = romain(m.group(1).replace(" ", ""))
    return out


def abrogations(texte_loi: str, censure: dict[str, set[str] | None]) -> list[Abrogation]:
    out: list[Abrogation] = []
    for num, art in articles(texte_loi).items():
        if num in censure and censure[num] is None:
            continue
        for para, txt in paragraphes(art):
            if para and para in (censure.get(num) or set()):
                continue
            tete = txt.split(":", 1)[0] if ":" in txt else ""
            # phrases : coupées aux points-virgules, aux retours à la ligne et aux points de fin de phrase (pas « L. »)
            for phrase in re.split(r"(?<=;)|\n|(?<![A-Z])\.\s(?=[A-ZÀ-Ý«])", txt):
                if not re.search(r"\babrog", phrase):
                    continue
                a = Abrogation(article=num, paragraphe=para, texte=phrase.strip())
                contexte = f"{tete} {phrase}"
                if m := CODE.search(phrase) or CODE.search(tete):
                    a.code = m.group(1).strip().lower()
                if a.code:
                    a.articles_code = re.findall(r"\bL\. ?(\d+(?:-\d+)*)", phrase)
                    if not a.articles_code:
                        n = _niveaux(contexte)
                        if "livre" in n or "titre" in n:
                            a.prefixe = "".join(str(n[k]) for k in ("partie", "livre", "titre", "chapitre") if k in n)
                if m := LOI.search(phrase) or LOI.search(tete):
                    a.loi = m.group(1)
                    if bornes := re.search(r"articles (\d+) à (\d+)", phrase):
                        a.articles_loi = [str(i) for i in range(int(bornes.group(1)), int(bornes.group(2)) + 1)]
                    else:
                        a.articles_loi = re.findall(r"article (\d+(?:-\d+)?)", phrase)
                if a.articles_code or a.prefixe or a.articles_loi:
                    out.append(a)
    return out


def etat_application(page: str) -> dict:
    """Page « Contrôle de l'application de la loi » du Sénat : état, date de mise à jour, mesures attendues."""
    t = re.sub(r"\s+", " ", texte_html(page))
    etat = re.search(r"Etat d['’]application de la loi (.+?) Dernière modification effectuée le (\d{1,2} \w+ \d{4})", t)
    reglementaires = t.split("Mesures non réglementaires")[0].split("non encore prises par le Gouvernement", 1)[-1]
    return dict(etat=etat.group(1).strip() if etat else None, mise_a_jour=etat.group(2) if etat else None,
                mesures_en_attente=len(re.findall(r"en attente de publication", reglementaires)),
                articles_en_attente=sorted(set(re.findall(r"\bArticle (\d+)\b", reglementaires)), key=int))


def _cle(s: str) -> str:
    return re.sub(r"[’']", "'", re.sub(r"\s+", " ", s.lower()))


def rapprocher_abrogations(abrs: list[Abrogation], textes: list[str]) -> dict[int, tuple[Abrogation, str]]:
    """{indice de l'instance : (abrogation, « article cité » | « loi citée »)}."""
    out: dict[int, tuple[Abrogation, str]] = {}
    for i, texte in enumerate(textes):
        t = _cle(texte)
        refs = set(re.findall(r"\bL\.? ?(\d+(?:-\d+)*)", texte))
        for a in abrs:
            if a.code and _cle(a.code) in t:
                if set(a.articles_code) & refs or (a.prefixe and any(r.startswith(a.prefixe) for r in refs)):
                    out[i] = (a, "article cité")
                    break
            if a.loi and re.search(rf"n° ?{re.escape(a.loi)}\b", texte):
                cites = set(re.findall(rf"articles? ([\d\- ,et]+?) de la loi n° ?{re.escape(a.loi)}\b", texte, re.I))
                nums = {n for c in cites for n in re.findall(r"\d+(?:-\d+)?", c)}
                if nums & set(a.articles_loi):
                    out[i] = (a, "article cité")
                    break
                if not nums:
                    out.setdefault(i, (a, "loi citée"))
    return out
