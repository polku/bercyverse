"""Export de la base vers un JSON statique pour le graphe web (étapes 5-6).

Hiérarchie (celle de la loi de finances) : État -> mission -> programme -> [catégorie ->] organisme.
Les flux financiers (programme financeur -> organisme) sont des arêtes distinctes.
Les coordonnées sont calculées ici, de façon déterministe : elles sont donc stables et partageables.
"""

import colorsys
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import psycopg

from .controles import organismes_nommes
from .ensembles import TABLEAU5
from .performance import cle_indicateur, manquee
from .referentiel import key, slugify

ROOT_ID = "etat"
GAP = 3.0


_PETITS_MOTS = {"ET", "DE", "DU", "DES", "LE", "LA", "LES", "SUR", "AU", "AUX"}


def _sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def nom_categorie(titre: str, vocabulaire: dict[str, Counter] | None = None) -> str:
    """Nom court d'une catégorie du tableau 31 (titre en capitales) pour la carte : sans le préfixe commun « Impôts, taxes et
    contributions sur (les|l') », en minuscules ; les sigles (mots en capitales de 4 lettres au plus, hors petits mots) restent.
    Les capitales du document n'ont pas d'accents : chaque mot reprend la forme minuscule la plus fréquente dans les textes
    collectés (`vocabulaire` : forme sans accents -> formes rencontrées et leur nombre)."""
    s = re.sub(r"^IMP[OÔ]TS, TAXES ET CONTRIBUTIONS SUR (?:LES |L'|L’)", "", titre.strip())

    def mot(m: str) -> str:
        if len(m) <= 4 and m.isalpha() and m.isupper() and m not in _PETITS_MOTS:
            return m
        base, ponct = re.fullmatch(r"(.*?)([,.;:]?)", m.lower()).groups()  # type: ignore[union-attr]
        formes = (vocabulaire or {}).get(_sans_accents(base))
        return (formes.most_common(1)[0][0] if formes else base) + ponct

    out = " ".join(mot(m) for m in s.split())
    return out[:1].upper() + out[1:]


def vocabulaire(conn, titres: list[str]) -> dict[str, Counter]:
    """Formes minuscules, dans tout le corpus collecté, des mots de `titres` (cherchés sans tenir compte des accents)."""
    v: dict[str, Counter] = {}
    for m in {_sans_accents(m.lower()) for t in titres for m in re.findall(r"[A-Za-zÀ-ÿ']+", t) if len(m) > 4}:
        motif = "".join({"a": "[aàâä]", "e": "[eéèêë]", "i": "[iîï]", "o": "[oôö]", "u": "[uùûü]", "c": "[cç]"}.get(c, c) for c in m)
        v[m] = Counter(f for (f,) in conn.execute(
            r"select (regexp_matches(text, %s, 'g'))[1] from pages where text ~ %s limit 2000",
            (rf"\m({motif})\M", rf"\m{motif}\M")).fetchall())
    return v


def node_size(budget_meur: float | None, kind: str) -> float:
    if kind == "root":
        return 30.0
    if budget_meur is None or budget_meur <= 0:
        return 4.0
    return min(30.0, 4.0 + math.sqrt(budget_meur) / 5.5)


def _collides(x, y, r, placed) -> bool:
    return any((x - px) ** 2 + (y - py) ** 2 < (r + pr + GAP) ** 2 for px, py, pr in placed)


def pack(r_self: float, radii: list[float]) -> tuple[list[tuple[float, float]], float]:
    """Dispose des disques autour d'un disque central (spirale d'Archimède, glouton, déterministe)."""
    placed = [(0.0, 0.0, r_self)]
    pos: list[tuple[float, float]] = [(0.0, 0.0)] * len(radii)
    order = sorted(range(len(radii)), key=lambda i: (-radii[i], i))
    for i in order:
        r = radii[i]
        rho, theta = r_self + r + GAP, 0.0
        while True:
            x, y = rho * math.cos(theta), rho * math.sin(theta)
            if not _collides(x, y, r, placed):
                break
            theta += 0.22
            rho += 0.32
        placed.append((x, y, r))
        pos[i] = (x, y)
    enclosing = max([r_self] + [math.hypot(x, y) + r for (x, y), r in zip(pos, radii)]) + GAP
    return pos, enclosing


def layout(children: dict[str, list[str]], sizes: dict[str, float], root: str) -> dict[str, tuple[float, float]]:
    radius: dict[str, float] = {}
    rel: dict[str, list[tuple[str, tuple[float, float]]]] = {}

    def build(n: str) -> float:  # itératif non nécessaire : profondeur ≤ 5
        kids = children.get(n, [])
        r_self = 3.2 + sizes[n] * 0.55
        if not kids:
            radius[n] = r_self
            return r_self
        radii = [build(k) for k in kids]
        pos, enc = pack(r_self, radii)
        rel[n] = list(zip(kids, pos))
        radius[n] = enc
        return enc

    build(root)
    out: dict[str, tuple[float, float]] = {root: (0.0, 0.0)}

    def place(n: str) -> None:
        cx, cy = out[n]
        for k, (dx, dy) in rel.get(n, []):
            out[k] = (cx + dx, cy + dy)
            place(k)

    place(root)
    return out


def _palette(names: list[str]) -> dict[str, str]:
    cols = {}
    for i, n in enumerate(sorted(names)):
        h = (i * 137.508) % 360 / 360
        r, g, b = colorsys.hls_to_rgb(h, 0.64, 0.62)
        cols[n] = "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))
    return cols


def _meur(v) -> float | None:
    return None if v is None else round(float(v) / 1e6, 3)


MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def date_documents(conn: psycopg.Connection) -> dict[int, str]:
    """Date affichable de chaque document : jour de publication s'il est connu, sinon le mois imprimé
    en couverture des notes d'exécution budgétaire (« Avril 2026 », page 1). Jamais devinée."""
    res = {}
    for i, d, typ, p1 in conn.execute(
            "select d.id, d.published_at, d.doc_type, p.text from documents d "
            "left join pages p on p.document_id = d.id and p.page_no = 1"):
        if d:
            res[i] = f"{d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"
        elif typ == "NEB" and p1:
            m = re.search(r"\b(" + "|".join(MOIS) + r")\s+(20\d\d)\b", p1, re.I)
            if m:
                res[i] = f"{m.group(1).lower()} {m.group(2)}"
    return res


