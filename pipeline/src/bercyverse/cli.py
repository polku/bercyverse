import typer

from . import db
from .ingest import DocMeta, ingest_pdf

app = typer.Typer(no_args_is_help=True, help="Pipeline documentaire Bercyverse.")


@app.command("init-db")
def init_db() -> None:
    """Crée ou met à jour le schéma de la base."""
    with db.connect() as conn:
        db.apply_schema(conn)
    typer.echo("Schéma appliqué.")


@app.command("add-pdf")
def add_pdf(
    url: str,
    title: str = typer.Option(None),
    publisher: str = typer.Option(None),
    doc_type: str = typer.Option(None),
) -> None:
    """Télécharge et indexe un PDF (page par page)."""
    with db.connect() as conn:
        doc_id = ingest_pdf(conn, DocMeta(url=url, title=title, publisher=publisher, doc_type=doc_type))
        n = conn.execute("select n_pages from documents where id = %s", (doc_id,)).fetchone()[0]
    typer.echo(f"Document {doc_id} : {n} pages.")


@app.command("add-local-pdf")
def add_local_pdf(
    path: str,
    url: str = typer.Option(..., help="URL officielle de la source (traçabilité)"),
    title: str = typer.Option(None),
    publisher: str = typer.Option(None),
    doc_type: str = typer.Option(None),
) -> None:
    """Indexe un PDF téléchargé à la main (site protégé contre les robots)."""
    from pathlib import Path

    from .ingest import ingest_local_pdf

    with db.connect() as conn:
        doc_id = ingest_local_pdf(conn, Path(path).resolve(),
                                  DocMeta(url=url, title=title, publisher=publisher, doc_type=doc_type))
        n = conn.execute("select n_pages from documents where id = %s", (doc_id,)).fetchone()[0]
    typer.echo(f"Document {doc_id} : {n} pages.")


@app.command("add-loi")
def add_loi(
    numero: str = typer.Option(..., help="« 2026-403 »"),
    titre: str = typer.Option(...),
    texte: str = typer.Option(..., help="URL du texte adopté (HTML du Sénat)"),
    decision: str = typer.Option(None, help="URL de la décision du Conseil constitutionnel"),
    application: str = typer.Option(None, help="URL de la page « Contrôle de l'application de la loi » du Sénat"),
) -> None:
    """Enregistre une loi (texte, décision du Conseil constitutionnel, suivi de son application) ; la page de suivi
    est retéléchargée à chaque appel, puisqu'elle change."""
    import json

    from .ingest import DATA_DIR, download

    with db.connect() as conn:
        for url, role, doc_type in ((texte, "texte", "LOI_TEXTE_ADOPTE"), (decision, "decision", "DECISION_CC"),
                                    (application, "application", "APPLICATION_LOI")):
            if not url:
                continue
            existe = conn.execute("select id from documents where url = %s", (url,)).fetchone()
            if existe and role != "application":
                continue
            chemin, sha = download(url)
            rel = str(chemin.relative_to(DATA_DIR))
            meta = json.dumps(dict(loi=numero, role=role))
            if existe:
                conn.execute("update documents set sha256 = %s, local_path = %s, fetched_at = now() where id = %s",
                             (sha, rel, existe[0]))
            else:
                conn.execute("insert into documents (url, title, publisher, doc_type, sha256, local_path, meta)"
                             " values (%s, %s, %s, %s, %s, %s, %s)",
                             (url, f"Loi n° {numero} {titre} - {role}", "Sénat" if role != "decision"
                              else "Conseil constitutionnel", doc_type, sha, rel, meta))
            typer.echo(f"{role} : {rel} ({sha[:8]})")


@app.command("load-operateurs")
def load_operateurs(path: str, url: str, title: str = "Jaune opérateurs de l'État") -> None:
    """Charge le CSV de la liste des opérateurs (PLF)."""
    from pathlib import Path

    from .load_operateurs import load_operateurs_csv

    with db.connect() as conn:
        doc_id, n = load_operateurs_csv(conn, Path(path).resolve(), url, title)
    typer.echo(f"Document {doc_id} : {n} lignes insérées.")


