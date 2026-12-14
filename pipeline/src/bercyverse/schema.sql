-- Schéma du corpus documentaire (étape 1). Idempotent : peut être rejoué.
-- Les tables du référentiel des organismes viendront aux étapes 3 et 4.

create extension if not exists vector;

create table if not exists documents (
    id           bigserial primary key,
    url          text not null unique,        -- source canonique, sert à la déduplication
    title        text,
    publisher    text,                        -- ex. « Cour des comptes », « Sénat »
    doc_type     text,                        -- rapport, loi de finances, jaune budgétaire…
    published_at date,
    sha256       text not null,               -- empreinte du fichier téléchargé
    local_path   text not null,               -- chemin relatif dans le dossier de données
    n_pages      integer,
    fetched_at   timestamptz not null default now(),
    meta         jsonb not null default '{}'
);
create index if not exists documents_sha256_idx on documents (sha256);

-- Une ligne par page : c'est ce qui rend chaque donnée traçable « document + page ».
create table if not exists pages (
    document_id bigint not null references documents (id) on delete cascade,
    page_no     integer not null,             -- numérotation à partir de 1
    text        text not null,
    primary key (document_id, page_no)
);

-- Extraits indexés pour la recherche (plein texte + vectorielle).
-- La dimension 1024 est PROVISOIRE : elle dépend du modèle d'embedding retenu.
create table if not exists chunks (
    id          bigserial primary key,
    document_id bigint not null,
    page_no     integer not null,
    idx         integer not null,             -- rang du extrait dans la page
    text        text not null,
    embedding   vector(1024),
    tsv         tsvector generated always as (to_tsvector('french', text)) stored,
    foreign key (document_id, page_no) references pages (document_id, page_no) on delete cascade,
    unique (document_id, page_no, idx)
);
create index if not exists chunks_tsv_idx on chunks using gin (tsv);
create index if not exists chunks_embedding_idx on chunks using hnsw (embedding vector_cosine_ops);

-- Liste officielle des opérateurs de l'État (jaune budgétaire, PLF). Une ligne = une ligne du CSV source.
-- Aucun montant ici : budgets et effectifs viendront d'autres tables, chacune reliée à son document.
create table if not exists operateurs_plf (
    id               bigserial primary key,
    document_id      bigint not null references documents (id) on delete cascade,
    row_no           integer not null,          -- numéro de ligne dans le fichier source (en-tête = 0)
    plf_year         integer not null,
    name             text not null,             -- opérateur, ou catégorie d'opérateurs
    member_of        text,                      -- si renseigné : `name` est un membre de cette catégorie
    statut           text,
    mission          text,
    programme_code   integer,
    programme_label  text,
    unique (document_id, row_no)
);
create index if not exists operateurs_plf_name_idx on operateurs_plf (name);

-- Faits extraits des documents (crédits alloués, emplois). Un fait = une valeur, traçable à sa page.
-- `excerpt` est la ligne source recopiée ; elle est vérifiée mécaniquement contre le texte de la page.
create table if not exists faits_operateurs (
    id             bigserial primary key,
    document_id    bigint not null,
    page_no        integer not null,
    operateur      text not null,               -- nom tel qu'écrit dans le document (rapprochement : étape 3)
    programme_code integer,
    metric         text not null check (metric in
                     ('credits_ae','credits_cp','etpt_sous_plafond','etpt_hors_plafond')),
    nature         text,
    period         text not null check (period in ('LFI 2025','PLF 2026')),
    value          numeric not null,
    unit           text not null check (unit in ('EUR','ETPT')),
    excerpt        text not null,
    foreign key (document_id, page_no) references pages (document_id, page_no) on delete cascade
);
create unique index if not exists faits_operateurs_uniq on faits_operateurs
    (document_id, page_no, operateur, coalesce(programme_code, -1), metric, coalesce(nature, ''), period);

create table if not exists missions_operateurs (
    document_id bigint not null,
    page_no     integer not null,
    operateur   text not null,
    summary     text not null,
    excerpt     text not null,
    primary key (document_id, page_no, operateur),
    foreign key (document_id, page_no) references pages (document_id, page_no) on delete cascade
);

