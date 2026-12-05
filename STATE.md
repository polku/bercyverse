# Bercyverse — état du projet (2026-11-29)

Site interactif pour la présidentielle 2027 : explorer l'appareil public français (organismes, tutelles, flux financiers) sous forme de graphe, avec brouillard de guerre, fiches sourcées et partage. Orientation éditoriale critique, mais **chaque donnée est traçable (document + page), jamais inventée, jamais comptée deux fois**.

## Environnement et consignes

- Dossier : `/home/jmaurice/ai_projects/bercyverse/`. Dépôt public `polku/bercyverse`, site https://polku.github.io/bercyverse/ (GitHub Pages par Actions : un push sur `main` redéploie).
- **Git** : l'utilisateur veut que je commite sans demander, un commit propre par sujet ; **je ne pousse que sur demande explicite** (le push publie et redéploie le site) ; trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` conservé, **jamais** de ligne `Claude-Session`.
- **Téléchargements** : permission explicite à chaque fois (nom, source, taille), SAUF autorisation permanente pour `ccomptes.fr` et `senat.fr` uniquement (compte rendu après coup ; ne pas étendre à IGF, IGAS, Assemblée sans nouvel accord).
- Pas d'écriture inclusive ; glossaire de l'interface complété au fil de l'eau.
- Réponses en français. **Plugin `superpowers` désactivé ici** (`.claude/settings.json`), à la demande de l'utilisateur : ne pas invoquer ses skills.
- PostgreSQL local, **cluster 17, port 5433**, base `bercyverse`, pgvector 0.8.7, rôle `jmaurice`. Base créée depuis `template0` (collation `C.UTF-8`) : `template1` a un décalage de collation.
- Un hook bloque `curl`/`wget` : utiliser Python (`httpx`) via `uv run`.
- `budget.gouv.fr` est protégé par un contrôle anti-robot (Incapsula) : **ne pas le contourner**. Le jaune des opérateurs a été téléchargé à la main par l'utilisateur.
- Contrôle visuel : Playwright headless (chromium en cache `~/.cache/ms-playwright`), scripts dans le scratchpad `.../scratchpad/shot/` (`shot2.mjs`, `shot3.mjs`). L'extension Chrome n'était pas connectée.
- Serveur de dev web : `cd web && npm run dev` (port 5173).
- Mémoire du projet : `~/.claude/projects/-home-jmaurice-ai-projects-bercyverse/memory/bercyverse-poc.md` (à jour).

## Architecture

```
bercyverse/
├── web/                 React + TS + Vite, Sigma v4 + Graphology (2D), three.js (FPS 3D)
│   ├── public/data/graph.json   données réelles exportées (généré, ~650 ko)
│   └── src/ App.tsx, Panel.tsx (fiche), Fps3D.tsx, graph.ts, dataset.ts
└── pipeline/            Python 3.14, uv, psycopg, pypdf, typer
    ├── src/bercyverse/  cli.py + modules (voir commandes)
    ├── referentiel/     alias_manuels.csv, controles_revue.json (relectures manuelles versionnées)
    ├── data/raw/        PDF/CSV sources ; data/extractions/ ; data/controles/ ; data/controles_candidats/
    └── tests/           65 tests (`uv run pytest`)
```

## Ce qui est fait

**1. POC web** (validé) : carte 2D + mode FPS 3D (ZQSD, vol libre, clic pour révéler), brouillard de guerre commun (localStorage `bercyverse:revealed:v2`), partage `#/o/<slug>?via=…`. **Branché sur les vraies données** : 663 nœuds (État → 44 missions → 171 programmes → catégories → organismes), 948 arêtes dont 286 flux dorés programme → organisme. Coordonnées calculées côté pipeline (stables).

**2. Corpus** (base `documents` / `pages`) : 47 PAP 2026 (Assemblée nationale), CSV « liste des opérateurs » (data.gouv.fr, 431 lignes), **jaune des opérateurs** (663 p., `doc_type='JAUNE'`), 60 notes Cour des comptes (NEB 2025) et 27 synthèses Sénat (`SENAT_SYN`).

**3. Extraction financière** : 2 338 faits (`faits_operateurs` : crédits AE/CP, ETPT, LFI 2025 / PLF 2026) extraits par subagents puis **validés mécaniquement** (extrait exact dans la page, nombre à la bonne colonne par découpe unique, doublons). Lignes ambiguës récupérées par **contraintes de somme à solution unique** (`resolve-credits`) et par le jaune (`contrainte_jaune`). Colonne `method` = lecture | contrainte_somme | contrainte_locale | contrainte_jaune.

**4. Référentiel** : `organismes` (447 : 430 opérateurs, 16 catégories, 1 hors liste), `organisme_alias` (180 graphies rapprochées ; 32 alias manuels documentés).

**5. Relations** : `programmes` (171), `flux_financiers` (446, programme **financeur** → organisme, par nature, tracé aux faits), vue `v_flux_2026`. Réconciliation avec les lignes « Total » : 67 tableaux sur 69 exacts. **Contrôle croisé avec le jaune : 320/320 lignes confirmées.**

**6. Rémunérations** : somme des 10 plus fortes (2022-2024, k€) depuis le jaune : 1 173 valeurs, 393 organismes (`remunerations_operateurs`).