@app.command("collect-pap")
def collect_pap(year: int = 2026) -> None:
    """Collecte tous les PAP d'un PLF depuis le dossier de l'Assemblée nationale."""
    from .collect_pap import collect

    with db.connect() as conn:
        ok, failed = collect(conn, year, log=typer.echo)
    typer.echo(f"Terminé : {ok} documents OK, {failed} échecs.")


@app.command("collect-rap")
def collect_rap(annee: int = 2025) -> None:
    """Collecte les RAP d'un exercice (annexes du projet de loi de résultats, dossier de l'Assemblée nationale)."""
    from .collect_rap import collect

    with db.connect() as conn:
        ok, echecs = collect(conn, annee, log=typer.echo)
    typer.echo(f"Terminé : {ok} documents OK, {echecs} échecs.")


@app.command("load-performance")
def load_performance(path: str = "data/raw/rap2025_csv/performance-de-la-depense-rap-2025.csv",
                     annee: int = 2025) -> None:
    """Charge les indicateurs de performance des programmes (jeu de données RAP), rattachés à leur page du RAP."""
    from pathlib import Path

    from .performance import charger

    with db.connect() as conn:
        stats = charger(conn, Path(path).resolve(), annee)
    typer.echo(", ".join(f"{k} : {v}" for k, v in stats.most_common()))


@app.command("validate-extraction")
def validate_extraction(path: str, load: bool = typer.Option(False, help="Charger les faits valides")) -> None:
    """Valide mécaniquement un JSON d'extraction (et le charge si --load)."""
    from pathlib import Path

    from .extract_validate import unconfirmed_attributions, validate_file

    with db.connect() as conn:
        rep = validate_file(conn, Path(path), do_load=load)
        warnings = unconfirmed_attributions(conn, rep) + rep.warnings
    typer.echo(f"valides : {len(rep.valid_facts)} faits, {len(rep.valid_missions)} missions"
               f"{' (chargés)' if load else ''} | rejetés : {len(rep.errors)}")
    for e in rep.errors[:40]:
        typer.echo("  ✗ " + e)
    for w in warnings:
        typer.echo("  ⚠ " + w)


@app.command("resolve-credits")
def resolve_credits(load: bool = typer.Option(False, help="Insérer les faits récupérés")) -> None:
    """Récupère les lignes de crédits ambiguës par contraintes de somme (solution unique exigée)."""
    from .resolve_credits import repair_programme_codes, run

    with db.connect() as conn:
        st = run(conn, load=load)
        if load:
            from .referentiel import link_aliases

            typer.echo(f"codes programme alignés sur la ligne d'opérateur : {repair_programme_codes(conn)}")
            rep = link_aliases(conn)  # rattache les nouveaux faits à leur organisme
            orphan = conn.execute("select count(*) from faits_operateurs where organisme_id is null").fetchone()[0]
            typer.echo(f"faits sans organisme après rattachement : {orphan} (non rapprochées : {len(rep.unmatched)})")
    typer.echo(f"tableaux : {st.tables} | diagnostics : {st.diag}")
    typer.echo(f"lignes levées grâce au jaune : {st.jaune}")
    typer.echo(f"lignes résolues : {st.lines_solved} | cohérentes avec les faits déjà chargés : {st.consistent}")
    typer.echo(f"CONFLITS avec des faits chargés : {len(st.conflicts)}")
    for c in st.conflicts[:15]:
        typer.echo(f"  ✗ doc{c[0]} p.{c[1]} {c[2][:50]} : {c[3]}")
    typer.echo(f"faits nouveaux : {len(st.new_facts)}{' (chargés)' if load and not st.conflicts else ' (non chargés)'}")