-- Traçabilité de la méthode : lecture directe (découpe unique) ou levée d'ambiguïté par contrainte de somme.
alter table faits_operateurs add column if not exists method text not null default 'lecture';

-- Référentiel des organismes (étape 3). `slug` est l'identifiant stable et partageable.
create table if not exists organismes (
    id                 bigserial primary key,
    slug               text not null unique,
    name               text not null,            -- libellé tel qu'écrit dans la source
    short_name         text,                     -- sigle, s'il en existe un
    kind               text not null check (kind in ('operateur','categorie','hors_liste_plf')),
    statut             text,
    parent_id          bigint references organismes (id),   -- catégorie d'appartenance
    mission            text,                     -- mission budgétaire chef de file
    programme_code     integer,
    programme_label    text,
    source_document_id bigint references documents (id),
    source_row         integer                   -- ligne du CSV source (traçabilité)
);

-- Toutes les graphies rencontrées dans les documents, rattachées à un organisme.
create table if not exists organisme_alias (
    alias        text primary key,
    organisme_id bigint not null references organismes (id) on delete cascade,
    method       text not null,                  -- exact | sigle+nom | nom | sigle | inclusion | similarite | manuel | cree
    confidence   real not null
);

alter table faits_operateurs add column if not exists organisme_id bigint references organismes (id);
alter table missions_operateurs add column if not exists organisme_id bigint references organismes (id);

-- Programmes budgétaires (nœuds financeurs). Sections lues dans les pages-séparateurs des PAP.
create table if not exists programmes (
    code        integer primary key,
    title       text not null,
    mission     text,                              -- mission budgétaire (grand ensemble)
    document_id bigint not null references documents (id),
    start_page  integer not null                   -- page où débute la section du programme
);

-- Flux financier programme -> organisme, une ligne par (programme financeur, organisme, nature).
-- Chaque montant est tracé jusqu'aux faits sources ; une cellule non documentée reste NULL.
create table if not exists flux_financiers (
    id               bigserial primary key,
    programme_code   integer not null references programmes (code),   -- programme FINANCEUR (page du tableau)
    organisme_id     bigint not null references organismes (id),
    nature           text not null,
    chef_de_file     integer,                                          -- code (Pxxx) de la ligne d'opérateur
    ae_lfi_2025      numeric, cp_lfi_2025 numeric,
    ae_plf_2026      numeric, cp_plf_2026 numeric,                     -- euros
    document_id      bigint not null,
    page_no          integer not null,
    fact_ids         bigint[] not null,
    unique (programme_code, organisme_id, nature)
);

-- Vue de lecture : flux 2026 en M€ avec les libellés (programme financeur -> organisme).
create or replace view v_flux_2026 as
select f.id, p.code as programme, p.title as programme_titre, p.mission,
       o.slug, o.name as organisme, o.kind, f.nature, f.chef_de_file,
       round(f.cp_plf_2026 / 1e6, 3) as cp_meur, round(f.ae_plf_2026 / 1e6, 3) as ae_meur,
       round(f.cp_lfi_2025 / 1e6, 3) as cp_lfi_2025_meur, f.document_id, f.page_no
from flux_financiers f
join programmes p on p.code = f.programme_code
join organismes o on o.id = f.organisme_id;

-- Rémunérations : somme des dix plus importantes rémunérations brutes totales par opérateur (jaune, k€).
create table if not exists remunerations_operateurs (
    id            bigserial primary key,
    document_id   bigint not null,
    page_no       integer not null,
    operateur     text not null,                  -- nom tel qu'écrit dans le jaune
    statut        text,
    annee         integer not null,
    montant_keur  numeric not null,
    excerpt       text not null,                  -- ligne source vérifiée dans la page
    organisme_id  bigint references organismes (id),
    foreign key (document_id, page_no) references pages (document_id, page_no) on delete cascade,
    unique (document_id, page_no, operateur, annee)
);