**7. Contrôles** : 656 observations (`observations_controle`) sur 58 organismes (dont 35 rapports Cour des comptes dédiés : docs 365-376, 673 CNAP, 674 Versailles, et 21 rapports trouvés par la veille le 2026-12-01 : docs 810-824, 840-845, 424 observations ; les 12 premières pages de ces rapports, synthèse et recommandations, sont toujours candidates). Repérage des noms tolérant aux accents, à l'apostrophe typographique et aux sigles écrits comme des noms (« Céreq », « Andra »). Limite connue : un passage qui ne dit que « l'établissement » loin du nom est rejeté (référé Fontainebleau : 1 seule observation), affichées dans la fiche avec extrait recopié, résumé, type, origine et lien page. 11 observations écartées à la relecture manuelle + 1 corrigée (`referentiel/controles_revue.json`). Date du rapport affichée avec chaque constat (fiche et liste) : `published_at` (rapports de la Cour, et synthèses du Sénat datées du dépôt lu sur leur page senat.fr par `veille.dater_senat`, appelé par la veille : 24 novembre 2025), sinon pour les notes d'exécution budgétaire le mois imprimé en couverture (« avril 2026 »). Jamais devinée : sans source, pas de date.

**Fiche** (`Panel.tsx`) : identité, missions, finances 2026 (par programme, avec pages), personnel (ETPT + rémunérations), relations cliquables, contrôles, sources (liens `#page=N`). Tout ce qui manque est dit (« non documenté », « non collecté »).

## Commandes (depuis `pipeline/`, préfixe `uv run bercyverse`)