@app.command("build-referentiel")
def build_referentiel() -> None:
    """Construit le référentiel des organismes et rapproche les noms des documents."""
    from pathlib import Path

    from .referentiel import build_organismes, link_aliases, load_manual_aliases

    import json

    ref = Path(__file__).resolve().parents[2] / "referentiel"
    manual = ref / "alias_manuels.csv"
    corrections = json.loads((ref / "corrections_operateurs.json").read_text(encoding="utf-8"))["corrections"]
    with db.connect() as conn:
        n = build_organismes(conn, corrections)
        typer.echo(f"corrections de la liste appliquées : {len(corrections)}")
        nm, errs = load_manual_aliases(conn, manual)
        typer.echo(f"alias manuels chargés : {nm}" + (f" | ERREURS : {errs}" if errs else ""))
        rep = link_aliases(conn)
    typer.echo(f"organismes (liste PLF) : {n} | graphies rapprochées : {sum(rep.by_method.values())} {rep.by_method}")
    typer.echo(f"à relire (confiance < 0.9) : {len(rep.review)}")
    for r in rep.review:
        typer.echo(f"  ? {r[0][:55]!r} -> {r[1][:55]!r} [{r[2]} {r[3]}]")
    typer.echo(f"non rapprochées : {len(rep.unmatched)} (organismes « hors liste PLF » créés : {rep.created})")
    for u in rep.unmatched:
        typer.echo(f"  ✗ {u}")


@app.command("build-relations")
def build_relations() -> None:
    """Étape 4 : programmes financeurs et flux programme -> organisme, avec réconciliation des totaux."""
    from .relations import build_flows, build_programmes, reconcile

    with db.connect() as conn:
        db.apply_schema(conn)
        npr = build_programmes(conn)
        res = build_flows(conn)
        reconcile(conn, res)
    typer.echo(f"programmes : {npr} | flux : {res.flows} | sans programme financeur : {len(res.skipped_no_funder)}"
               f" | collisions : {len(res.collisions)}")
    typer.echo(f"réconciliation avec les lignes « Total » : {res.recon_ok} tableaux exacts, "
               f"{len(res.recon_partial)} partiels, {len(res.recon_bad)} INCOHÉRENTS")
    for t in res.recon_bad:
        typer.echo(f"  ✗ {t}")
    for t in res.recon_partial[:12]:
        typer.echo(f"  ~ partiel {t}")
    for c in res.collisions[:10]:
        typer.echo(f"  ! collision {c}")
    for c in res.skipped_no_funder[:10]:
        typer.echo(f"  ? sans financeur {c}")


@app.command("load-credits-programmes")
def load_credits_programmes() -> None:
    """Totaux AE/CP par programme (récapitulation des PAP), lecture stricte confirmée par la variation imprimée."""
    from . import credits_programmes as cp

    with db.connect() as conn:
        lignes, refus = cp.extraire(conn)
        n = cp.charger(conn, lignes)
        total = conn.execute("select count(*) from programmes").fetchone()[0]
    typer.echo(f"{n}/{total} programmes chargés ; {len(refus)} lignes ambiguës laissées de côté, "
               f"{total - n - len(refus)} programmes introuvables")
    for c, (d, pg, t) in sorted(refus.items()):
        typer.echo(f"  ? P{c} (doc {d} p.{pg}) : {t}")


@app.command("collect-controles-organismes")
def collect_controles_organismes(liste: str = "referentiel/controles_organismes.json") -> None:
    """Ingère les rapports de la Cour des comptes consacrés à un organisme (liste relue à la main)."""
    from pathlib import Path

    from .collect_controles import collect_organismes

    with db.connect() as conn:
        typer.echo(str(collect_organismes(conn, Path(liste))))


@app.command("prepare-tutelles")
def prepare_tutelles(out: str = "data/tutelles_candidats.json") -> None:
    """Fenêtres de texte où une tutelle est mentionnée à propos d'un organisme (à lire par un agent, puis valider)."""
    from pathlib import Path

    from . import tutelles

    with db.connect() as conn:
        typer.echo(str(tutelles.prepare(conn, Path(out))))


@app.command("validate-tutelles")
def validate_tutelles(path: str = "data/tutelles/tutelles.json", load: bool = typer.Option(False)) -> None:
    """Valide (et charge avec --load) les tutelles extraites."""
    import json
    from pathlib import Path

    from . import tutelles

    with db.connect() as conn:
        ok, err = tutelles.validate(conn, json.loads(Path(path).read_text(encoding="utf-8")))
        typer.echo(f"valides : {len(ok)} | rejetées : {len(err)}")
        for e in err[:40]:
            typer.echo(f"  ✗ {e}")
        if load:
            if err:
                typer.echo("des rejets subsistent : rien n'est chargé")
                raise typer.Exit(1)
            typer.echo(f"chargées : {tutelles.load(conn, ok)}")