-- Observations des organes de contrôle (Cour des comptes, Sénat) sur un organisme.
-- `excerpt` est recopié mot pour mot de la page ; le résumé ne peut contenir aucun chiffre absent de l'extrait.
create table if not exists observations_controle (
    id           bigserial primary key,
    organisme_id bigint not null references organismes (id),
    document_id  bigint not null,
    page_no      integer not null,
    kind         text not null check (kind in ('dysfonctionnement','redondance','recommandation','alerte','constat')),
    summary      text not null,
    excerpt      text not null,
    foreign key (document_id, page_no) references pages (document_id, page_no) on delete cascade,
    unique (organisme_id, document_id, page_no, excerpt)
);

-- Crédits d'un programme (récapitulation par programme et action, PAP) : total AE/CP, LFI 2025 et PLF 2026 (en euros).
create table if not exists credits_programmes (
    programme_code integer primary key references programmes(code),
    ae_lfi_2025 numeric, ae_plf_2026 numeric, cp_lfi_2025 numeric, cp_plf_2026 numeric,
    methode text not null,            -- variation | egalite
    document_id bigint not null references documents(id),
    page_no integer not null
);

-- Crédits votés par la loi de finances pour 2026 (état B, texte définitif), en euros. programme_code NULL : ligne de
-- total d'une mission, ou programme d'une mission absente de la carte (pouvoirs publics).
create table if not exists credits_lfi_2026 (
    id             bigserial primary key,
    mission        text not null,           -- intitulé imprimé dans la loi
    mission_carte  text,                    -- mission de la carte (programmes.mission), NULL si absente
    libelle        text not null,
    programme_code integer references programmes(code) unique,
    est_programme  boolean not null,
    ae numeric not null, cp numeric not null,
    document_id bigint not null references documents(id),
    page_no integer not null
);