def export(conn: psycopg.Connection, out_path: Path) -> dict:
    progs = {r[0]: dict(code=r[0], title=r[1], mission=r[2], doc=r[3], page=r[4]) for r in conn.execute(
        "select code, title, mission, document_id, start_page from programmes")}
    orgs = {r[0]: dict(id=r[0], slug=r[1], name=r[2], sigle=r[3], kind=r[4], statut=r[5], parent=r[6],
                       mission=r[7], pcode=r[8], plabel=r[9])
            for r in conn.execute("""select id, slug, name, short_name, kind, statut, parent_id, mission,
                                     programme_code, programme_label from organismes""")}
    dates = date_documents(conn)
    docs = {r[0]: dict(title=r[1], url=r[2]) | ({"date": dates[r[0]]} if r[0] in dates else {})
            for r in conn.execute("select id, title, url from documents")}

    # code chef de file : colonne, sinon mode des faits, sinon mode des membres (catégories)
    chef_facts: dict[int, Counter] = defaultdict(Counter)
    for oid, code in conn.execute("select organisme_id, programme_code from faits_operateurs where programme_code is not null"):
        chef_facts[oid][code] += 1
    for o in orgs.values():
        if o["pcode"] is None and chef_facts[o["id"]]:
            o["pcode"] = chef_facts[o["id"]].most_common(1)[0][0]
    members: dict[int, list[dict]] = defaultdict(list)
    for o in orgs.values():
        if o["parent"]:
            members[o["parent"]].append(o)
    for o in orgs.values():
        if o["pcode"] is None and members[o["id"]]:
            c = Counter(m["pcode"] for m in members[o["id"]] if m["pcode"] is not None)
            if c:
                o["pcode"] = c.most_common(1)[0][0]

    # programmes référencés mais non documentés (ex. P124) : nœud « non documenté »
    mission_by_key = {key(p["mission"]): p["mission"] for p in progs.values() if p["mission"]}
    # Seuls les organismes rattachés DIRECTEMENT à un programme comptent : un membre d'une catégorie hérite du
    # rattachement de sa catégorie (ex. les ARS : la liste cite P124, qui n'existe plus ; le PAP les finance par P155).
    declared: dict[int, Counter] = defaultdict(Counter)
    for o in orgs.values():
        if o["parent"] is None and o["pcode"] is not None and o["pcode"] not in progs and (o["mission"] or o["plabel"]):
            declared[o["pcode"]][(o["mission"], o["plabel"])] += 1
    for o in orgs.values():
        c = o["pcode"]
        if o["parent"] is None and c is not None and c not in progs:
            m, label = declared[c].most_common(1)[0][0] if declared[c] else (None, None)
            progs[c] = dict(code=c, title=label or f"Programme {c}", doc=None, page=None, documented=False,
                            mission=mission_by_key.get(key(m), m) if m else None)
    for p in progs.values():
        p.setdefault("documented", True)

    # flux
    flows = conn.execute("""select programme_code, organisme_id, nature, ae_plf_2026, cp_plf_2026, ae_lfi_2025,
                                   cp_lfi_2025, document_id, page_no from flux_financiers""").fetchall()
    inflow: dict[int, list[dict]] = defaultdict(list)
    outflow: dict[int, list[dict]] = defaultdict(list)
    for pc, oid, nature, a26, c26, a25, c25, doc, pg in flows:
        f = dict(programme=pc, organisme=oid, nature=nature, ae26=_meur(a26), cp26=_meur(c26),
                 ae25=_meur(a25), cp25=_meur(c25), doc=doc, page=pg)
        inflow[oid].append(f)
        outflow[pc].append(f)

    credits = {r[0]: dict(ae26=_meur(r[1]), cp26=_meur(r[2]), ae25=_meur(r[3]), cp25=_meur(r[4]), doc=r[5], page=r[6])
               for r in conn.execute("""select programme_code, ae_plf_2026, cp_plf_2026, ae_lfi_2025, cp_lfi_2025,
                                               document_id, page_no from credits_programmes""")}

    ventil: dict[int, list[dict]] = defaultdict(list)
    for code, titre, lib, c25, c26, doc, page in conn.execute(
            """select programme_code, titre, libelle, cp_lfi_2025, cp_plf_2026, document_id, page_no
               from credits_programmes_titres order by programme_code, titre"""):
        ventil[code].append(dict(titre=titre, libelle=lib, cp25=_meur(c25), cp26=_meur(c26), doc=doc, page=page))

    interv: dict[int, list[dict]] = defaultdict(list)
    for code, cat, lib, c26, doc, page in conn.execute(
            """select programme_code, categorie, libelle, cp_plf_2026, document_id, page_no
               from credits_interventions order by programme_code, categorie"""):
        interv[code].append(dict(categorie=cat, libelle=lib, cp26=_meur(c26), doc=doc, page=page))

    # missions (grands ensembles)
    mission_names = sorted({p["mission"] for p in progs.values() if p["mission"]})
    colors = _palette(mission_names + ["Hors mission"])
    mid = {m: "m-" + slugify(m) for m in mission_names}
    mid[None] = "m-hors-mission"

    nodes: dict[str, dict] = {}
    children: dict[str, list[str]] = defaultdict(list)

    def add(node_id: str, **kw) -> None:
        if node_id in nodes:
            raise ValueError(f"identifiant en collision : {node_id}")
        nodes[node_id] = dict(id=node_id, **kw)

    add(ROOT_ID, name="Budget de l'État — PLF 2026", kind="root", territory=mid[None], parent=None, depth=0,
        detail=dict(synthetique=True))
    from . import descriptions as _descr

    # résumés (rédigés automatiquement) + extrait mot pour mot du PAP, contrôlés à l'import
    descr = json.loads(_descr.SORTIE.read_text(encoding="utf-8")) if _descr.SORTIE.exists() else {}
    for m in mission_names + [None]:
        if m is None and not any(p["mission"] is None for p in progs.values()) and not any(
                o["pcode"] is None and not o["parent"] for o in orgs.values()):
            continue
        add(mid[m], name=m or "Hors mission", kind="mission", territory=mid[m], parent=ROOT_ID, depth=1,
            detail=dict(description=descr.get(f"mission:{m}")))
        children[ROOT_ID].append(mid[m])
    for code in sorted(progs):
        p = progs[code]
        add(f"p{code}", name=f"P{code} · {p['title']}", kind="programme", territory=mid[p["mission"]],
            parent=mid[p["mission"]], depth=2,
            detail=dict(code=code, titre=p["title"], mission=p["mission"], documente=p["documented"],
                        source=dict(doc=p["doc"], page=p["page"]) if p["doc"] else None,
                        description=descr.get(f"p{code}")))
        children[mid[p["mission"]]].append(f"p{code}")

    slug_of = {o["id"]: o["slug"] for o in orgs.values()}
    for o in sorted(orgs.values(), key=lambda x: x["slug"]):
        if o["parent"]:
            par = slug_of[o["parent"]]
        elif o["pcode"] is not None:
            par = f"p{o['pcode']}"
        else:
            par = mid[None]
        pm = progs.get(o["pcode"], {}).get("mission") if o["pcode"] is not None else None
        o["node_parent"] = par
        o["territory"] = mid[pm]
    # profondeur : organisme sous programme = 3, sous catégorie = 4
    for o in orgs.values():
        o["depth"] = 4 if o["parent"] else 3
    for o in sorted(orgs.values(), key=lambda x: x["slug"]):
        if o["slug"] in nodes:
            raise ValueError(f"slug en collision : {o['slug']}")
        children[o["node_parent"]].append(o["slug"])

    # détails des organismes
    mission_txt = {}
    for oid, summary, doc, page in conn.execute(
            "select organisme_id, summary, document_id, page_no from missions_operateurs order by document_id, page_no"):
        mission_txt.setdefault(oid, dict(texte=summary, doc=doc, page=page))
    etpt: dict[int, dict] = defaultdict(dict)
    for oid, metric, period, value, doc, page in conn.execute(
            """select organisme_id, metric, period, value, document_id, page_no from faits_operateurs
               where metric like 'etpt%' order by document_id, page_no"""):
        e = etpt[oid].setdefault(metric.replace("etpt_", ""), dict(doc=doc, page=page))
        if (e["doc"], e["page"]) == (doc, page):
            e["lfi25" if period == "LFI 2025" else "plf26"] = int(value)

    remun: dict[int, dict] = defaultdict(lambda: dict(annees={}))
    for oid, annee, keur, doc, page in conn.execute(
            """select organisme_id, annee, montant_keur, document_id, page_no from remunerations_operateurs
               where organisme_id is not null order by annee"""):
        r = remun[oid]
        r["doc"] = doc
        r["annees"][str(annee)] = dict(keur=float(keur), page=page)

    obs: dict[int, list[dict]] = defaultdict(list)
    for oid, kind, summary, excerpt, doc, page in conn.execute(
            """select organisme_id, kind, summary, excerpt, document_id, page_no from observations_controle
               order by organisme_id, document_id, page_no, id"""):
        obs[oid].append(dict(kind=kind, summary=summary, excerpt=excerpt, doc=doc, page=page))

    tut: dict[int, list[dict]] = defaultdict(list)
    min_of: dict[int, list[str]] = defaultdict(list)  # organisme -> libellés de ministères (ordre stable, sans doublon)
    for tid, oid, tutelle, excerpt, doc, page in conn.execute(
            "select id, organisme_id, tutelle, excerpt, document_id, page_no from tutelles order by organisme_id, id"):
        mins = [r[0] for r in conn.execute("select ministere from tutelles_ministeres where tutelle_id=%s order by 1", (tid,))]
        tut[oid].append(dict(tutelle=tutelle, excerpt=excerpt, doc=doc, page=page,
                             ministeres=["min-" + slugify(m) for m in mins]))
        for m in mins:
            if m not in min_of[oid]:
                min_of[oid].append(m)

    taxes: dict[int, dict] = defaultdict(dict)
    for oid, annee, montant, doc, page in conn.execute(
            "select organisme_id, annee, montant, document_id, page_no from taxes_affectees"):
        taxes[oid][f"ta{annee % 100}"] = _meur(montant)
        taxes[oid].update(doc=doc, page=page)

    def org_budget(oid: int):
        # crédits de paiement des programmes + taxes affectées (elles ne passent pas par un programme : pas de double compte)
        v = [f["cp26"] for f in inflow.get(oid, []) if f["cp26"] is not None]
        v += [taxes[oid]["ta26"]] if taxes.get(oid, {}).get("ta26") is not None else []
        return round(sum(v), 3) if v else None

    from . import sites as _sites

    sites_wd = json.loads(_sites.CACHE.read_text(encoding="utf-8")) if _sites.CACHE.exists() else {}
    # seuls les sites testés et qui répondent sont publiés, à leur adresse finale (après redirection)
    sites_wd = {k: dict(v, url=v["verif"]["final"]) for k, v in sites_wd.items() if v and v.get("verif", {}).get("ok")}
    if _sites.MANUEL.exists():  # saisies manuelles : prioritaires sur Wikidata
        sites_wd.update({k: dict(v, qid="") for k, v in json.loads(_sites.MANUEL.read_text(encoding="utf-8")).items()})
    from . import missions_sites as _ms

    miss_sites = json.loads(_ms.SORTIE.read_text(encoding="utf-8")) if _ms.SORTIE.exists() else {}
    # organismes touchés par une correction documentée de la liste CSV (referentiel/corrections_operateurs.json)
    corrige: dict[int, dict] = {}
    f_corr = Path(__file__).resolve().parents[2] / "referentiel" / "corrections_operateurs.json"
    for c in json.loads(f_corr.read_text(encoding="utf-8"))["corrections"] if f_corr.exists() else []:
        doc = conn.execute("select id from documents where url = %s", (c["source"],)).fetchone()
        ref = dict(doc=doc[0], page=c["page"]) if doc else None
        nom = c["categorie"] if c["type"] == "rattachement" else c["nom"]
        for o in orgs.values():
            if o["name"] == nom or (c["type"] == "rattachement" and o["parent"] and orgs[o["parent"]]["name"] == nom):
                corrige[o["id"]] = ref
    for o in orgs.values():
        d = dict(site=sites_wd.get(o["slug"]),
                 mission_site=None if mission_txt.get(o["id"]) else miss_sites.get(o["slug"]), statut=o["statut"], sigle=o["sigle"], programme=o["pcode"],
                 categorie=orgs[o["parent"]]["name"] if o["parent"] else None, rattachement_corrige=corrige.get(o["id"]),
                 nb_membres=len(members.get(o["id"], [])), liste_plf=o["kind"] != "hors_liste_plf",
                 mission=mission_txt.get(o["id"]), personnel=etpt.get(o["id"]),
                 remuneration=remun.get(o["id"]), controles=obs.get(o["id"]), taxes_affectees=taxes.get(o["id"]), tutelles=tut.get(o["id"]),
                 financements=[dict(programme=f["programme"], nature=f["nature"], ae26=f["ae26"], cp26=f["cp26"],
                                    ae25=f["ae25"], cp25=f["cp25"], doc=f["doc"], page=f["page"])
                               for f in sorted(inflow.get(o["id"], []), key=lambda f: -(f["cp26"] or 0))])
        add(o["slug"], name=o["name"], kind=o["kind"], territory=o["territory"], parent=o["node_parent"],
            depth=o["depth"], budget=org_budget(o["id"]), detail=d)

    # ratio financement public / emploi : (CP des programmes + taxes affectées 2026) / ETPT PLF 2026 (sous + hors plafond).
    # Uniquement quand les deux sont documentés ; la médiane (robuste) et la moyenne sont calculées sur ces organismes.
    ratios: dict[str, float] = {}
    for sl, n in nodes.items():
        if n["kind"] not in ("operateur", "categorie", "hors_liste_plf") or not n.get("budget"):
            continue
        pers = n["detail"].get("personnel") or {}
        sp = (pers.get("sous_plafond") or {}).get("plf26")
        hp = (pers.get("hors_plafond") or {}).get("plf26")
        if sp is None:
            continue
        etpt = sp + (hp or 0)
        if etpt > 0:
            ratios[sl] = n["budget"] * 1000 / etpt  # k€ par ETPT
    vals = sorted(ratios.values())
    stats_ratio = None
    if vals:
        h = len(vals) // 2
        med = vals[h] if len(vals) % 2 else (vals[h - 1] + vals[h]) / 2
        stats_ratio = dict(n=len(vals), mediane=round(med, 1), moyenne=round(sum(vals) / len(vals), 1),
                           p25=round(vals[len(vals) // 4], 1), p75=round(vals[(3 * len(vals)) // 4], 1),
                           p90=round(vals[(9 * len(vals)) // 10], 1))
        for sl, v in ratios.items():
            pers = nodes[sl]["detail"]["personnel"]
            etpt = (pers["sous_plafond"]["plf26"]) + ((pers.get("hors_plafond") or {}).get("plf26") or 0)
            rang = sum(1 for x in vals if x < v) / len(vals)
            nodes[sl]["detail"]["ratio"] = dict(keur_par_etpt=round(v, 1), etpt=etpt, budget=nodes[sl]["budget"],
                                                 percentile=round(100 * rang), x_mediane=round(v / med, 1))

    # crédits votés (loi de finances pour 2026, état B) : affichés à côté du projet, sans changer les surfaces
    vote_prog: dict[int, dict] = {}
    vote_mission: dict[str, dict] = {}
    for mission, code, est_prog, ae, cp, doc, page in conn.execute(
            """select mission_carte, programme_code, est_programme, ae, cp, document_id, page_no
               from credits_lfi_2026"""):
        v = dict(ae=_meur(ae), cp=_meur(cp), doc=doc, page=page)
        if est_prog and code is not None:
            vote_prog[code] = v
        elif not est_prog and mission:
            vote_mission[mission] = v

    # budgets : programme = crédits de paiement 2026 du programme (récapitulation du PAP) ; mission et racine = somme
    # des programmes chiffrés. Un programme non chiffré reste sans montant (jamais estimé) et est compté à part.
    for code, p in progs.items():
        n = nodes[f"p{code}"]
        verse = round(sum((f["cp26"] or 0) for f in outflow.get(code, [])), 3) or None
        n["budget"] = credits[code]["cp26"] if code in credits else None
        n["detail"]["credits"] = credits.get(code)
        n["detail"]["vote"] = vote_prog.get(code)
        n["detail"]["verse_operateurs"] = verse
        n["detail"]["ventilation"] = ventil.get(code)
        n["detail"]["interventions"] = interv.get(code)
        n["detail"]["beneficiaires"] = [
            dict(organisme=slug_of[f["organisme"]], nature=f["nature"], cp26=f["cp26"], page=f["page"], doc=f["doc"])
            for f in sorted(outflow.get(code, []), key=lambda f: -(f["cp26"] or 0))]
    # observations de la Cour sur une mission ou un programme (notes d'exécution budgétaire)
    for mission, prog, kind, summary, excerpt, doc, page in conn.execute(
            """select mission, programme_code, kind, summary, excerpt, document_id, page_no from observations_budget
               order by document_id, page_no, id"""):
        c = dict(kind=kind, summary=summary, excerpt=excerpt, doc=doc, page=page)
        nid = f"p{prog}" if prog else mid.get(mission)
        if nid in nodes:
            nodes[nid]["detail"].setdefault("controles", []).append(c)
        # aussi sur chaque organisme nommé dans l'extrait (même règle de mention que pour les contrôles d'organismes)
        for slug in organismes_nommes(conn, excerpt, doc, page):
            cs = nodes[slug]["detail"].setdefault("controles", []) if slug in nodes else None
            if cs is not None and not any(x["doc"] == doc and x["excerpt"] == excerpt for x in cs):
                cs.append(c)
    for m in mission_names + [None]:
        if mid[m] in nodes:
            ps = [c for c, p in progs.items() if p["mission"] == m]
            nodes[mid[m]]["budget"] = round(sum(nodes[f"p{c}"].get("budget") or 0 for c in ps), 3) or None
            nodes[mid[m]]["detail"]["vote"] = vote_mission.get(m) if m else None
            nodes[mid[m]]["detail"]["couverture"] = dict(programmes=len(ps), chiffres=sum(1 for c in ps if c in credits),
                                                         ventiles=sum(1 for c in ps if c in ventil))
            agg_m: dict[int, float] = defaultdict(float)
            for c in ps:
                for v in ventil.get(c, []):
                    agg_m[v["titre"]] += v["cp26"] or 0
            nodes[mid[m]]["detail"]["ventilation_agregee"] = [dict(titre=t, cp26=round(x, 3)) for t, x in sorted(agg_m.items())] or None
            agg_i: dict[tuple, float] = defaultdict(float)
            for c in ps:
                for v in interv.get(c, []):
                    agg_i[(v["categorie"], v["libelle"])] += v["cp26"] or 0
            nodes[mid[m]]["detail"]["interventions_agregees"] = [
                dict(categorie=k[0], libelle=k[1], cp26=round(x, 3)) for k, x in sorted(agg_i.items())] or None
    nodes[ROOT_ID]["budget"] = round(sum(n.get("budget") or 0 for n in nodes.values() if n["kind"] == "mission"), 3)
    nodes[ROOT_ID]["detail"]["couverture"] = dict(programmes=len(progs), chiffres=len(credits), ventiles=len(ventil))
    agg_r: dict[int, float] = defaultdict(float)
    for lst in ventil.values():
        for v in lst:
            agg_r[v["titre"]] += v["cp26"] or 0
    nodes[ROOT_ID]["detail"]["ventilation_agregee"] = [dict(titre=t, cp26=round(x, 3)) for t, x in sorted(agg_r.items())]
    agg_ri: dict[tuple, float] = defaultdict(float)
    for lst in interv.values():
        for v in lst:
            agg_ri[(v["categorie"], v["libelle"])] += v["cp26"] or 0
    nodes[ROOT_ID]["detail"]["interventions_agregees"] = [
        dict(categorie=k[0], libelle=k[1], cp26=round(x, 3)) for k, x in sorted(agg_ri.items())]

    # grands ensembles hors budget de l'État (Sécurité sociale, collectivités) : nœuds rattachés à la racine, jamais ajoutés à son total
    ens: dict[str, list[dict]] = defaultdict(list)
    for e, sec, lib, v, an, doc, pg, ex in conn.execute(
            "select ensemble, section, libelle, valeur_meur, annee, document_id, page_no, extrait from ensemble_lignes order by 1,2,3"):
        ens[e].append(dict(section=sec, libelle=lib, meur=float(v), annee=an, doc=doc, page=pg, extrait=ex))
    ens_docs = {x["doc"] for l in ens.values() for x in l}
    for x in ens_docs:
        if x not in docs:
            r = conn.execute("select title, url from documents where id=%s", (x,)).fetchone()
            docs[x] = dict(title=r[0], url=r[1]) | ({"date": dates[x]} if x in dates else {})
    ens_terr: list[dict] = []
    flux_secu: list[dict] = []  # flux de financement vers les branches (carte de la Sécu)
    if ens.get("secu"):
        rb = next(x for x in ens["secu"] if x["section"] == "charges" and x["libelle"] == "Régimes de base")
        br = [dict(nom=b, **{k: next(x for x in ens["secu"] if x["section"] == k and x["libelle"] == b)["meur"]
                             for k in ("charges", "prestations", "produits", "resultat")})
              for b in ("Maladie", "Vieillesse", "Famille", "AT-MP", "Autonomie")]
        recu = next(x for x in ens["secu"] if x["section"] == "recu_etat")
        ond = [x for x in ens["secu"] if x["section"] == "ondam"]
        eco = [x for x in ens["secu"] if x["section"].startswith("ondam_economies")]
        ret = [dict(libelle=x["libelle"], meur=x["meur"], annee=x["annee"], doc=x["doc"], page=x["page"], extrait=x["extrait"])
               for x in ens["secu"] if x["section"] == "retraites_cor"]
        # loi votée (LFSS 2026 définitive) : totaux par branche et ONDAM, à côté du projet sur lequel repose la carte
        vt = {(x["section"][5:], x["libelle"]): x for x in ens["secu"] if x["section"] in ("vote_recettes", "vote_depenses", "vote_solde")}
        vote_de = lambda b: (dict(recettes=vt[("recettes", b)]["meur"], depenses=vt[("depenses", b)]["meur"], solde=vt[("solde", b)]["meur"],
                                  doc=vt[("solde", b)]["doc"], page=vt[("solde", b)]["page"], extrait=vt[("solde", b)]["extrait"])
                             if ("solde", b) in vt else None)
        vote = dict(branches=[dict(nom=b, **vote_de(b)) for b in ("Maladie", "Vieillesse", "Famille", "AT-MP", "Autonomie") if vote_de(b)],
                    total=vote_de("Régimes de base"),
                    ondam=[dict(libelle=x["libelle"], meur=x["meur"], doc=x["doc"], page=x["page"], extrait=x["extrait"])
                           for x in ens["secu"] if x["section"] == "vote_ondam"]) if vote_de("Régimes de base") else None
        aa = [dict(libelle=x["libelle"], meur=x["meur"], annee=x["annee"], doc=x["doc"], page=x["page"], extrait=x["extrait"])
              for x in ens["secu"] if x["section"] == "agirc_arrco"]
        add("secu", name="Sécurité sociale (régimes de base)", kind="ensemble", territory="ens-secu", parent=ROOT_ID, depth=1,
            budget=rb["meur"], detail=dict(ensemble=dict(
                branches=br, total=dict(charges=rb["meur"], produits=next(x["meur"] for x in ens["secu"] if x["section"] == "produits" and x["libelle"] == "Régimes de base"), resultat=next(x["meur"] for x in ens["secu"] if x["section"] == "resultat" and x["libelle"] == "Régimes de base"),
                                        doc=rb["doc"], page=rb["page"], extrait=rb["extrait"]),
                recu_etat=dict(meur=recu["meur"], doc=recu["doc"], page=recu["page"], extrait=recu["extrait"]),
                ondam=[dict(libelle=x["libelle"], meur=x["meur"], doc=x["doc"], page=x["page"], extrait=x["extrait"]) for x in ond] or None,
                retraites_cor=ret or None, agirc_arrco=aa or None, vote=vote,
                ondam_economies=[dict(section=x["section"], libelle=x["libelle"], meur=x["meur"], doc=x["doc"], page=x["page"], extrait=x["extrait"]) for x in eco] or None)))
        children[ROOT_ID].append("secu")
        ens_terr.append(dict(id="ens-secu", name="Sécurité sociale", color="#5fd0c0"))
        # une branche = un nœud, avec toutes les lignes du tableau 5 (colonnes avant neutralisation des transferts entre branches)
        t5 = {(x["section"][3:], x["libelle"]): x for x in ens["secu"] if x["section"].startswith("t5_")}
        for b, slug, nom, couleur in (("Maladie", "maladie", "Branche maladie", "#6aa3e8"),
                                      ("Vieillesse", "vieillesse", "Branche vieillesse", "#e0b84c"),
                                      ("Famille", "famille", "Branche famille", "#7fd1a0"),
                                      ("AT-MP", "at-mp", "Branche accidents du travail et maladies professionnelles", "#e5645a"),
                                      ("Autonomie", "autonomie", "Branche autonomie", "#c58af0")):
            if ("C", b) not in t5:
                continue
            lignes = [dict(code=code, libelle=lib, parent=par, meur=t5[(code, b)]["meur"], doc=t5[(code, b)]["doc"],
                           page=t5[(code, b)]["page"], extrait=t5[(code, b)]["extrait"]) for code, lib, par in TABLEAU5]
            add(f"secu-{slug}", name=nom, kind="branche", territory=f"ens-secu-{slug}", parent="secu", depth=2,
                budget=t5[("C", b)]["meur"], detail=dict(branche=dict(nom=b, lignes=lignes, vote=vote_de(b))))
            children["secu"].append(f"secu-{slug}")
            ens_terr.append(dict(id=f"ens-secu-{slug}", name=nom, color=couleur))
        # dette sociale : le déficit de l'année et où il s'accumule (ACOSS, CADES). Pas une île : la carte le montre en mer
        # (maelström) ; il n'entre donc pas dans `children` (que la disposition des îles parcourt), sa position est fixée plus bas.
        lig = lambda sec: [dict(libelle=x["libelle"], meur=x["meur"], annee=x["annee"], doc=x["doc"], page=x["page"], extrait=x["extrait"])
                           for x in ens["secu"] if x["section"] == sec]
        if lig("dette_acoss"):
            res = next(x for x in ens["secu"] if x["section"] == "resultat" and x["libelle"] == "Régimes de base")
            add("secu-dette-sociale", name="Dette sociale", kind="dette", territory="ens-secu", parent="secu", depth=2,
                budget=None, detail=dict(dette=dict(
                    deficit=dict(meur=res["meur"], annee=res["annee"], doc=res["doc"], page=res["page"], extrait=res["extrait"]),
                    deficit_vote=(dict(meur=vote["total"]["solde"], annee=2026, doc=vote["total"]["doc"], page=vote["total"]["page"],
                                       extrait=vote["total"]["extrait"]) if vote else None),
                    acoss=lig("dette_acoss"), acoss_2026=lig("dette_acoss_2026"), acoss_autre=lig("dette_acoss_autre"),
                    cades=lig("dette_cades"), cades_ressources=lig("dette_cades_ressources"), cades_annexe3=lig("dette_cades_annexe3"),
                    acoss_constat=lig("dette_acoss_constat"), acoss_tresorerie=lig("dette_acoss_tresorerie"), lfss=lig("dette_lfss2026"))))
        # financement (tableau 5, produits) : deux îles d'où partent des flux vers les branches. « Prélèvements affectés » :
        # cotisations, CSG, impôts et taxes ; « État » : ce que le budget de l'État verse (compensations d'exonérations,
        # transferts). Montant du flux = colonne de la branche ; montant du nœud = colonne « Régimes de base » (consolidée).
        branches_t5 = [(b, f"secu-{s}") for b, s in (("Maladie", "maladie"), ("Vieillesse", "vieillesse"), ("Famille", "famille"),
                                                      ("AT-MP", "at-mp"), ("Autonomie", "autonomie")) if f"secu-{s}" in nodes]
        for ile, nom, couleur, codes in (("prelevements", "Prélèvements affectés à la Sécurité sociale", "#d9925c",
                                          (("P1a", "cotisations"), ("P1c", "employeur"), ("P1d", "csg"), ("P1e", "contributions"),
                                           ("P1f", "fiscales"))),
                                         ("etat", "État (budget de l'État)", "#a9b3c9",
                                          (("P1b", "exonerations"), ("P2c", "transferts")))):
            if not all(("P1", b) in t5 for b, _ in branches_t5) or ("P1", "Régimes de base") not in t5:
                continue
            cap = f"secu-fin-{ile}"
            feuilles = []
            for code, slug in codes:
                lib = next(l for c, l, _ in TABLEAU5 if c == code)
                rb5 = t5[(code, "Régimes de base")]
                parts = [(b, i, t5[(code, b)]["meur"]) for b, i in branches_t5 if t5[(code, b)]["meur"]]
                rid = f"{cap}-{slug}"
                # nom affiché : le libellé imprimé, sauf « Reçus de l'Etat » qui, hors du tableau, ne dit pas ce qu'il est
                add(rid, name="Transferts reçus de l'État" if code == "P2c" else lib, kind="recette", territory=f"ens-secu-fin-{ile}", parent=cap, depth=3, budget=rb5["meur"],
                    detail=dict(recette=dict(code=code, libelle=lib, ile=ile, meur=rb5["meur"], doc=rb5["doc"], page=rb5["page"],
                                             extrait=rb5["extrait"],
                                             branches=[dict(id=i, nom=b, meur=m) for b, i, m in parts])))
                feuilles.append(rid)
                for b, i, m in parts:
                    flux_secu.append(dict(s=rid, t=i, kind="flux", amount=m, natures=[lib]))
            add(cap, name=nom, kind="ressource", territory=f"ens-secu-fin-{ile}", parent="secu", depth=2,
                budget=round(sum(nodes[f]["budget"] for f in feuilles), 3), detail=dict(ressource=dict(ile=ile)))
            children["secu"].append(cap)
            children[cap] = feuilles
            ens_terr.append(dict(id=f"ens-secu-fin-{ile}", name=nom, color=couleur))
        # subventions d'équilibre aux régimes spéciaux (tableau 17) : chaque régime est rattaché à l'action de programme dont
        # les CP 2026 du PAP valent son montant (arrondi du tableau : 0,05 M€) ; à égalité, l'action dont le libellé partage le
        # plus de mots avec celui du régime. Aucune ou plusieurs actions possibles : erreur (pas de rattachement deviné).
        rs = [x for x in ens["secu"] if x["section"] == "regimes_speciaux" and not x["libelle"].startswith("Total")]
        if rs and "secu-fin-etat" in nodes:
            mots = lambda s: {m for m in re.findall(r"\w{4,}", s.lower())}  # noqa: E731
            regimes = []
            for x in rs:
                cands = conn.execute("select programme_code, code, libelle, cp, document_id, page_no from actions_programmes "
                                     "where abs(cp / 1e6 - %s) <= 0.05", (x["meur"],)).fetchall()
                if len(cands) > 1:
                    score = {c: len(mots(c[2]) & mots(x["libelle"])) for c in cands}
                    best = max(score.values())
                    cands = [c for c in cands if score[c] == best and best > 0]
                if len(cands) != 1 or f"p{cands[0][0]}" not in nodes:
                    raise ValueError(f"tableau 17 : {x['libelle']} ({x['meur']} M€) : rattachement à une action impossible ({len(cands)})")
                pc, ac, al, cp, adoc, apage = cands[0]
                r = dict(regime=x["libelle"], meur=x["meur"], doc=x["doc"], page=x["page"], extrait=x["extrait"],
                         programme=f"p{pc}", action=ac, action_libelle=al, action_cp=round(float(cp) / 1e6, 3),
                         action_doc=adoc, action_page=apage)
                regimes.append(r)
                nodes[f"p{pc}"]["detail"].setdefault("versements_secu", []).append(r | dict(cible="secu-fin-etat"))
                docs.setdefault(adoc, dict(title=conn.execute("select title from documents where id=%s", (adoc,)).fetchone()[0],
                                            url=conn.execute("select url from documents where id=%s", (adoc,)).fetchone()[0]))
            nodes["secu-fin-etat"]["detail"]["ressource"]["regimes"] = regimes
        # impositions affectées, une par une (tableau 31) : liste dans la fiche, sans flux (affectataires = caisses et fonds,
        # pas branches ; répartition non lue)
        if "secu-fin-prelevements" in nodes:
            imp = conn.execute("select libelles, categorie, recouvrement, m2026, m2025, document_id, page_no, extrait "
                               "from impositions_affectees order by rang").fetchall()
            if imp:
                nodes["secu-fin-prelevements"]["detail"]["ressource"]["impositions"] = [
                    dict(libelles=l, categorie=c, recouvrement=r, m2026=float(a) if a is not None else None,
                         m2025=float(b) if b is not None else None, doc=d, page=p, extrait=e)
                    for l, c, r, a, b, d, p, e in imp]
                # sur la carte : un territoire par catégorie du tableau, une montagne par imposition (à la mesure de son
                # montant 2026 ; une cellule de montant commune à plusieurs impositions = un seul nœud)
                ter = nodes["secu-fin-prelevements"]["territory"]
                voc = vocabulaire(conn, list({c for _, c, *_ in imp}))
                for c in dict.fromkeys(x["categorie"] for x in nodes["secu-fin-prelevements"]["detail"]["ressource"]["impositions"]):
                    gid = f"secu-imp-{slugify(c)}"
                    ms = []
                    for k, x in enumerate(nodes["secu-fin-prelevements"]["detail"]["ressource"]["impositions"], 1):
                        if x["categorie"] != c:
                            continue
                        add(f"secu-imp-{k}", name=" ; ".join(x["libelles"]), kind="imposition", territory=ter, parent=gid, depth=4,
                            budget=x["m2026"], detail=dict(imposition=x))
                        ms.append(f"secu-imp-{k}")
                    add(gid, name=nom_categorie(c, voc), kind="groupe", territory=ter, parent="secu-fin-prelevements", depth=3,
                        budget=round(sum(nodes[m]["budget"] or 0 for m in ms), 3),
                        detail=dict(groupe=dict(source=f"Tableau 31 de l'annexe 3 du PLFSS 2026 (impositions affectées), catégorie « {c} »")))
                    children["secu-fin-prelevements"].append(gid)
                    children[gid] = ms
        # ONDAM : ses sous-objectifs (annexe 5, tableau p. 31) sur l'île de la branche qui les finance. Les deux sous-objectifs
        # médico-sociaux (établissements et services pour personnes âgées, pour personnes handicapées) sont financés par la
        # branche autonomie (annexe 5, p. 15) ; les autres par la branche maladie.
        ondam = [x for x in ens.get("secu", []) if x["section"] == "ondam" and x["libelle"] != "ONDAM total"]
        if ondam and "secu-maladie" in nodes and "secu-autonomie" in nodes:
            for br in ("maladie", "autonomie"):
                ls = [x for x in ondam if (br == "autonomie") == x["libelle"].startswith("Établissements et services pour personnes")]
                gid = f"secu-ondam-{br}"
                for x in ls:
                    sid = f"secu-ondam-{slugify(x['libelle'])}"
                    add(sid, name=x["libelle"], kind="poste", territory=nodes[f"secu-{br}"]["territory"], parent=gid, depth=4,
                        budget=x["meur"], detail=dict(poste=dict(libelle=x["libelle"], meur=x["meur"], doc=x["doc"], page=x["page"],
                                                                 extrait=x["extrait"], cadre="ONDAM 2026, sous-objectif")))
                add(gid, name="ONDAM" + (" médico-social" if br == "autonomie" else ""), kind="groupe",
                    territory=nodes[f"secu-{br}"]["territory"], parent=f"secu-{br}", depth=3,
                    budget=round(sum(x["meur"] for x in ls), 3),
                    detail=dict(groupe=dict(source="Annexe 5 du PLFSS 2026 (ONDAM), sous-objectifs 2026 ; financement par branche : p. 15",
                                            doc=ls[0]["doc"], page=15)))
                children[f"secu-{br}"] = children.get(f"secu-{br}", []) + [gid]
                children[gid] = [f"secu-ondam-{slugify(x['libelle'])}" for x in ls]
        # charges de chaque branche (tableau 5) : une montagne par ligne la plus fine non nulle sous « Charges nettes » (une ligne
        # dont aucun détail n'est non nul) ; un territoire « Charges » par branche
        par_parent = defaultdict(list)
        for code, lib, par in TABLEAU5:
            par_parent[par].append((code, lib))
        for b in [i for i in nodes if nodes[i]["kind"] == "branche"]:
            lg = {l["code"]: l for l in nodes[b]["detail"]["branche"]["lignes"]}
            feuilles: list[dict] = []

            def descendre(code: str) -> None:
                fils = [c for c, _ in par_parent[code] if lg[c]["meur"]]
                if not fils:
                    if lg[code]["meur"]:
                        feuilles.append(lg[code])
                    return
                for c in fils:
                    descendre(c)
            for c, _ in par_parent["C"]:
                descendre(c)
            gid = f"{b}-charges"
            for l in feuilles:
                add(f"{b}-{l['code'].lower()}", name=l["libelle"], kind="poste", territory=nodes[b]["territory"], parent=gid, depth=4,
                    budget=l["meur"], detail=dict(poste=dict(libelle=l["libelle"], meur=l["meur"], doc=l["doc"], page=l["page"],
                                                             extrait=l["extrait"], cadre="Charge 2026 de la branche (tableau 5)")))
            add(gid, name="Charges", kind="groupe", territory=nodes[b]["territory"], parent=b, depth=3,
                budget=round(sum(l["meur"] for l in feuilles), 3),
                detail=dict(groupe=dict(source="Tableau 5 de l'annexe 3 du PLFSS 2026 : lignes les plus fines des charges nettes "
                                               "(avant neutralisation des transferts entre branches)",
                                        doc=feuilles[0]["doc"], page=feuilles[0]["page"])))
            children[b] = children.get(b, []) + [gid]
            children[gid] = [f"{b}-{l['code'].lower()}" for l in feuilles]
        # régimes spéciaux de retraite subventionnés par l'État (tableau 17) : sur l'île vieillesse, chacun relié au programme
        # dont une action le finance (rattachement établi plus haut)
        regimes = (nodes.get("secu-fin-etat") or {}).get("detail", {}).get("ressource", {}).get("regimes") or []
        if regimes and "secu-vieillesse" in nodes:
            gid = "secu-vieillesse-regimes-speciaux"
            ids = []
            for r in regimes:
                rid = f"secu-regime-{slugify(r['regime'])}"
                add(rid, name=r["regime"], kind="poste", territory=nodes["secu-vieillesse"]["territory"], parent=gid, depth=4,
                    budget=r["meur"], detail=dict(poste=dict(libelle=r["regime"], meur=r["meur"], doc=r["doc"], page=r["page"],
                                                             extrait=r["extrait"], cadre="Subvention d'équilibre de l'État 2026 (tableau 17)", sens="recette",
                                                             programme=r["programme"], action=r["action"],
                                                             action_libelle=r["action_libelle"])))
                ids.append(rid)
            add(gid, name="Régimes spéciaux subventionnés", kind="groupe", territory=nodes["secu-vieillesse"]["territory"],
                parent="secu-vieillesse", depth=3, budget=round(sum(r["meur"] for r in regimes), 3),
                detail=dict(groupe=dict(source="Tableau 17 de l'annexe 3 du PLFSS 2026 : subventions d'équilibre de l'État aux régimes "
                                               "spéciaux de retraite (montants versés par le budget de l'État, pas les dépenses des régimes)",
                                        doc=regimes[0]["doc"], page=regimes[0]["page"])))
            children["secu-vieillesse"] = children.get("secu-vieillesse", []) + [gid]
            children[gid] = ids
        # prestations détaillées, prévision 2026 (rapport CCSS d'octobre 2025) : prestations légales de la CNAF sur l'île
        # famille ; prestations hors ONDAM sur l'île de la branche à laquelle le rapport les rattache (citation gardée)
        from .ccss import RATTACHEMENT

        for section, branche, nom, cadre in (
                ("ccss_famille", "secu-famille", "Prestations légales (CNAF)", "Prestation légale, prévision 2026 (tous régimes)"),
                ("ccss_hors_ondam_AT-MP", "secu-at-mp", "Prestations hors ONDAM", "Prestation hors ONDAM, prévision 2026"),
                ("ccss_hors_ondam_Autonomie", "secu-autonomie", "Prestations hors ONDAM", "Prestation hors ONDAM, prévision 2026")):
            ls = [x for x in ens.get("secu", []) if x["section"] == section]
            if not ls or branche not in nodes:
                continue
            gid = f"{branche}-{slugify(nom)}"
            ids = []
            for x in ls:
                pid = f"{gid}-{slugify(x['libelle'])}"
                r = RATTACHEMENT.get(x["libelle"])
                add(pid, name=x["libelle"], kind="poste", territory=nodes[branche]["territory"], parent=gid, depth=4, budget=x["meur"],
                    detail=dict(poste=dict(libelle=x["libelle"], meur=x["meur"], doc=x["doc"], page=x["page"], extrait=x["extrait"],
                                           cadre=cadre, **(dict(rattachement=dict(page=r[1], citation=r[2])) if r else {}))))
                ids.append(pid)
            tot = next((x for x in ens["secu"] if x["section"] == f"{section}_total"), None)
            source = ("Rapport à la Commission des comptes de la Sécurité sociale, octobre 2025, fiche 2.6, tableau 1 : prestations "
                      "légales financées par la CNAF, tous régimes, prévision 2026 (lignes les plus fines)"
                      if section == "ccss_famille" else
                      "Rapport à la Commission des comptes de la Sécurité sociale, octobre 2025, fiche 2.4, tableau 1 : seules les lignes "
                      "que le rapport rattache à cette branche")
            add(gid, name=nom, kind="groupe", territory=nodes[branche]["territory"], parent=branche, depth=3,
                budget=round(sum(x["meur"] for x in ls), 3),
                detail=dict(groupe=dict(source=source, doc=ls[0]["doc"], page=ls[0]["page"],
                                        **(dict(total=tot["meur"]) if tot else {}))))
            children[branche] = children.get(branche, []) + [gid]
            children[gid] = ids
    if ens.get("collectivites"):
        tr = [x for x in ens["collectivites"] if x["section"].startswith("transferts_")]
        apul = next(x for x in ens["collectivites"] if x["section"] == "depenses_apul")
        niv = []
        for code, nom in (("communes", "Communes"), ("gfp", "Groupements de communes à fiscalité propre"),
                          ("departements", "Départements"), ("regions", "Régions et collectivités territoriales uniques")):
            ls = {x["libelle"]: x for x in ens["collectivites"] if x["section"] == f"niveau_{code}"}
            if ls:
                niv.append(dict(code=code, nom=nom, annee=ls["total"]["annee"], doc=ls["total"]["doc"], page=ls["total"]["page"],
                                extrait=ls["total"]["extrait"], **{k: v["meur"] for k, v in ls.items()}))
        fon = []
        for code, nom in (("communes", "Communes de 3 500 habitants ou plus"), ("gfp", "Groupements à fiscalité propre dans le champ"),
                          ("departements", "Départements"), ("regions", "Régions et collectivités territoriales uniques")):
            ls = [x for x in ens["collectivites"] if x["section"] == f"fonction_{code}"]
            if ls:
                fon.append(dict(code=code, nom=nom, annee=ls[0]["annee"], doc=ls[0]["doc"], page=ls[0]["page"],
                                groupes=[dict(groupe=x["libelle"], meur=x["meur"], extrait=x["extrait"]) for x in ls]))
        sol = [dict(libelle=x["libelle"], meur=x["meur"], doc=x["doc"], page=x["page"], extrait=x["extrait"])
               for x in ens["collectivites"] if x["section"] == "solde_cn"]
        add("collectivites", name="Collectivités territoriales", kind="ensemble", territory="ens-collectivites", parent=ROOT_ID, depth=1,
            budget=round(sum(x["meur"] for x in tr), 3), detail=dict(ensemble=dict(
                transferts=[dict(groupe=x["section"].split("_", 1)[1], libelle=x["libelle"], meur=x["meur"], doc=x["doc"], page=x["page"], extrait=x["extrait"]) for x in tr],
                depenses_apul=dict(meur=apul["meur"], annee=apul["annee"], doc=apul["doc"], page=apul["page"], extrait=apul["extrait"]),
                niveaux=niv or None, fonctions=fon or None, soldes_cn=sol or None)))
        children[ROOT_ID].append("collectivites")
        ens_terr.append(dict(id="ens-collectivites", name="Collectivités territoriales", color="#e58ab5"))

    # mondes : la Sécurité sociale a sa propre carte (le nœud « secu » y tient le rôle de la racine) ; le reste est le monde
    # de l'État. Les coordonnées de chaque monde sont calculées à part, dans leur propre repère.
    mondes = {ROOT_ID: "etat"}
    if "secu" in nodes:
        mondes["secu"] = "secu"
    def monde_de(i: str) -> str:
        while i not in mondes:
            i = nodes[i]["parent"]
        return mondes[i]
    for i, n in nodes.items():
        n["monde"] = monde_de(i)

    # coordonnées stables
    sizes = {i: node_size(n.get("budget"), n["kind"]) for i, n in nodes.items()}
    from .carte import disposer

    kinds = {i: n["kind"] for i, n in nodes.items()}
    budgets = {i: n.get("budget") for i, n in nodes.items()}
    enf_etat = {k: [c for c in v if nodes[c]["monde"] == "etat"] for k, v in children.items()}
    xy = layout(enf_etat, sizes, ROOT_ID)  # vue graphe : disques imbriqués (coordonnées historiques)
    cxy = disposer(enf_etat, kinds, budgets, ROOT_ID)
    if "secu" in nodes:
        presqu_iles = ("secu-fin-etat",)
        xs, cs = layout(children, sizes, "secu"), disposer(children, kinds | {"secu": "root"}, budgets, "secu",
                                                       centre="secu-fin-prelevements", presqu_iles=presqu_iles)
        for p in presqu_iles:
            nodes[p]["isthme"] = "secu-fin-prelevements"  # la carte relie la presqu'île à l'île centrale par un isthme
        # vue graphe : le disque imbriqué colle les feuilles à la racine ; avec si peu de nœuds, tous de grande taille, ils se
        # chevaucheraient. On écarte (homothétie de centre la racine : les positions relatives sont conservées).
        for i, n in nodes.items():
            if n["monde"] == "secu" and i in xs:
                xy[i], cxy[i] = (xs[i][0] * 3, xs[i][1] * 3), cs[i]
        if "secu-dette-sociale" in nodes:  # vue graphe : à côté de la racine ; vue carte : posée sur le maelström par l'interface
            r = xy["secu"]
            xy["secu-dette-sociale"], cxy["secu-dette-sociale"] = (r[0] - 260, r[1] + 260), cs["secu"]
    for i, n in nodes.items():
        n["x"], n["y"] = round(xy[i][0], 2), round(xy[i][1], 2)
        n["cx"], n["cy"] = round(cxy[i][0], 2), round(cxy[i][1], 2)  # vue carte : îles
        n["size"] = round(sizes[i], 2)

    # ministères : liste annexe (hors graphe, hors hiérarchie budgétaire) : pour un ministère, les organismes dont la tutelle
    # le cite. Sert de point d'entrée / de retour pendant l'exploration.
    mins: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    for o in orgs.values():
        for m in min_of.get(o["id"], []):
            mins[m].append((o["slug"], next(t for t in tut[o["id"]] if "min-" + slugify(m) in t["ministeres"])))
    ministeres = [dict(id="min-" + slugify(m), name=m,
                       organismes=[dict(organisme=sl, tutelle=t["tutelle"], doc=t["doc"], page=t["page"])
                                   for sl, t in sorted(mins[m])]) for m in sorted(mins)]

    # arêtes
    edges = [dict(s=n["parent"], t=i, kind="hier") for i, n in nodes.items() if n["parent"]]

    agg: dict[tuple[str, str], dict] = {}
    for pc, oid, nature, a26, c26, *_ in flows:
        e = agg.setdefault((f"p{pc}", slug_of[oid]), dict(s=f"p{pc}", t=slug_of[oid], kind="flux", amount=0.0, natures=[]))
        e["amount"] = round(e["amount"] + (float(c26) / 1e6 if c26 is not None else 0.0), 3)
        e["natures"].append(nature)
    edges += list(agg.values())
    # (le flux État -> Sécurité sociale, d'un monde à l'autre, n'est plus un lien du graphe : voir la fiche « secu » ; sur la
    # carte de la Sécu, l'île « État » porte ce que le budget de l'État verse aux branches)
    edges += flux_secu
    if "collectivites" in nodes:
        edges.append(dict(s=ROOT_ID, t="collectivites", kind="flux", amount=nodes["collectivites"]["budget"], natures=["Transferts financiers élargis de l'État"]))

    used_docs = {n["detail"].get("source", {}).get("doc") for n in nodes.values() if n["detail"].get("source")}
    for n in nodes.values():
        d = n["detail"]
        for f in d.get("financements", []) + d.get("beneficiaires", []):
            used_docs.add(f.get("doc"))
        for t in d.get("tutelles") or []:
            used_docs.add(t.get("doc"))
        if d.get("taxes_affectees"):
            used_docs.add(d["taxes_affectees"].get("doc"))
        if d.get("rattachement_corrige"):
            used_docs.add(d["rattachement_corrige"]["doc"])
        if d.get("credits"):
            used_docs.add(d["credits"].get("doc"))
        if isinstance(d.get("vote"), dict):
            used_docs.add(d["vote"].get("doc"))
        if d.get("description"):
            used_docs.add(d["description"]["doc"])
        for v in d.get("ventilation") or []:
            used_docs.add(v.get("doc"))
        for x in ((d.get("ensemble") or {}).get("retraites_cor") or []) + ((d.get("ensemble") or {}).get("agirc_arrco") or []) + ((d.get("ensemble") or {}).get("niveaux") or []) + ((d.get("ensemble") or {}).get("fonctions") or []) + ((d.get("ensemble") or {}).get("soldes_cn") or []):
            used_docs.add(x.get("doc"))
        for x in (d.get("ensemble") or {}).get("transferts", []) + ((d.get("ensemble") or {}).get("ondam") or []) + [d.get("ensemble", {}).get("depenses_apul"), d.get("ensemble", {}).get("recu_etat"), d.get("ensemble", {}).get("total")]:
            if x:
                used_docs.add(x.get("doc"))
        if vo := (d.get("ensemble") or {}).get("vote"):
            used_docs.update(x["doc"] for x in vo["branches"] + vo["ondam"] + [vo["total"]])
        for k in ("mission",):
            if isinstance(d.get(k), dict):
                used_docs.add(d[k].get("doc"))
        for v in (d.get("personnel") or {}).values():
            used_docs.add(v.get("doc"))
        if d.get("remuneration"):
            used_docs.add(d["remuneration"].get("doc"))
        for c in d.get("controles") or []:
            used_docs.add(c.get("doc"))
        if dt := d.get("dette"):
            used_docs.add(dt["deficit"]["doc"])
            if dt.get("deficit_vote"):
                used_docs.add(dt["deficit_vote"]["doc"])
            used_docs.update(x["doc"] for k, v in dt.items() if isinstance(v, list) for x in v)
        for k in ("poste", "imposition", "groupe", "recette"):  # carte de la Sécu
            if isinstance(d.get(k), dict):
                used_docs.add(d[k].get("doc"))
    used_docs.discard(None)

    from . import redondances as _red

    reds = json.loads(_red.SORTIE.read_text(encoding="utf-8")) if _red.SORTIE.exists() else []
    reds = [r for r in reds if all(o in nodes for o in r["organismes"])]
    used_docs.update(r["doc"] for r in reds)

    # Actions et sous-actions : fichier à part (chargé après la carte), indexé par la recherche
    from .actions import couper

    actions: dict[str, list] = {}
    textes: dict[str, str] = {}  # texte complet des passages coupés : chargé à la demande (recherche, « Lire la suite »)
    for prog, code, lib, ae, cp, cp_t2, doc, page, desc, dpage in conn.execute(
            "select programme_code, code, libelle, ae, cp, cp_t2, document_id, page_no, description, description_page "
            "from actions_programmes order by programme_code, code"):
        if f"p{prog}" not in nodes:
            continue
        a = dict(code=code, libelle=lib, ae=_meur(ae), cp=_meur(cp), cp_t2=_meur(cp_t2), doc=doc, page=page)
        if desc:
            court, tronque = couper(desc)
            a.update(description=court, description_page=dpage, tronque=tronque)
            if tronque:
                textes[f"p{prog}#{code}"] = desc
        actions.setdefault(f"p{prog}", []).append(a)
        used_docs.add(doc)
    (out_path.parent / "actions.json").write_text(
        json.dumps(actions, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # Performance (RAP) : la fiche du programme porte le décompte des appréciations publiées ; la liste des
    # indicateurs est dans un fichier à part, chargé à l'ouverture de la fiche.
    # Chaque indicateur de la dernière année reçoit l'appréciation publiée l'année précédente pour le même indicateur
    # (même programme, mêmes libellés d'indicateur et de sous-indicateur), avec sa source. Un libellé partagé par
    # plusieurs lignes n'est pas rapproché.
    perf: dict[str, list] = {}
    derniere = conn.execute("select max(annee) from indicateurs_performance").fetchone()[0]
    prec: dict[tuple, list] = {}
    for prog, ind, ss, cible, real, att, doc, page in conn.execute(
            "select programme_code, indicateur, sous_indicateur, cible, realise, atteinte, document_id, page_no"
            " from indicateurs_performance where annee = %s", (derniere - 1 if derniere else None,)):
        prec.setdefault(cle_indicateur(prog, ind, ss), []).append(
            dict(cible=cible, realise=real, atteinte=att, doc=doc, page=page))
    for (annee, prog, obj, ind, ss, unite, sens, n2, n1, cible, real, att, cible_s, doc, page) in conn.execute(
            "select annee, programme_code, objectif, indicateur, sous_indicateur, unite, sens, realise_n2, realise_n1,"
            " cible, realise, atteinte, cible_suivante, document_id, page_no from indicateurs_performance"
            " where annee = %s order by programme_code, objectif_code, indicateur_code, sous_indicateur", (derniere,)):
        if f"p{prog}" not in nodes:
            continue
        x = dict(
            annee=annee, objectif=obj, indicateur=ind, sous_indicateur=ss or None, unite=unite, sens=sens,
            realise_n2=n2, realise_n1=n1, cible=cible, realise=real, atteinte=att, cible_suivante=cible_s,
            doc=doc, page=page)
        p = prec.get(cle_indicateur(prog, ind, ss), [])
        if len(p) == 1:
            x["precedent"] = p[0]
            used_docs.add(p[0]["doc"])
        perf.setdefault(f"p{prog}", []).append(x)
        used_docs.add(doc)
    for pid, lst in perf.items():
        nodes[pid]["detail"]["performance"] = dict(
            annee=lst[0]["annee"], n=len(lst), atteinte=dict(Counter(x["atteinte"] or "" for x in lst)),
            manquee_deux_ans=sum(manquee(x["atteinte"]) and manquee(x.get("precedent", {}).get("atteinte"))
                                 for x in lst))
    (out_path.parent / "performance.json").write_text(
        json.dumps(perf, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out_path.parent / "actions_textes.json").write_text(
        json.dumps(textes, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    data = dict(
        root=ROOT_ID,
        redondances=reds,
        territories=[dict(id=mid[m], name=m or "Hors mission", color=colors[m or "Hors mission"])
                     for m in mission_names + [None] if mid[m] in nodes] + ens_terr,
        ministeres=ministeres,
        stats_ratio=stats_ratio,
        documents={str(d): docs[d] for d in sorted(used_docs)},
        nodes=list(nodes.values()),
        edges=edges,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return dict(nodes=len(nodes), edges=len(edges), missions=len(mission_names),
                bytes=out_path.stat().st_size, flux=len(agg))