@app.command("build-ministeres")
def build_ministeres() -> None:
    """Ramène les libellés de tutelle à des ministères par domaine (referentiel/ministeres.csv)."""
    from . import ministeres

    with db.connect() as conn:
        res = ministeres.build(conn)
    typer.echo(str(res))
    if not res["ok"]:
        raise typer.Exit(1)


@app.command("load-ventilation")
def load_ventilation() -> None:
    """Ventilation des crédits par titre (personnel, fonctionnement…) ; complète aussi les totaux de programmes manquants."""
    from . import ventilation as vt

    with db.connect() as conn:
        titres, refus, nouveaux = vt.extraire(conn)
        n = vt.charger(conn, titres, nouveaux)
        total = conn.execute("select count(*) from programmes").fetchone()[0]
        chiffres = conn.execute("select count(*) from credits_programmes").fetchone()[0]
        flux_trop = conn.execute("""select c.programme_code from credits_programmes c join flux_financiers f
            on f.programme_code=c.programme_code group by 1, c.cp_plf_2026 having sum(f.cp_plf_2026) > c.cp_plf_2026""").fetchall()
    typer.echo(f"{n} lignes de titres ({len({t.code for t in titres})} programmes) ; {len(nouveaux)} totaux de programmes "
               f"ajoutés (méthode titres) ; {chiffres}/{total} programmes chiffrés ; flux > total : {flux_trop}")
    for c, why in sorted(refus.items()):
        typer.echo(f"  ? P{c} : {why}")


@app.command("load-interventions")
def load_interventions() -> None:
    """Destination des dépenses d'intervention (ménages, entreprises, collectivités…) par programme, validée par le titre 6."""
    from . import interventions as iv

    with db.connect() as conn:
        cats, refus = iv.extraire(conn)
        n = iv.charger(conn, cats)
    typer.echo(f"{n} lignes ({len({c.code for c in cats})} programmes) ; {len(refus)} programmes écartés")
    for c, why in sorted(refus.items()):
        typer.echo(f"  ? P{c} : {why}")


@app.command("load-actions")
def load_actions() -> None:
    """Actions et sous-actions des programmes : montants (tableau de synthèse) et texte de présentation."""
    from . import actions as ac

    with db.connect() as conn:
        lst, refus = ac.extraire(conn)
        n = ac.charger(conn, lst)
    sans = sum(1 for a in lst if not a.description)
    typer.echo(f"{n} actions et sous-actions ({len({a.programme for a in lst})} programmes, {sans} sans texte) ; "
               f"{len(refus)} programmes écartés")
    for c, why in sorted(refus.items()):
        typer.echo(f"  ? P{c} : {why}")


@app.command("load-ensembles")
def load_ensembles() -> None:
    """Sécurité sociale (PLFSS 2026) et collectivités (rapport finances locales) : lignes validées par leurs sommes."""
    from . import ensembles as en

    with db.connect() as conn:
        lignes, docs = en.charger(conn)
    typer.echo(f"{len(lignes)} lignes ; documents {docs}")


@app.command("load-lfi2026")
def load_lfi2026() -> None:
    """Crédits votés par la loi de finances pour 2026 (état B), validés par les totaux des missions et le total."""
    from . import lfi2026
    from .ingest import DATA_DIR

    with db.connect() as conn:
        n, k = lfi2026.charger(conn, DATA_DIR)
    typer.echo(f"{n} lignes des états B, C et D ; {k} programmes rapprochés")


@app.command("load-taxes-affectees")
def load_taxes_affectees() -> None:
    """Taxes affectées 2025/2026 des opérateurs (jaune p. 66), validées par le « Total général »."""
    from . import taxes_affectees as ta

    with db.connect() as conn:
        (doc,) = conn.execute("select id from documents where doc_type='JAUNE'").fetchone()
        typer.echo(str(ta.load(conn, doc)))