| Commande | Rôle |
|---|---|
| `init-db` | applique `schema.sql` (idempotent) |
| `collect-pap`, `collect-controles` | collecte PAP / notes Cour des comptes + synthèses Sénat |
| `add-pdf <url>`, `add-local-pdf <chemin> --url …` | ingestion d'un PDF (en ligne / téléchargé à la main) |
| `load-operateurs` | charge le CSV des opérateurs |
| `validate-extraction <json> [--load]` | valide/charge une extraction de faits financiers |
| `resolve-credits [--load]` | lignes ambiguës par contraintes de somme + jaune ; rattache les organismes |
| `build-referentiel` | organismes, alias (+ `alias_manuels.csv`), rattachement des faits |
| `build-relations` | programmes, flux, réconciliation avec les totaux |
| `check-jaune` | recoupe les flux avec le jaune p. 48-65 (aucune écriture) |
| `load-remunerations` | rémunérations du jaune |
| `prepare-controles`, `validate-controles <json>`, `load-controles` | pipeline des observations de contrôle |
| `load-credits-programmes` | totaux AE/CP par programme (récapitulation des PAP, p.ex. doc 27 p.28), lecture stricte : variation % recalculée ; 140/171 chargés, le reste signalé |
| `load-taxes-affectees` | taxes affectées 2025/2026 des opérateurs (jaune p.66), découpes ambiguës tranchées par le « Total général » : 24 lignes, 48 valeurs |
| `collect-controles-organismes` | ingère les rapports de la Cour des comptes consacrés à un organisme (`referentiel/controles_organismes.json`, 12 rapports relus à la main, repérés par le plan du site officiel : la recherche est interdite aux robots par robots.txt) ; `doc_type='CC_ORGANISME'` |
| `prepare-tutelles`, `validate-tutelles [--path f] [--load]` | tutelle lue dans les phrases du corpus (« placé sous la tutelle du… ») : fenêtres candidates → agents → validation mécanique (extrait verbatim, organisme nommé, chaque tutelle = sous-chaîne de l'extrait) ; 76 tutelles sur 60 organismes |
| `build-ministeres` | ramène les libellés de tutelle à 21 ministères « par domaine » (`referentiel/ministeres.csv`, table versionnée ; un libellé absent = erreur) → `tutelles_ministeres` |
| `load-ventilation` | ventilation des CP 2026 par titre (personnel, fonctionnement, investissement, intervention, dette, opérations financières) depuis le tableau « Présentation des crédits par titre » de chaque programme : colonnes sommées au total, total = celui du tableau par action ; 154 programmes ventilés ; complète aussi les totaux manquants (méthode `titres`) → 155/171 programmes chiffrés |
| `import-missions` | descriptions de mission lues sur les sites des organismes (`missions_sites.py`) : citation ≤ 600 caractères revérifiée mot pour mot dans la page re-téléchargée ; 175 organismes ; `data/raw/missions_sites.json` |
| `import-redondances` | passages de rapports indiquant que plusieurs organismes se recoupent (`redondances.py`, extrait ≥ 2 organismes connus, aucun chiffre nouveau) ; 3 paires validées ; `data/raw/redondances.json` |
| `veille-controles [--simulation]` | veille automatique (`veille.py`) : plan du site Cour des comptes (38 536 pages, sans date) + annexes du PLF au Sénat ; rapports 2022 ou après, organisme apparié strictement sur l'URL ; `--simulation` liste sans télécharger ni écrire. Si ingestion : `prepare-controles` → sous-agents → `validate-controles --load` → `export-graph`. Mémoire des pages vues : `data/raw/veille_vus.json` |
| `export-graph` | écrit `web/public/data/graph.json` |

Ordre de reconstruction complet : `init-db` → `build-referentiel` → `build-relations` → `load-credits-programmes` → `load-ventilation` → `load-interventions` → `load-ensembles` → `load-taxes-affectees` → `validate-tutelles --load` → `build-ministeres` → `load-remunerations` → `load-controles` → `export-graph` → `cd ../web && npm run build`.

## Règles et pièges à retenir

- **Aucune donnée sans source ; une valeur ambiguë reste absente** (jamais devinée).
- Les agents d'extraction sont **non fiables par défaut** : toujours valider mécaniquement et recouper. Ils ont par exemple mis le programme *financeur* à la place du code littéral `(Pxxx)` : le code est maintenant dérivé du texte.
- Tableau « CONSOLIDATION DES EMPLOIS » en haut d'une page = opérateur de la fiche **précédente**.
- Nombres français aplatis (`292 287`) : ambigus ; découpe en colonnes exigée unique ; `0` n'est jamais suivi d'autres groupes.
- L'en-tête « RECAPITULATION… » est parfois absent du texte (doc 36) : repli sur « Opérateur financé (Programme chef de file) ».
- Après `resolve-credits --load` le rattachement organisme est automatique ; sinon `build-relations` ignore les faits orphelins.
- **Programme 124 n'existe plus en 2026** : les ARS sont financées par le P155 (PAP Travail p. 235, confirmé par le jaune). La liste CSV cite encore P124 (périmée).
- Contrôles : seules les affirmations des **auteurs** sont retenues (pas les positions rapportées : CBCM, ministère, opérateur). Sigles ambigus (BPI, CNES, CEA, IPP, MNS, FNAP, GIP, ANS…) : liste `CONTEXTE_REQUIS` dans `controles.py`, à compléter.
- Le PAP doc 36 p. 143 est incohérent de 1 € dans ses propres totaux (conservé tel quel).
- 25 rémunérations valent 0 dans le jaune : affichées « 0 k€ (?) » avec une note.

## Ventilation par nature de dépense (décision : couvrir l'ensemble de la dépense, pas seulement les opérateurs)

Le graphe ne montre que ~6 % des crédits via les flux vers opérateurs (51,6 Md€ sur ~816 Md€ chiffrés ; dépenses publiques totales ≈ 1 600-1 700 Md€, à sourcer). Chaque fiche programme/mission/racine affiche donc la ventilation par titre (T2 personnel, T3 fonctionnement dont SCSP des opérateurs, T4 dette, T5 investissement, T6 intervention, T7 opérations financières). Racine : intervention 259 Md€, personnel 230, opérations financières 152, fonctionnement 73, dette 59, investissement 30. Reste à faire : destinataires des interventions (collectivités, ménages, entreprises), Sécurité sociale et collectivités (hors PAP), 16 programmes non chiffrés (prêts, comptes spéciaux, P304 non ventilé).

## Ratio financement public / ETPT

Calculé à l'export (`export_graph.py`, `detail.ratio` + `stats_ratio`) : (CP des programmes + taxes affectées 2026) / ETPT PLF 2026 (sous + hors plafond), uniquement si budget ET ETPT sous plafond sont documentés (166 organismes sur 430 ; les membres de groupe sans montant propre sont exclus). Position : médiane (102 k€), moyenne (1 292 k€, faussée par quelques cas extrêmes), percentile ; badges ≥ p90 « très au-dessus », ≥ p75 « au-dessus ». Les gros ratios sont surtout des organismes qui redistribuent (France Compétences, CGLLS, ANAH, ANR, ANS, ASC, ASP). La fiche affiche une mise en garde : signal, pas jugement ; ressources propres non comptées.

## Lacunes connues

- **Montants des nœuds** : programmes = CP 2026 totaux (140/171, table `credits_programmes`) ; mission/racine = somme des programmes chiffrés, avec compteur de couverture. 31 programmes non chiffrés (prêts, comptes spéciaux, lignes à une seule paire AE/CP ambiguë). Les membres d'une catégorie (266 opérateurs) n'ont pas de montant propre : la fiche affiche celui du groupe avec mention explicite. Taxes affectées (jaune p.66) chargées pour 24 opérateurs ; le `budget` (taille du nœud) d'un opérateur = CP des programmes + taxes affectées 2026. FNAP et ENSMIS restent sans montant (absents du tableau).

- **Tutelle ministérielle** : relevée pour 60 organismes sur 447 (phrases du corpus, `tutelles`, affichée dans la fiche avec sa phrase et sa page ; jamais déduite). Non relevée pour les autres : le jaune/PAP ne la donnent pas de façon structurée. Source structurée à trouver (décrets, statuts, recueils ministériels, ex. écologie). Les ministères ne sont PAS des nœuds du graphe (la couronne de nœuds rendait la carte illisible, décision de l'utilisateur) : liste annexe `ministeres` du graph.json (21 ministères « par domaine »), ouverte par le bouton « Ministères » (composant `Ministeres.tsx`) ; un ministère liste ses organismes sous tutelle, seuls les organismes déjà découverts sont nommés/cliquables (brouillard respecté), les autres s'affichent « ??? ». Libellés bruts conservés dans `tutelles`, normalisation par domaine dans `ministeres.csv` (choix éditorial : ex. « forêt » → Agriculture, « mines » → Énergie, « recherche » = « enseignement supérieur »). Textes PDF avec mots coupés (« char gé ») conservés tels quels. SGP écarté : phrase au passé (décret de 2010).
- **Contrôles** : 41 organismes couverts. 221 pages de la Cour citent un de nos organismes (plan du site) ; seuls 12 rapports d'observations avec PDF ont été retenus. Écartés : arrêts (jugements de comptes), Artcena (≠ CNAC), EPCC Louvre-Lens, thématiques multi-organismes. Pistes : rapports plus anciens (≤2018), texte HTML complet des rapports du Sénat. Règle de nommage du validateur : `NOMS_COURTS` / `CONTEXTE_REQUIS` dans `controles.py` (ex. « CF » seul ne suffit pas : 4 observations Cinémathèque écartées).
- **Dirigeants** : non collectés.
- **Jaune, sections inexploitées** : emplois 2025/2026 (p. 67), taxes affectées (p. 66), masse salariale, trésorerie, dettes, immobilier, budgets initiaux 2025 (p. 219+).
- Tableaux « financement apporté à l'opérateur » (k€) des PAP non extraits ; pas de flux opérateur → opérateur.
- 5 noms de rémunérations non rapprochés (Toulouse, Bretagne, Tarbes, ENSAP Lille, Cité de la céramique) ; rémunérations des 18 ARS non agrégées au niveau de la catégorie.
- Mode FPS : supprimé le 2026-11-30 ; sphères individuelles (passer en `InstancedMesh` pour plus de nœuds).
- Étape 7 (partage) : le point de vue exact de la caméra n'est pas encodé dans l'URL.

## Piste écartée du graphe principal : subventions aux associations

Jeu de données ouvert (Licence Ouverte 2.0) « PLF 2025 – Effort financier de l'État en faveur des associations » : data.economie.gouv.fr, dataset `plf25-donnees-de-l-annexe-jaune-effort-financier-de-l-etat-en-faveur-des-associations` (aussi sur data.gouv.fr). 112 722 lignes programme → association (SIREN/NIC, montant, objet), ~59 000 bénéficiaires, 11,77 Md€. Colonnes `objet_2023`/`convention_2022` : exercice ≈ 2023, **pas 2026**, et pas de version PLF 2026 en données ouvertes (le jaune 2026 n'existe qu'en PDF agrégé, Assemblée nationale). Contient des entités non associatives (ex. IDA, 1 Md€ au P110). **Décision de l'utilisateur : ne pas l'intégrer au graphe (hors cadre « 2026 ») ; si on l'exploite, ce sera dans une autre visualisation dédiée.**

## Prochaines étapes possibles

1. Étendre les contrôles (rapports ciblés Cour des comptes / HTML Sénat) et compléter `CONTEXTE_REQUIS`.
2. Exploiter les autres sections du jaune (emplois, trésorerie, masse salariale, taxes affectées).
3. Trouver une source pour la tutelle ministérielle et ajouter le niveau « ministère » au graphe.
4. Tester le mode FPS à la main, ajuster vitesse/échelle ; encoder la caméra dans le lien de partage.
5. Initialiser git (ignorer `pipeline/data/`, `node_modules`, `dist`), ajouter un README d'installation.


## Destination des dépenses d'intervention (titre 6)
- `uv run bercyverse load-interventions` (module `interventions.py`, table `credits_interventions`) : tableau « Présentation des crédits par titre et catégorie » du PAP, lignes 61 à 66 (ménages, entreprises, collectivités territoriales, autres collectivités, appels en garantie). Validation : 8 montants par ligne, catégories = ligne « 6 – Dépenses d'intervention » (2025 et 2026) = titre 6 de `credits_programmes_titres`.
- Résultat : 121 programmes sur 122 ayant un titre 6 (P123 : tableau introuvable). Racine : entreprises 142,84 Md€ (55 %), ménages 73,66, autres collectivités 27,61, collectivités territoriales 13,16, garanties 0,79 (≈ 258 Md€ sur 259).
- Export : `detail.interventions` (programme), `detail.interventions_agregees` (mission, racine) ; UI : bloc « À qui vont les dépenses d'intervention ».
- Limite : « autres collectivités » n'est pas détaillé (associations, organismes sociaux…) ; il faudrait les tableaux par action/sous-action ou le jaune.


## Grands ensembles hors budget de l'État (Sécurité sociale, collectivités)
- Sources (téléchargées avec accord, `pipeline/data/raw/secu_collectivites/`, ingérées dans `documents`) : PLFSS 2026 annexe 3 (p. 14, tableau 5), annexe 5 (tableau 8 p. 31 : ONDAM 2026), rapport sur les finances publiques locales PLF 2026 (p. 9 et figure 23 p. 31).
- `uv run bercyverse load-ensembles` (module `ensembles.py`, table `ensemble_lignes`) : charges/prestations/produits/résultat 2026 des 5 branches + régimes de base (676,9 Md€), « reçus de l'État » 8 Md€ ; transferts de l'État aux collectivités 2026 (10 composantes, 155,03 Md€ élargis) ; dépenses des APUL 2024 (329,7 Md€, seule année disponible, affichée à part).
- Validations : 6 montants par ligne, légales + extralégales = prestations, produits − charges = résultat (tolérance 0,15 Md€) ; composantes de la figure 23 = totaux imprimés 53/108/155 Md€ à l'arrondi.
- Export : deux nœuds `kind: "ensemble"` (`secu`, `collectivites`) rattachés à la racine, arêtes de flux État → ensemble (8 Md€ et 155 Md€), territoires dédiés. Ils ne sont jamais ajoutés au total de la racine (816 Md€) : l'overlap avec les programmes est expliqué dans les fiches.
- Limites : régimes de base seulement (pas complémentaires, Unédic, hôpitaux) ; somme des branches (695,9) > total (676,9) car transferts internes neutralisés ; pas de détail par collectivité ; lisibilité de la vue d'ensemble avec ces deux gros nœuds non vérifiée.
- ONDAM 2026 (270,4 Md€) : six sous-objectifs (soins de ville 114,9 ; établissements de santé 111,8 ; médico-social personnes âgées 18,2 et handicapées 16,0 ; FIR/SNI 6,2 ; autres 3,3). Validation : six sous-objectifs = total (2025 et 2026, à l'arrondi 0,05 par terme), âgées + handicapées = médico-social, taux imprimé compatible avec les montants arrondis. Objectif interbranches : il ne s'ajoute pas à la branche maladie (267,5).

## Compteur et étiquettes de la vue d'ensemble
- Compteur du HUD : somme des crédits de paiement 2026 des programmes révélés / total de l'État (816,14 Md€). Les nœuds `secu` et `collectivites` et leurs flux n'y entrent jamais.
- Étiquettes Sigma (`web/src/App.tsx`) : `labelRenderedSizeThreshold: 8`, `labelDensity: 0.35`, `labelGridCellSize: 200` ; racine, Sécu et collectivités toujours étiquetées, ainsi que le nœud sélectionné. Chevauchements résiduels : P140/P141, Défense/P212, Recherche/Universités. Mode FPS et écrans étroits non testés.

## Économies de l'ONDAM et tests d'interface (27/11/2026)
- `ensembles.economies` : économies de l'ONDAM 2026 = 7,1 Md€ (maîtrise tarifaire 3,7 + transferts de charges 3,4), huit mesures détaillées, annexe 5 p. 31 (texte). Les mesures d'un groupe somment le total à 0,1 Md€ près (arrondis du document, refus au-delà). Section `ondam_economies*` de `ensemble_lignes`, affichée dans la fiche Sécurité sociale. Ce sont des économies annoncées, pas des dépenses.
- Interface testée (Playwright) : mode FPS (entrée, déplacement, retour 2D), liste des ministères, mobile 390 px (pas de débordement horizontal), lien de partage `#/o/p150` : aucune erreur console. Défaut vu : en FPS, l'étiquette d'une mission proche de la caméra est énorme.

## Collectivités par niveau et soldes 2025 (OFGL)
- Sources téléchargées avec accord (`data/raw/secu_collectivites/`) : `OFGL-2026-Annexes-1-2.pdf` (3,7 Mo, annexes 1-2 du rapport OFGL 2026, exercice 2025, doc 534) et `OFGL-pre-rapport-2026-Vue-ensemble.pdf` (1,9 Mo, doc 535).
- `ensembles.niveaux` : dépenses 2025 des budgets principaux par niveau (fiches A1 p. 8 communes, A2a p. 9 groupements à fiscalité propre, A4 p. 12 départements, A5 p. 13 régions et CTU), en M€ : fonctionnement, personnel, interventions, concours de l'État, investissement, total hors remboursements de dette. Contrôles : fonctionnement + investissement = total ; croissance imprimée cohérente (sauf régions : note (b), évolutions hors CTU Martinique) ; les quatre niveaux somment la fiche A6 « ensemble » (281,12 Md€ ; concours 38,22 Md€). Flux entre niveaux non neutralisés : ne pas additionner avec les 329,7 Md€ de 2024 ni avec les transferts de l'État.
- `ensembles.soldes` : soldes 2025 en comptabilité nationale (APUL −15,6 ; collectivités −9,3 ; ODAL −6,2 ; communes −4,4 ; départements −2,0 ; régions −2,1 Md€). Seul APUL = collectivités + ODAL est contrôlé (les niveaux ne somment pas −9,3). Source p. 1 du PDF (p. 7 imprimée). Distinct du « besoin de financement » des budgets principaux des fiches A.
- Non extrait : détail par fonction (annexe 2F p. 44-51), budgets annexes et syndicats (2B), consolidations (2C, 2D).
- `ensembles.fonctions` (annexe 2F, p. 46-49) : dépenses 2025 par fonction (9 groupes de la nomenclature commune OFGL) pour communes ≥ 3 500 hab., groupements à fiscalité propre dans le champ, départements, régions/CTU. Contrôles : fonctionnement + investissement = total par groupe (1 M€), les neuf groupes somment la ligne « total » (5 M€). Fiche d'ensemble F5 (p. 50, 244,12 Md€) volontairement non reprise : elle ne vaut pas la somme des quatre niveaux (248,28 Md€) et le document n'explique pas l'écart ici. Départements : santé et action sociale = 47,34 Md€ (61,5 %). Sous-lignes (APA, RSA, etc.) non extraites.

## Visuel de la carte 2D
- Essai d'une couche canvas (halos, particules) : retiré, artefacts graphiques chez l'utilisateur au zoom fort.
- Sigma 4 : API déclarative `primitives` + `styles` (`web/src/App.tsx`). Formes par type : losange = programme, carré = opérateur et catégorie, disque = racine, mission, ensembles. Liens : `path` `straight` (hiérarchie) et `curved` (flux), mais la courbure n'est pas visible à l'écran : à investiguer.
- Pictogrammes dans les nœuds (`@sigma/node-image`, `layerImage`) : essayés puis retirés, erreurs WebGL « Feedback loop » et aucun rendu.
- Fond en dégradés, ombres des panneaux, liens hiérarchiques teintés par territoire (CSS et couleurs seulement).
- Filtre par type de nœud (cases à cocher « Types affichés » dans le HUD, `App.tsx`) : missions, programmes, catégories d'opérateurs, opérateurs, Sécu et collectivités, hors liste PLF. La racine reste toujours affichée. S'applique à la carte 2D et au mode FPS (nœuds, étiquettes, liens dont une extrémité est masquée). État non mémorisé entre deux visites. Étiquettes FPS plafonnées à 7 % de la hauteur de vue.
- Retraites, repère COR (`ensembles.retraites`, `COR-RA2026-Part2-Chap1-depenses.pdf` 0,96 Mo, doc 626, p. 3 du PDF) : dépenses brutes 2025 de tous les régimes obligatoires 422,2 Md€ (14,1 % du PIB) ; prestations de base et complémentaire 401 Md€ (droit direct 361 + dérivé 39) ; nettes de prélèvements 394 Md€. Pas de ventilation par régime en montants dans le texte (graphiques seulement). Affiché dans la fiche Sécurité sociale, jamais additionné. Le périmètre de la branche vieillesse (307,5 Md€) est précisé : régimes de base, hors fonctionnaires de l'État (mission Pensions) et hors complémentaires.
- Agirc-Arrco (`ensembles.agirc_arrco`, communiqué officiel du 31 mars 2026, `20260331_CP_Resultats-Agirc-Arrco-2025.pdf` 232 Ko téléchargé par l'utilisateur car le site bloque les scripts, doc 657) : résultat 2025 1,4 Md€ = technique 0,3 + financier 1,1 ; réserves 91,2 Md€ ; allocations annuelles « 101 Md€ » (arrondi, formule « aujourd'hui », donc rangé en 2026). Le tableau des opérations du communiqué est une image : cotisations (103,3 Md€ dans la presse) non reprises, faute de source officielle lisible. Affiché dans le bloc retraites de la fiche Sécurité sociale, sans addition.

## Moteur de recherche (`web/src/Recherche.tsx`)
Recherche côté navigateur, sans dépendance ni appel réseau, sur les 664 nœuds hors racine et la liste des ministères. Sans accents ni majuscules, tous les mots doivent correspondre (ET), tolère une faute ou deux lettres inversées (mots de 5 lettres et plus). Champs pondérés : sigle et code programme (« p235 ») > nom > mission d'appartenance, catégorie, statut, tutelle. Filtres par type, case « découverts seulement ». Choisir un résultat non découvert révèle le chemin depuis la racine (comme un lien partagé) puis ouvre la fiche. Raccourcis : « / » ou Ctrl+K, flèches, Entrée, Échap. Mobile : barre en bas (non testé).

## Sites web des organismes (Wikidata)
`pipeline/src/bercyverse/sites.py`, commandes `fetch-sites` (appariement strict du nom français ou d'un alias français avec une entité Wikidata portant P856, cache `data/raw/sites_wikidata.json`) puis `check-sites` (GET de chaque site, redirections suivies, écarte les sites qui ne répondent pas). 430 organismes : 292 sites trouvés, 262 vérifiés et publiés, 30 écartés (erreur de connexion, 403, 503). Les 138 sans correspondance exacte n'ont pas de lien : aucun appariement approximatif. Source collaborative, signalée comme telle dans la fiche. Les descriptions de mission (161 sur 430) viennent du PAP et sont inchangées. À refaire de temps en temps : `fetch-sites` (reprend le cache), supprimer `verif`, `check-sites`, `export-graph`.
- Liens manquants : `sites_a_completer.csv` (159 organismes : 138 sans correspondance Wikidata, 21 liens qui ne répondent pas) à compléter à la main dans la colonne `site_officiel_a_completer`, puis `uv run bercyverse import-sites ../sites_a_completer.csv` et `export-graph`. Les saisies sont dans `data/raw/sites_manuels.json` (156 liens importés), prioritaires sur Wikidata, affichées « site officiel » (sans mention « ajouté à la main », demande de l'utilisateur). 427 organismes sur 431 ont un site ; ehess.fr ne répond pas.

## Hébergement GitHub Pages
Publié (voir en tête). `web/vite.config.ts` : `base: './'`. `.github/workflows/pages.yml` (npm ci, build, déploiement par Actions). `.gitignore` racine (PDF bruts, .venv, node_modules, dist, .claude). `README.md` racine. Testé : le build servi sous `/bercyverse/` charge les données et ouvre un lien partagé `#/o/p235` sans erreur. 

## Mobile et FPS tactile (2026-11-28)
- Carte 2D mobile : HUD replié derrière un bouton menu (`.menu-toggle`, `.hud-corps`), fiche en feuille basse (46 vh), barre de recherche masquée quand une fiche ou le FPS est ouvert. Media query dans `App.css`.
- FPS tactile : `matchMedia('(pointer: coarse)')` choisit le mode ; glisser = regard, tap bref = sélection (raycast), joystick virtuel à vitesse proportionnelle, boutons ▲▼ pour monter/descendre (`Fps3D.tsx`). Non testé sur un vrai téléphone.
- Défaut connu : un nœud sélectionné peut se cacher derrière la feuille basse (décalage de caméra non fait).

## Descriptions de mission issues des sites (2026-11-28)
Quand aucune description officielle budgétaire n'existe, la fiche affiche une citation du site de l'organisme (`detail.mission_site`, bloc « site de l'organisme ↗ »). Passe 1 : méta-description filtrée (≥ 70 caractères, verbe, ni marketing ni emoji ni tronquée) ; passe 2 : sous-agents (lots ≤ 30) citant ≤ 300 caractères de l'accueil ou d'une page « à propos » ; contrôle mécanique à l'import. Passe 3 (2026-12-02, `sortie_lecture_8..11`) : 48 de plus, 10 citations écartées à la relecture (anglais, slogan, effectifs, double flexion). Passe 4 (`sortie_lecture_12..13`) : 14 de plus, 11 écartées à la relecture (note `écartée à la relecture` dans le fichier). 242 organismes couverts ; il en reste 28 sans description (sites qui coupent la connexion ou refusent les robots, COMUE disparues, missions seulement en liste à puces). Contrôle : ponctuation détachée par une balise tolérée ; fichiers lus dans l'ordre numérique, la dernière lecture l'emporte (un null efface une citation antérieure). Une citation déjà vérifiée n'est pas perdue si le site ne répond pas lors d'un nouvel import. Sites corrigés à la main (homonymies Wikidata) : université du Littoral (upr.si était slovène), Campus France, Musée national de la Marine. Données intermédiaires versionnées dans `pipeline/data/raw/` (`passe1_*`, `sortie_lecture_1..11`).

**Page « Comment se fait le budget de l'État ? »** (`web/public/budget.html`, page statique hors graphe, lien sous les boutons de la carte) : frise du cycle budgétaire 2026 (préparation, dépôt, Parlement, loi spéciale et 49.3 réels, exécution, Cour des comptes, approbation des comptes), chaque fait lié à sa source (budget.gouv.fr, Légifrance, vie-publique.fr). budget.gouv.fr bloque les lectures automatiques (Incapsula) : faits relevés via les extraits de recherche, non contournés.

**Page « Comment l'État finance-t-il sa dette ? »** (`web/public/dette.html`, même principe, lien sous celui du budget) : besoin de financement 2026, acteurs (AFT, SVT, Banque de France), titres (BTF, OAT, indexées, vertes), parcours d'une adjudication (programme indicatif, calendrier, mise en concurrence), bilan 2025, trésorerie, charge de la dette (P117), constats de la Cour. Sources uniquement dans le corpus : PAP 2026 et RAP 2025 « Engagements financiers de l'État », NEB 2025 « Gestion de la dette et de la trésorerie », chaque chiffre lié à sa page. Termes ajoutés au lexique : AFT, adjudication, SVT, OAT, BTF.

**Descriptions rapides des missions et programmes** (`detail.description`, bloc en tête de fiche, module `descriptions.py`) : le PAP ne définit pas un programme en une phrase (la présentation stratégique ouvre sur le contexte et les montants). Chaque description = un résumé d'une phrase **rédigé automatiquement** à partir des pages « Présentation stratégique » du PAP (affiché comme tel) + un extrait recopié mot pour mot de ces pages, avec sa page, contrôlé à l'import. `prepare-descriptions` écrit les lots (non versionnés, régénérables), sous-agents → `data/raw/sortie_descriptions_1..9.json`, `import-descriptions` → `data/descriptions.json`. 215 sur 215. Pages de repli quand la présentation stratégique manque ou est vide : « Justification au premier euro » (provisions P551, P552), « Présentation du compte » (Participations financières de l'État), première page citant la mission (Crédits non répartis : LOLF art. 7 en P552). Le contrôle tolère les mots composés coupés en fin de ligne (« socio-⏎économiques », cause du refus de p220).

## Vue « Contrôles » (2026-11-28)
Bouton « Contrôles » (`web/src/Dysfonctionnements.tsx`) : onglet Constats (filtres par type, ministère, texte ; extrait, source, lien vers l'organisme, « à découvrir » si non révélé) et onglet Redondances (paires d'organismes avec passage cité). Case « surligner sur la carte » : organismes concernés en rouge agrandis, les autres atténués (respecte le brouillard). Avertissement : le nombre de constats n'est pas un état de santé de l'administration. Chip « Redondance 6 » (constats par organisme) ≠ 3 paires de l'onglet : peut prêter à confusion.

## Veille automatique des rapports (2026-11-29)
- Option B de l'utilisateur : Cour des comptes et Sénat seulement. `veille.py` n'ouvre que `www.ccomptes.fr` et `www.senat.fr`, refuse toute URL avec `?` (robots.txt interdit la recherche), pause ≥ 1 s entre pages.
- Appariement strict : tous les mots d'un organisme (≥ 2 mots) dans le nom de la page, ratio ≥ 0,75, années ignorées ; date de publication ≥ 2022 (sinon `ancien_ou_sans_date`). A évité les faux positifs (rapports 2017-2019, universités fusionnées).
- Première exécution réelle : CNAP (référé 2025, 322 Ko, 11 constats) et Établissement public de Versailles (2023, 2,9 Mo, 10 constats). Aucun nouveau document Sénat.
- Le dossier du PLF 2027 au Sénat est publié mais hors périmètre 2026 : non ingéré.
- Limite : l'appariement par l'URL rate sans doute des rapports. ccomptes.fr a une fois expiré en connexion après une rafale de requêtes (cause non établie) : garder le rythme lent.
- Corrigé : `--simulation` n'écrit plus `veille_vus.json`.

## Reste à faire (au 2026-11-29)
Décalage de caméra mobile ; 95 organismes sans description de mission ; page d'accueil ; détail par régime de retraite ; APA/RSA des départements ; 16 programmes sans montant et tableau P123 ; courbure des flux non visible ; autres sources de contrôle (IGF, IGAS, Assemblée) : nouvel accord nécessaire ; ajouter deux lignes à `MEMORY.md` (le classifieur a refusé l'écriture) : autorisation de téléchargement et commit sans demander (sans push).

## Vue carte et vue graphe (2026-11-30)
- Deux vues, bouton « Vue carte » / « Vue graphe » (choix mémorisé, `bercyverse:carte`). **Le mode FPS est supprimé** (décision de l'utilisateur), three.js retiré.
- L'exploration (brouillard, « ? », compteur, « Recommencer », « Tout révéler ») n'existe qu'en vue carte. La vue graphe montre tout d'emblée ; elle ne modifie pas la progression de la carte.
- `export-graph` calcule deux dispositions : `x, y` = disques imbriqués d'origine (vue graphe, coordonnées stables), `cx, cy` = îles (`pipeline/src/bercyverse/carte.py`) : Bercy au centre, une île par enfant de la racine, plus gros budgets au plus près ; organismes groupés par programme et catégorie (Poisson, graine fixe).
- Couche carte (`web/src/carte/`, SVG sous Sigma) : relief selon l'argent reçu (log), côtes, brouillard levé autour des nœuds découverts (plus large pour les gros montants ; un programme éclaire ses grands fleuves), rivières = subventions pour charges de service public, routes = transferts (arbres depuis chaque programme), routes maritimes cumulées par paire d'îles, liaisons Bercy → îles non abordées, noms des îles selon le zoom. Les arêtes Sigma sont masquées en vue carte.
- Bercy : disque doré + nom ; l'essai d'illustration SVG (citadelle) a été jugé raté par l'utilisateur : attendre une vraie illustration fournie par lui.
- Prototype d'exploration non commité : `web/proto.html`, `web/src/proto/` (données fictives).
- Limites : relief flou au zoom fort (image raster), quelques routes maritimes passent par le centre, mobile non testé en vue carte.

## Actions et sous-actions des programmes (2026-12-03)
- `uv run bercyverse load-actions` (module `actions.py`, table `actions_programmes`) : montants par action et sous-action du tableau « Éléments de synthèse du programme » (AE/CP, titre 2 / autres / total), texte de présentation tiré de « Justification par action » (après le tableau de l'action ou « Contenu de la sous-action », jusqu'au premier intertitre ; conservé en entier, 3,1 Mo au total).
- Lecture stricte : les nombres collés (« 350 000 000 0 350 000 000 ») sont découpés de la seule façon où titre 2 + autres = total ; les actions somment la ligne Total, qui égale les CP 2026 du programme ; les sous-actions qui ne somment pas leur action sont écartées. Résultat : 171 programmes sur 171, 1 079 actions et sous-actions, 791 avec texte (le PAP n'en donne pas pour toutes : Gendarmerie, sous-actions de remboursements et dégrèvements, etc.).
- Export : `web/public/data/actions.json` (à part, chargé après la carte ; textes coupés à ~1 000 caractères) et `actions_textes.json` (texte complet des passages coupés, ≈ 1 Mo compressé, chargé à la première recherche ou au clic « Lire la suite »). Arriver depuis la recherche ne fait que surligner l'action, fermée comme les autres. Fiche programme : bloc « Actions du programme » (CP 2026, barre de part, texte au clic). Recherche : filtre « Actions », le texte du PAP est indexé avec un poids faible et un extrait est montré sous le résultat (« dgse » → P144 sous-action 03.31 ; « dgsi » → P216 action 05, site unique, et P176 action 01, effectifs : la DGSI n'a pas de ligne budgétaire propre). Aucun traitement particulier par organisme.

## Performance du zoom (2026-12-03)
Mesuré (profil CDP, 60 crans de zoom) avant/après : rendu Sigma 833 → 84 ms ; relief détaillé livré en ~0,2 s au lieu de plus de 10 s.
- Relief détaillé (worker) : une seule demande à la fois, la plus récente attend son tour (les intermédiaires sont oubliées) ; aucune demande en plein geste ; pas de nouvelle demande si la zone déjà calculée couvre l'écran avec assez de détail ; 640 px de large au lieu de 1 000 ; clés numériques dans l'index spatial.
- Images du worker transférées en `ImageBitmap` (plus de compression JPEG aussitôt décompressée : c'était l'essentiel du coût).
- Sigma : nos reducers sont déclarés indépendants de l'état interne de Sigma (`dependency = 'static'`, `App.tsx`) ; sinon il retraitait tous les nœuds et liens au début et à la fin de chaque cran de zoom. L'application appelle `refresh()` elle-même quand l'exploration, la sélection ou les filtres changent.

## Territoires des catégories (2026-12-04)
- Carte : chaque catégorie d'opérateurs est un territoire (réunion des « communes » de ses membres, rayon 19, bords
  adoucis), nom en petites capitales au point le plus intérieur ; le nœud de la catégorie y est placé (clic sur le nom).
- Placement (`pipeline/src/bercyverse/carte.py`) : zones compactes par catégorie (croissance depuis le point face au
  programme), puis échanges d'organismes tant qu'ils rapprochent chacun de son ancre ; emplacements en surnombre
  (n/2 + 4), pas d'emplacement pour les catégories. Résultat : 0 territoire coupé sur 16.
- Contrôle : script de comptage des morceaux (même calcul que `web/src/carte/territoires.ts`), à refaire si le
  placement ou le calcul des territoires change.

## Performance des programmes (RAP 2025) (2026-12-04)
- But : repérer les dépenses peu utiles par des signaux sourcés (jamais un verdict). Premier signal : indicateurs de
  performance. Avant : signaux (contrôles) sur les seuls opérateurs, ≈ 4 % de la dépense.
- `collect-rap` : 43 RAP 2025 (dossier du projet de loi de résultats n° 2694, Assemblée), 6 630 pages. Manquent sur
  cette page : Défense, Écologie, France 2030, Développement agricole et rural (et quelques missions closes).
- `load-performance` : jeu de données « Performance de la dépense (RAP) 2025 » (data.gouv.fr, CSV versionné),
  1 820 lignes « Programme » (les lignes « Mission » dupliquent). Appréciation reprise telle que publiée. Page du
  tableau retrouvée dans le RAP pour 1 557 lignes (contrôle sur échantillon : ≈ 94 % stricts, le reste = nombres
  écrits autrement) ; sinon source = jeu de données. Le CSV a des colonnes décalées sur quelques lignes (ex. P139-1-1).
- Fiche programme : section « Performance 2025 », `performance.json` chargé à l'ouverture.
- NEB de la Cour sur missions et programmes : table `observations_budget` ; `prepare-controles-budget` (synthèse et
  recommandations, 42 notes rattachées à une mission, 17 hors graphe), lecture par sous-agents,
  `load-controles-budget` (refuse tout si un rejet). 544 observations : 42 missions, 66 programmes (un programme
  seulement s'il est nommé près de l'extrait). Relecture d'un échantillon de 15 : fidèles.
- Suite possible : cibles manquées plusieurs années (RAP 2024) ; crédits votés / consommés (RAP).
