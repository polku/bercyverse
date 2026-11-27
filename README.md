# Bercyverse

<p align="center"><img src="web/public/bercyverse.jpg" alt="Bercyverse" width="360"></p>

**Site en ligne : https://polku.github.io/bercyverse/**

Une carte interactive de l'appareil public français : le budget de l'État 2026, ses missions, ses programmes et ses opérateurs, plus deux
grands ensembles hors budget de l'État (Sécurité sociale, collectivités territoriales). Chaque montant renvoie à la page du document officiel
dont il vient. Rien n'est estimé ni inventé : une donnée qu'on ne sait pas lire de façon sûre est écartée, pas devinée.

## Contenu

- `web/` : l'application (React, Sigma, three.js). Carte 2D, mode FPS 3D, fiches, recherche, lexique. Elle ne lit qu'un fichier statique,
  `web/public/data/graph.json`.
- `pipeline/` : la chaîne qui produit ce fichier à partir des documents officiels (Python, PostgreSQL). Voir `STATE.md` pour l'ordre des
  commandes, les règles de validation et les lacunes connues.
- `STATE.md` : état détaillé du projet.

## Lancer le site en local

```bash
cd web
npm ci
npm run dev        # http://localhost:5173
```

## Publier sur GitHub Pages

Le dépôt contient déjà `graph.json` : le site se compile sans base de données.

1. Pousser le dépôt sur GitHub (branche `main`).
2. Dans **Settings → Pages**, choisir **Source : GitHub Actions**.
3. Chaque poussée sur `main` lance `.github/workflows/pages.yml`, qui compile `web/` et publie `web/dist`.

Le site est servi sous `https://<compte>.github.io/<dépôt>/`. Les chemins sont relatifs (`base: './'`) et la navigation utilise la partie `#/o/<id>`
de l'adresse : aucune redirection serveur n'est nécessaire, et les liens partagés fonctionnent tels quels.

## Régénérer les données

Les PDF officiels (environ 215 Mo) ne sont pas dans le dépôt : ils se retéléchargent depuis les adresses enregistrées dans la table `documents`.
Il faut PostgreSQL 17 et `uv`. Détail dans `STATE.md`.

```bash
cd pipeline
uv sync
uv run pytest
uv run bercyverse export-graph      # réécrit ../web/public/data/graph.json
```

## Sources

Projets annuels de performances (PAP) et liste des opérateurs du PLF 2026, notes d'exécution budgétaire et rapports de la Cour des comptes, rapports
du Sénat, PLFSS 2026 (annexes 3 et 5), rapport sur les finances publiques locales (PLF 2026), rapport 2026 de l'OFGL, rapport annuel du COR
(juin 2026), communiqué de l'Agirc-Arrco (31 mars 2026). Les sites web des organismes viennent de Wikidata (source collaborative, signalée
comme telle) ou ont été ajoutés à la main.

## Limites

Données extraites automatiquement : en cas de doute, vérifier dans la source liée dans la fiche. Les montants de la Sécurité sociale, des
collectivités et des retraites sont des repères hors du total de l'État et ne s'additionnent pas.