@app.command("fetch-sites")
def fetch_sites(limite: int = typer.Option(0, help="N'interroger que les N premiers organismes (essai)")) -> None:
    """Cherche le site officiel de chaque opérateur dans Wikidata (appariement strict par nom, mis en cache)."""
    from . import sites

    with db.connect() as conn:
        noms = {slug: name for slug, name in conn.execute("select slug, name from organismes where kind = 'operateur' order by id")}
    cache = sites.construire(noms, limite or None)
    trouves = sum(1 for v in cache.values() if v)
    typer.echo(f"{trouves} sites trouvés sur {len(cache)} organismes interrogés.")


@app.command("check-sites")
def check_sites() -> None:
    """Teste chaque site trouvé et écarte ceux qui ne répondent pas."""
    from . import sites

    res = sites.verifier_liens()
    ok = sum(1 for v in res.values() if v and v.get("verif", {}).get("ok"))
    trouves = sum(1 for v in res.values() if v)
    typer.echo(f"{ok} liens valides sur {trouves} sites trouvés ({len(res)} organismes).")


@app.command("import-sites")
def import_sites(fichier: str) -> None:
    """Importe les sites saisis à la main dans `sites_a_completer.csv` (colonne site_officiel_a_completer)."""
    from . import sites

    n, refus = sites.importer_csv(fichier)
    typer.echo(f"{n} liens manuels enregistrés.")
    for r in refus:
        typer.echo(f"  refusé : {r}")


@app.command("export-graph")
def export_graph(out: str = "../web/public/data/graph.json") -> None:
    """Exporte la base vers le JSON statique du graphe web (hiérarchie, flux, coordonnées stables)."""
    from pathlib import Path

    from .export_graph import export

    with db.connect() as conn:
        info = export(conn, Path(out))
    typer.echo(f"exporté : {info}")