-- Taxes affectées versées aux opérateurs (jaune « Opérateurs de l'État », tableau p. 66), en euros.
create table if not exists taxes_affectees (
    organisme_id bigint not null references organismes(id),
    annee integer not null,           -- 2025 (prévision) ou 2026 (PLF)
    montant numeric not null,
    operateur text not null,
    document_id bigint not null,
    page_no integer not null,
    excerpt text not null,
    primary key (organisme_id, annee),
    foreign key (document_id, page_no) references pages(document_id, page_no) on delete cascade
);

-- Tutelle (ministère ou autorité de tutelle) d'un organisme, telle qu'écrite dans une phrase d'un document du corpus.
create table if not exists tutelles (
    id bigserial primary key,
    organisme_id bigint not null references organismes(id),
    tutelle text not null,            -- libellé tel qu'écrit dans l'extrait (ex. « ministère de l'Intérieur »)
    excerpt text not null,
    document_id bigint not null,
    page_no integer not null,
    foreign key (document_id, page_no) references pages(document_id, page_no) on delete cascade,
    unique (organisme_id, tutelle)
);

-- Tutelle ramenée à des ministères « par domaine » (les gouvernements renomment les ministères : le libellé brut
-- de `tutelles` reste la référence, ceci n'en est qu'une normalisation documentée dans referentiel/ministeres.csv).
create table if not exists tutelles_ministeres (
    tutelle_id bigint not null references tutelles(id) on delete cascade,
    ministere text not null,
    primary key (tutelle_id, ministere)
);

-- Ventilation des crédits d'un programme par titre (nature de dépense), PLF 2026, en euros (récapitulation par titre).
create table if not exists credits_programmes_titres (
    programme_code integer not null references programmes(code),
    titre integer not null,           -- 1 à 7 (2 personnel, 3 fonctionnement, 5 investissement, 6 intervention, 7 opérations financières…)
    libelle text not null,            -- tel qu'écrit dans le PAP
    ae_plf_2026 numeric, cp_plf_2026 numeric, cp_lfi_2025 numeric,
    document_id bigint not null, page_no integer not null,
    primary key (programme_code, titre)
);

-- Destination des dépenses d'intervention (titre 6) par catégorie de bénéficiaires, par programme (PAP), en euros.
create table if not exists credits_interventions (
  programme_code integer not null references programmes(code),
  categorie integer not null,
  libelle text not null,
  cp_lfi_2025 numeric,
  cp_plf_2026 numeric,
  document_id bigint not null,
  page_no integer not null,
  primary key (programme_code, categorie)
);

-- Grands ensembles hors budget de l'État (Sécurité sociale, collectivités) : lignes sourcées (PLFSS 2026, rapport sur les finances locales).
create table if not exists ensemble_lignes (
  ensemble text not null,          -- 'secu' | 'collectivites'
  section text not null,           -- ex. 'charges_branche', 'transferts_etat'
  libelle text not null,
  valeur_meur numeric not null,    -- en M€
  annee integer not null,
  document_id bigint not null references documents(id),
  page_no integer not null,
  extrait text not null,
  primary key (ensemble, section, libelle, annee)
);

-- Impositions affectées à la Sécurité sociale (PLFSS 2026, annexe 3, tableau 31) : une ligne par cellule de montant ;
-- plusieurs libellés quand le document fusionne la cellule. Montant null : cellule vide dans le document.
create table if not exists impositions_affectees (
  rang integer primary key,        -- ordre du tableau
  libelles text[] not null,
  categorie text not null,
  recouvrement text not null,
  m2026 numeric,                   -- M€, prévision 2026
  m2025 numeric,                   -- M€, prévision 2025
  document_id bigint not null references documents(id),
  page_no integer not null,
  extrait text not null
);

-- Actions et sous-actions des programmes (PAP 2026, tableau « Éléments de synthèse du programme »), en euros,
-- avec le passage de présentation tiré de « Justification par action ».
create table if not exists actions_programmes (
    programme_code integer not null references programmes(code),
    code text not null,               -- « 03 » (action) ou « 03.31 » (sous-action)
    libelle text not null,
    ae_t2 numeric, ae_autres numeric, ae numeric,
    cp_t2 numeric, cp_autres numeric, cp numeric,
    document_id bigint not null, page_no integer not null,
    description text, description_page integer, description_tronquee boolean not null default false,
    primary key (programme_code, code)
);

-- Indicateurs de performance des programmes (RAP : objectif, indicateur, sous-indicateur ; réalisations, cible et
-- appréciation telles que publiées par le ministère). Source : page du tableau dans le RAP si on la retrouve, sinon
-- le jeu de données lui-même (page_no nulle).
create table if not exists indicateurs_performance (
    annee integer not null,             -- exercice du RAP
    programme_code integer not null,
    objectif_code text not null,        -- « P105-1 »
    objectif text not null,
    indicateur_code text not null,      -- « P105-1-2 »
    indicateur text not null,
    sous_indicateur text not null default '',
    unite text,
    sens text,                          -- « Hausse », « Baisse », « Stabilité » (évolution souhaitée)
    realise_n2 text, realise_n1 text,   -- réalisations des deux exercices précédents
    cible text, realise text,           -- cible et réalisation de l'exercice
    atteinte text,                      -- appréciation publiée : « cible atteinte », « amélioration », …
    cible_suivante text,
    document_id bigint not null references documents(id),
    page_no integer,
    primary key (annee, indicateur_code, sous_indicateur)
);

-- Observations des notes d'exécution budgétaire de la Cour des comptes sur une mission ou un programme (même règle que
-- `observations_controle` : extrait mot pour mot, résumé sans chiffre nouveau). Une seule cible par ligne.
create table if not exists observations_budget (
    id             bigserial primary key,
    mission        text,               -- nom de la mission, tel que dans `programmes.mission`
    programme_code integer references programmes (code),
    document_id    bigint not null,
    page_no        integer not null,
    kind           text not null check (kind in ('dysfonctionnement','redondance','recommandation','alerte','constat')),
    summary        text not null,
    excerpt        text not null,
    foreign key (document_id, page_no) references pages (document_id, page_no) on delete cascade,
    check ((mission is null) <> (programme_code is null))
);
create unique index if not exists observations_budget_unique
    on observations_budget (document_id, page_no, md5(excerpt), coalesce(mission, ''), coalesce(programme_code, 0));