@app.command("export-instances")
def export_instances(out: str = "../web/public/data/instances.json") -> None:
    """Exporte les commissions et instances consultatives du jaune budgétaire (page instances.html)."""
    import json
    from dataclasses import asdict
    from pathlib import Path

    import re

    from .ingest import DATA_DIR
    from .instances import annoncees, lire, lire_supprimees, rapprocher

    with db.connect() as conn:
        rows = conn.execute("select id, url, title, local_path, n_pages from documents"
                            " where doc_type = 'JAUNE_COMMISSIONS'"
                            " order by substring(title from 'PLF (\\d{4})')").fetchall()
    if not rows:
        raise typer.Exit("Jaune des commissions absent : faites d'abord add-pdf.")

    def k_euros(v: str | None) -> float:
        return float(v.replace(" ", "").replace(",", ".")) if v else 0.0

    jaunes = []
    for doc, url, titre, chemin, n_pages in rows:
        pdf = DATA_DIR / chemin
        # tableau principal à partir de la page 4 ; le tableau des instances supprimées (4 colonnes) est lu à part
        instances, stats = lire(pdf, 4, n_pages)
        jaunes.append(dict(plf=int(re.search(r"PLF (\d{4})", titre).group(1)), doc=dict(id=doc, url=url, titre=titre),
                           annoncees=annoncees(pdf), instances=instances, supprimees=lire_supprimees(pdf, 4, n_pages)))
        typer.echo(f"PLF {jaunes[-1]['plf']} : " + ", ".join(f"{k} : {v}" for k, v in stats.most_common()))
    liens = [None] + [rapprocher([x.nom for x in a["instances"]], [x.nom for x in b["instances"]])
                      for a, b in zip(jaunes, jaunes[1:])]

    evolution = []
    for k, j in enumerate(jaunes):
        e = dict(plf=j["plf"], doc=j["doc"], annoncees=j["annoncees"], lues=len(j["instances"]),
                 annee_cout=j["plf"] - 2, cout_total=round(sum(k_euros(x.couts[2]) for x in j["instances"]), 2),
                 supprimees_listees=[asdict(s) for s in j["supprimees"]])
        if k:
            prec, m = jaunes[k - 1], liens[k]
            pris = {i for i, _ in m.values()}
            e["nouvelles"] = [dict(nom=x.nom, page=x.page, ministere=x.ministere)
                              for n, x in enumerate(j["instances"]) if n not in m]
            e["renommees"] = [dict(avant=prec["instances"][i].nom, apres=j["instances"][n].nom,
                                   page=j["instances"][n].page) for n, (i, mode) in m.items() if mode == "nom proche"]
            disparues = [x for i, x in enumerate(prec["instances"]) if i not in pris]
            # suppression mentionnée dans ce jaune ou un suivant (la liste paraît parfois un an plus tard)
            listees = [(jj, s) for jj in jaunes[k:] for s in jj["supprimees"]]
            ms = rapprocher([s.nom for _, s in listees], [x.nom for x in disparues])
            e["disparues"] = [dict(nom=x.nom, page=x.page, ministere=x.ministere,
                                   suppression=(dict(plf=listees[ms[n][0]][0]["plf"],
                                                     doc=listees[ms[n][0]][0]["doc"]["url"],
                                                     page=listees[ms[n][0]][1].page,
                                                     mode=listees[ms[n][0]][1].suppression) if n in ms else None))
                              for n, x in enumerate(disparues)]
        evolution.append(e)

    dernier = jaunes[-1]
    sortie = []
    for n, x in enumerate(dernier["instances"]):
        d = asdict(x)
        d["historique"] = []
        cur = n
        for k in range(len(jaunes) - 1, 0, -1):
            if cur not in liens[k]:
                break
            cur, mode = liens[k][cur]
            a = jaunes[k - 1]["instances"][cur]
            d["historique"].append(dict(plf=jaunes[k - 1]["plf"], doc=jaunes[k - 1]["doc"]["url"], page=a.page,
                                        nom=a.nom, membres=a.membres, couts=a.couts, reunions=a.reunions,
                                        rapprochement=mode))
        sortie.append(d)
    # instances supprimées par une loi enregistrée (add-loi) : articles abrogés rapprochés des textes institutifs
    from .lois import abrogations, censures, etat_application, rapprocher_abrogations, texte_html

    with db.connect() as conn:
        docs = conn.execute("select meta->>'loi', meta->>'role', url, title, local_path from documents"
                            " where meta ? 'loi' order by meta->>'loi'").fetchall()
    lois: dict[str, dict] = {}
    for numero, role, url, titre, chemin in docs:
        lois.setdefault(numero, dict(numero=numero))[role] = dict(url=url, titre=titre,
                                                                  contenu=(DATA_DIR / chemin).read_text())
    sortie_lois = []
    for numero, l in lois.items():
        if "texte" not in l:
            continue
        abrs = abrogations(texte_html(l["texte"]["contenu"]), censures(l["decision"]["contenu"]) if "decision" in l else {})
        for n, (a, mode) in rapprocher_abrogations(abrs, [x["texte"] for x in sortie]).items():
            sortie[n]["supprimee_par"] = dict(loi=numero, article=a.article, paragraphe=a.paragraphe, texte=a.texte,
                                              objet=a.code or (f"loi n° {a.loi}" if a.loi else ""),
                                              rapprochement=mode, url=l["texte"]["url"])
        e = dict(numero=numero, titre=re.sub(r"^Loi n° \S+ | - texte$", "", l["texte"]["titre"]),
                 texte=l["texte"]["url"], decision=l.get("decision", {}).get("url"),
                 application=l.get("application", {}).get("url"))
        if "application" in l:
            e |= etat_application(l["application"]["contenu"])
        sortie_lois.append(e)
        typer.echo(f"Loi {numero} : {len(abrs)} abrogations, "
                   f"{sum(1 for x in sortie if x.get('supprimee_par', {}).get('loi') == numero)} instances rapprochées")

    Path(out).write_text(json.dumps(dict(document=dernier["doc"], instances=sortie, evolution=evolution, lois=sortie_lois),
                                    ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


@app.command("load-remunerations")
def load_remunerations() -> None:
    """Charge les rémunérations (somme des dix plus élevées) depuis le jaune des opérateurs."""
    from .remunerations import load

    with db.connect() as conn:
        db.apply_schema(conn)
        doc = conn.execute("select id from documents where doc_type='JAUNE'").fetchone()
        if not doc:
            raise typer.Exit("Jaune absent : faites d'abord add-local-pdf.")
        st = load(conn, doc[0])
    typer.echo(f"opérateurs : {st['records']} | valeurs : {st['values']} | insérées : {st['inserted']}")
    typer.echo(f"noms NON reconnus : {len(st['unresolved'])}")
    for page, u in st["unresolved"][:40]:
        typer.echo(f"  ? p.{page} : …{u}")


@app.command("check-jaune")
def check_jaune() -> None:
    """Recoupe flux_financiers avec le financement 2025/2026 du jaune (p. 48-65, k€). Aucune écriture."""
    from .jaune_check import check

    with db.connect() as conn:
        doc = conn.execute("select id from documents where doc_type='JAUNE'").fetchone()
        res, _ = check(conn, doc[0])
    typer.echo(f"lignes du jaune : {res.rows} | CONFIRMÉES : {res.confirmed} | divergentes : {len(res.divergent)} | "
               f"absentes chez nous : {len(res.missing_ours)} | organisme inconnu : {len(res.unknown_org)} | "
               f"illisibles : {res.no_candidates}")
    for d in res.divergent[:25]:
        typer.echo(f"  ≠ p.{d[0]} {d[1][:40]} | {d[2]} | P{d[3]} | nous (k€) {d[4]} | jaune …{d[5]}")
    for m in res.missing_ours[:30]:
        typer.echo(f"  ∅ p.{m[0]} {m[1][:42]} | {m[2]} | financeurs P{m[3]}")
    for u in res.unknown_org[:20]:
        typer.echo(f"  ? p.{u[0]} {u[1][:70]}")


@app.command("collect-controles")
def collect_controles() -> None:
    """Collecte les notes de la Cour des comptes et les synthèses des rapports spéciaux du Sénat (PLF 2026)."""
    from .collect_controles import collect

    with db.connect() as conn:
        st = collect(conn, log=typer.echo)
    typer.echo(f"Cour des comptes : {st['NEB'][0]} OK / {st['NEB'][1]} échecs | Sénat : {st['SENAT'][0]} OK / {st['SENAT'][1]} échecs")


@app.command("prepare-controles")
def prepare_controles(out: str = "data/controles_candidats") -> None:
    """Écrit, par document, les pages candidates à l'extraction d'observations de contrôle."""
    from pathlib import Path

    from .controles import prepare

    with db.connect() as conn:
        res = prepare(conn, Path(out))
    typer.echo(f"{len(res)} documents, {sum(res.values())} pages candidates -> {out}/")


@app.command("validate-controles")
def validate_controles(path: str, load: bool = typer.Option(False, help="Charger les observations valides")) -> None:
    """Valide mécaniquement un JSON d'observations (et le charge si --load)."""
    import json as _json
    from pathlib import Path

    from .controles import load as _load
    from .controles import validate

    with db.connect() as conn:
        rep = validate(conn, _json.loads(Path(path).read_text(encoding="utf-8")))
        n = _load(conn, rep) if load else 0
    typer.echo(f"valides : {len(rep.valid)}{f' (chargées : {n})' if load else ''} | rejetées : {len(rep.errors)}")
    for e in rep.errors[:30]:
        typer.echo("  ✗ " + e)


@app.command("load-controles")
def load_controles() -> None:
    """Valide tous les fichiers d'observations, applique la relecture manuelle et charge en base."""
    from pathlib import Path

    from .controles import load_all

    root = Path(__file__).resolve().parents[2]
    with db.connect() as conn:
        db.apply_schema(conn)
        st = load_all(conn, root / "data" / "controles", root / "referentiel" / "controles_revue.json")
    typer.echo(f"fichiers : {st['fichiers']} | valides : {st['valides']} | exclues (relecture) : {st['exclues']} | "
               f"corrigées : {st['corrigees']} | chargées : {st['chargees']}")
    if st["rejetees"]:
        typer.echo(f"REJETÉES : {len(st['rejetees'])} (rien n'a été chargé)")
        for e in st["rejetees"][:20]:
            typer.echo("  ✗ " + e)
    if st["regles_inutilisees"]:
        typer.echo(f"règles de relecture sans effet : {st['regles_inutilisees']}")


@app.command("prepare-controles-budget")
def prepare_controles_budget(out: str = "data/controles_budget_candidats") -> None:
    """Écrit, par note d'exécution budgétaire, les pages de synthèse et de recommandations à lire."""
    from pathlib import Path

    from .controles_budget import prepare

    with db.connect() as conn:
        typer.echo(prepare(conn, Path(out)))


@app.command("validate-controles-budget")
def validate_controles_budget(path: str) -> None:
    """Valide un fichier d'observations sur missions et programmes, sans rien charger."""
    import json as _json
    from pathlib import Path

    from .controles_budget import validate

    with db.connect() as conn:
        ok, err = validate(conn, _json.loads(Path(path).read_text(encoding="utf-8")))
    typer.echo(f"valides : {len(ok)} | rejetées : {len(err)}")
    for e in err:
        typer.echo("  ✗ " + e)


@app.command("load-controles-budget")
def load_controles_budget(dossier: str = "data/controles_budget") -> None:
    """Valide les observations sur missions et programmes (mot pour mot) et les charge si aucune n'est rejetée."""
    from pathlib import Path

    from .controles_budget import load_all

    with db.connect() as conn:
        st = load_all(conn, Path(dossier))
    typer.echo(f"fichiers : {st['fichiers']} | valides : {st['valides']} | chargées : {st['chargees']}")
    for e in st["rejetees"][:30]:
        typer.echo("  ✗ " + e)


@app.command("stats")
def stats() -> None:
    """Résumé du corpus."""
    with db.connect() as conn:
        for label, q in [
            ("documents", "select count(*) from documents"),
            ("pages", "select count(*) from pages"),
            ("extraits", "select count(*) from chunks"),
            ("opérateurs (lignes)", "select count(*) from operateurs_plf"),
        ]:
            typer.echo(f"{label}: {conn.execute(q).fetchone()[0]}")


if __name__ == "__main__":
    app()


@app.command("import-missions")
def import_missions() -> None:
    """Contrôle (mot pour mot dans la page) puis enregistre les descriptions de mission issues des sites."""
    from . import missions_sites as m

    brut = m.DATA_DIR / "raw"
    m.importer(brut / "passe1_retenues.json", sorted(brut.glob("sortie_lecture_*.json")))


@app.command("import-redondances")
def import_redondances() -> None:
    """Contrôle puis enregistre les redondances entre organismes lues dans les rapports."""
    from . import db, redondances

    with db.connect() as conn:
        n, refus = redondances.importer(conn, sorted((redondances.DATA_DIR / "raw").glob("sortie_redondances_*.json")))
    typer.echo(f"{n} redondances validées.")
    for r in refus:
        typer.echo(f"  refusée : {r}")


@app.command("veille-controles")
def veille_controles(simulation: bool = typer.Option(False, help="Lister sans télécharger")) -> None:
    """Repère et ingère les nouveaux rapports de contrôle (ccomptes.fr, senat.fr), puis liste ceux à extraire."""
    from . import veille

    with db.connect() as conn:
        res = veille.veille(conn, simulation=simulation, log=typer.echo)
    if res["ingeres"]:
        typer.echo(f"À extraire (documents {res['ingeres']}) : uv run bercyverse prepare-controles, puis lecture par sous-agents, "
                   "validate-controles --load, export-graph.")


@app.command("prepare-descriptions")
def prepare_descriptions() -> None:
    """Écrit les lots de pages des PAP à résumer (missions et programmes) dans data/descriptions_lots/."""
    from . import db, descriptions

    with db.connect() as conn:
        n = descriptions.preparer(conn)
    typer.echo(f"{n} missions et programmes à décrire, dans {descriptions.LOTS}")


@app.command("import-descriptions")
def import_descriptions() -> None:
    """Contrôle (extrait mot pour mot dans la page citée) puis enregistre les descriptions."""
    from . import db, descriptions

    with db.connect() as conn:
        ok, refus = descriptions.importer(conn, list((descriptions.DATA_DIR / "raw").glob("sortie_descriptions_*.json")))
    typer.echo(f"{len(ok)} descriptions retenues, {len(refus)} refusées")
    for r in refus:
        typer.echo(f"  refusée : {r}")
