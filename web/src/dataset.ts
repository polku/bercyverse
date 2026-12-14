// Données réelles exportées par le pipeline (`uv run bercyverse export-graph`).
// Hiérarchie de la loi de finances : État -> mission -> programme -> [catégorie ->] organisme.
// Montants en M€, exercice 2026 (PLF) ; LFI 2025 conservée en comparaison. Un montant absent = non documenté.

export type Kind = 'root' | 'mission' | 'programme' | 'categorie' | 'operateur' | 'ensemble' | 'branche' | 'ressource' | 'recette' | 'imposition' | 'poste' | 'groupe' | 'dette' | 'hors_liste_plf'

/** Subvention d'équilibre de l'État à un régime spécial, rattachée à l'action de programme qui la paie. */
export interface VersementSecu {
  regime: string
  meur: number
  doc: number
  page: number
  extrait: string
  programme: string
  action: string
  action_libelle: string
  action_cp: number
  action_doc: number
  action_page: number
}

/** Imposition affectée à la Sécurité sociale (tableau 31) ; plusieurs libellés quand le document fusionne la cellule du montant. */
export interface ImpositionSecu {
  libelles: string[]
  categorie: string
  recouvrement: string
  m2026: number | null
  m2025: number | null
  doc: number
  page: number
  extrait: string
}

export interface Financement {
  programme: number
  nature: string
  ae26: number | null
  cp26: number | null
  ae25: number | null
  cp25: number | null
  doc: number
  page: number
}

export interface Beneficiaire {
  organisme: string
  nature: string
  cp26: number | null
  doc: number
  page: number
}

export interface Controle {
  kind: 'dysfonctionnement' | 'redondance' | 'recommandation' | 'alerte' | 'constat'
  summary: string
  excerpt: string
  doc: number
  page: number
}

export interface Personnel {
  [metric: string]: { doc: number; page: number; lfi25?: number; plf26?: number }
}

export interface Detail {
  statut?: string | null
  /** Site officiel d'un organisme, d'après Wikidata (source collaborative, appariement strict par nom). */
  site?: { url: string; label: string; qid: string; source: string } | null
  /** Description de mission recopiée mot pour mot d'une page du site de l'organisme (absente des documents budgétaires). */
  mission_site?: { texte: string; page: string; origine: string } | null
  /** missions et programmes : résumé rédigé automatiquement + extrait mot pour mot du PAP */
  description?: { resume: string; extrait: string; doc: number; page: number } | null
  sigle?: string | null
  /** Rattachement corrigé : le CSV de la liste des opérateurs se trompe, le jaune PDF (doc, page) fait foi. */
  rattachement_corrige?: { doc: number; page: number } | null
  programme?: number | null
  categorie?: string | null
  nb_membres?: number
  liste_plf?: boolean
  mission?: { texte: string; doc: number; page: number } | string | null
  personnel?: Personnel | null
  remuneration?: { doc: number; annees: Record<string, { keur: number; page: number }> } | null
  controles?: Controle[] | null
  /** Financement public (CP + taxes affectées 2026) par ETPT 2026, avec position parmi les organismes comparables. */
  ratio?: { keur_par_etpt: number; etpt: number; budget: number; percentile: number; x_mediane: number } | null
  /** Tutelle(s) telle(s) qu'écrite(s) dans un document du corpus (jamais déduite). */
  tutelles?: { tutelle: string; excerpt: string; doc: number; page: number; ministeres: string[] }[] | null
  /** Taxes affectées (M€) : prévision 2025 et PLF 2026, hors programmes budgétaires. */
  taxes_affectees?: { ta25?: number | null; ta26?: number | null; doc: number; page: number } | null
  financements?: Financement[]
  beneficiaires?: Beneficiaire[]
  code?: number
  titre?: string
  documente?: boolean
  source?: { doc: number; page: number } | null
  synthetique?: boolean
  /** Sécurité sociale / collectivités : lignes sourcées (PLFSS 2026, rapport sur les finances locales), en M€. */
  ensemble?: {
    branches?: { nom: string; charges: number; prestations: number; produits: number; resultat: number }[]
    total?: { charges: number; produits?: number; resultat: number; doc: number; page: number; extrait: string }
    recu_etat?: { meur: number; doc: number; page: number; extrait: string }
    transferts?: { groupe: string; libelle: string; meur: number; doc: number; page: number; extrait: string }[]
    ondam?: { libelle: string; meur: number; doc: number; page: number; extrait: string }[] | null
    retraites_cor?: { libelle: string; meur: number; annee: number; doc: number; page: number; extrait: string }[] | null
    agirc_arrco?: { libelle: string; meur: number; annee: number; doc: number; page: number; extrait: string }[] | null
    ondam_economies?: { section: string; libelle: string; meur: number; doc: number; page: number; extrait: string }[] | null
    niveaux?: { code: string; nom: string; annee: number; doc: number; page: number; extrait: string; fonctionnement: number; personnel: number; intervention: number; concours: number; investissement: number; total: number }[] | null
    fonctions?: { code: string; nom: string; annee: number; doc: number; page: number; groupes: { groupe: string; meur: number; extrait: string }[] }[] | null
    soldes_cn?: { libelle: string; meur: number; doc: number; page: number; extrait: string }[] | null
    depenses_apul?: { meur: number; annee: number; doc: number; page: number; extrait: string }
    /** Loi votée (LFSS 2026 définitive) : totaux par branche et ONDAM. La carte, elle, repose sur le projet. */
    vote?: {
      branches: ({ nom: string } & VoteBranche)[]
      total: VoteBranche
      ondam: { libelle: string; meur: number; doc: number; page: number; extrait: string }[]
    } | null
  } | null
  /** Branche de la Sécurité sociale : toutes les lignes du tableau 5 de l'annexe 3 du PLFSS 2026 (M€), arbre par `parent`. */
  branche?: {
    nom: string
    lignes: { code: string; libelle: string; parent: string | null; meur: number; doc: number; page: number; extrait: string }[]
    vote?: VoteBranche | null
  } | null
  /** Recette de la Sécurité sociale (tableau 5, produits) : total régimes de base et part de chaque branche (M€). */
  recette?: {
    code: string
    libelle: string
    ile: 'prelevements' | 'etat'
    meur: number
    doc: number
    page: number
    extrait: string
    branches: { id: string; nom: string; meur: number }[]
  } | null
  /** Île de financement de la Sécurité sociale (prélèvements affectés, ou État). */
  ressource?: { ile: 'prelevements' | 'etat'; regimes?: VersementSecu[]; impositions?: ImpositionSecu[] } | null
  /** Imposition affectée à la Sécurité sociale (tableau 31 de l'annexe 3), une montagne de l'île des prélèvements. */
  imposition?: ImpositionSecu | null
  /** Poste de dépense de la Sécurité sociale (ex. sous-objectif de l'ONDAM). */
  poste?: { libelle: string; meur: number; doc: number; page: number; extrait: string; cadre: string; sens?: 'recette'; rattachement?: { page: number; citation: string }; programme?: string; action?: string; action_libelle?: string } | null
  /** Groupe de lignes (catégorie d'impositions, ONDAM…) : un territoire sur la carte. */
  groupe?: { source: string; doc?: number; page?: number; total?: number } | null
  dette?: DetteSociale | null
  /** Programme : subventions d'équilibre aux régimes spéciaux qu'il verse (tableau 17 de l'annexe 3 du PLFSS 2026). */
  versements_secu?: (VersementSecu & { cible: string })[] | null
  /** Programme : nombre d'indicateurs du RAP et décompte des appréciations publiées (« cible atteinte »…). */
  performance?: { annee: number; n: number; atteinte: Record<string, number>; manquee_deux_ans: number } | null
  /** Programme : crédits totaux (récapitulation du PAP), en M€. Absent = non extrait. */
  credits?: { ae26: number | null; cp26: number | null; ae25: number | null; cp25: number | null; doc: number; page: number } | null
  /** Programme ou mission : crédits votés par la loi de finances pour 2026 (états B, C, D), en M€. */
  vote?: { ae: number; cp: number; doc: number; page: number } | null
  /** Programme : part versée aux opérateurs documentés (somme des flux), en M€. */
  verse_operateurs?: number | null
  /** Programme : crédits de paiement 2026 par titre (nature de dépense), en M€. */
  ventilation?: { titre: number; libelle: string; cp25: number | null; cp26: number | null; doc: number; page: number }[] | null
  /** Mission / racine : somme des ventilations des programmes ventilés. */
  ventilation_agregee?: { titre: number; cp26: number }[] | null
  /** Programme : destination des dépenses d'intervention (titre 6) par catégorie de bénéficiaires, en M€. */
  interventions?: { categorie: number; libelle: string; cp26: number | null; doc: number; page: number }[] | null
  /** Mission / racine : somme des destinations des programmes concernés. */
  interventions_agregees?: { categorie: number; libelle: string; cp26: number }[] | null
  /** Mission / racine : programmes dont le total est chiffré, sur le nombre de programmes. */
  couverture?: { programmes: number; chiffres: number; ventiles?: number }
}

/** Chaque monde a sa carte : l'État (racine « etat ») et la Sécurité sociale (racine « secu »). */
export type Monde = 'etat' | 'secu'

export interface DNode {
  id: string
  name: string
  kind: Kind
  monde?: Monde
  /** carte : capitale d'une presqu'île, reliée par un isthme à l'île de cette capitale */
  isthme?: string
  territory: string
  parent: string | null
  depth: number
  x: number
  y: number
  /** Position sur la carte (îles) ; x, y = disposition du graphe. */
  cx?: number
  cy?: number
  size: number
  budget?: number | null
  detail: Detail
}

export interface DEdge {
  s: string
  t: string
  kind: 'hier' | 'flux'
  amount?: number
  natures?: string[]
}

export interface Territory {
  id: string
  name: string
  color: string
}

/** Ministère « par domaine » : liste annexe, hors graphe (les libellés des documents sont conservés dans `tutelle`). */
export interface Ministere {
  id: string
  name: string
  organismes: { organisme: string; tutelle: string; doc: number; page: number }[]
}

export interface StatsRatio {
  n: number
  mediane: number
  moyenne: number
  p25: number
  p75: number
  p90: number
}

/** Passage d'un rapport indiquant que plusieurs organismes se recoupent (extrait mot pour mot). */
export interface Redondance {
  organismes: string[]
  summary: string
  excerpt: string
  doc: number
  page: number
}

export interface Dataset {
  redondances?: Redondance[]
  ministeres: Ministere[]
  stats_ratio?: StatsRatio | null
  root: string
  territories: Territory[]
  documents: Record<string, { title: string; url: string; date?: string }>
  nodes: DNode[]
  edges: DEdge[]
}

export const KIND_LABEL: Record<Kind, string> = {
  root: 'Racine (synthétique)',
  mission: 'Mission budgétaire',
  programme: 'Programme budgétaire',
  categorie: 'Catégorie d’opérateurs',
  operateur: 'Opérateur de l’État',
  hors_liste_plf: 'Hors liste des opérateurs PLF 2026',
  ensemble: 'Ensemble hors budget de l’État',
  branche: 'Branche de la Sécurité sociale',
  ressource: 'Financement de la Sécurité sociale',
  recette: 'Recette de la Sécurité sociale',
  imposition: 'Imposition affectée à la Sécurité sociale',
  poste: 'Poste de dépense de la Sécurité sociale',
  groupe: 'Groupe de lignes de la Sécurité sociale',
  dette: 'Déficits accumulés de la Sécurité sociale',
}

/** Tableau d'équilibre voté (LFSS 2026), une branche ou le total des régimes de base (M€). */
export interface VoteBranche { recettes: number; depenses: number; solde: number; doc: number; page: number; extrait: string }
/** Montant cité dans un document (une ligne de la fiche « Dette sociale »). */
export interface LigneSourcee { libelle: string; meur: number; annee: number; doc: number; page: number; extrait: string }
/** Dette sociale : le déficit de l'année, la dette portée par l'ACOSS, l'amortissement par la CADES. */
export interface DetteSociale {
  deficit: { meur: number; annee: number; doc: number; page: number; extrait: string }
  deficit_vote?: { meur: number; annee: number; doc: number; page: number; extrait: string } | null
  acoss: LigneSourcee[]
  acoss_2026: LigneSourcee[]
  acoss_autre: LigneSourcee[]
  cades: LigneSourcee[]
  cades_ressources: LigneSourcee[]
  cades_annexe3: LigneSourcee[]
  /** chiffres constatés après coup (Sénat, juin 2026) */
  acoss_constat: LigneSourcee[]
  acoss_tresorerie: LigneSourcee[]
  /** ce que la loi votée (LFSS 2026) a ajouté au projet */
  lfss: LigneSourcee[]
}

export async function loadDataset(): Promise<Dataset> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/graph.json`)
  if (!res.ok) throw new Error(`graph.json introuvable (${res.status}). Lancez : cd pipeline && uv run bercyverse export-graph`)
  return (await res.json()) as Dataset
}

/** Action (« 03 ») ou sous-action (« 03.31 ») d'un programme : montants du tableau de synthèse du PAP, en M€. */
export interface ActionProg {
  code: string
  libelle: string
  ae: number | null
  cp: number | null
  cp_t2: number | null
  doc: number
  page: number
  description?: string
  description_page?: number
  tronque?: boolean
}
/** Par identifiant de programme (« p144 »). */
export type Actions = Record<string, ActionProg[]>

let actionsP: Promise<Actions | null> | null = null
/** Fichier à part, chargé après la carte ; null s'il manque (la fiche et la recherche s'en passent). */
export function loadActions(): Promise<Actions | null> {
  actionsP ??= fetch(`${import.meta.env.BASE_URL}data/actions.json`)
    .then((r) => (r.ok ? (r.json() as Promise<Actions>) : null))
    .catch(() => null)
  return actionsP
}

/** Indicateur de performance d'un programme (RAP), tel que publié par le ministère. page nulle = source : le jeu de données. */
export interface IndicateurPerf {
  annee: number
  objectif: string
  indicateur: string
  sous_indicateur: string | null
  unite: string | null
  sens: string | null
  realise_n2: string | null
  realise_n1: string | null
  cible: string | null
  realise: string | null
  atteinte: string | null
  cible_suivante: string | null
  doc: number
  page: number | null
  /** même indicateur l'année précédente (absent si non rapproché) */
  precedent?: { cible: string | null; realise: string | null; atteinte: string | null; doc: number; page: number | null }
}

/** Cible non atteinte selon l'appréciation publiée (avec ou sans amélioration). */
export const manquee = (a: string | null | undefined) => a === 'amélioration' || a === 'absence amélioration'

let perfP: Promise<Record<string, IndicateurPerf[]> | null> | null = null
/** Indicateurs par programme (« p105 ») ; chargé à l'ouverture d'une fiche de programme. */
export function loadPerformance(): Promise<Record<string, IndicateurPerf[]> | null> {
  perfP ??= fetch(`${import.meta.env.BASE_URL}data/performance.json`)
    .then((r) => (r.ok ? (r.json() as Promise<Record<string, IndicateurPerf[]>>) : null))
    .catch(() => null)
  return perfP
}

let textesP: Promise<Record<string, string> | null> | null = null
/** Texte complet des actions dont la fiche ne montre que le début, par « p216#05 » ; chargé à la demande (≈ 1 Mo). */
export function loadTextesActions(): Promise<Record<string, string> | null> {
  textesP ??= fetch(`${import.meta.env.BASE_URL}data/actions_textes.json`)
    .then((r) => (r.ok ? (r.json() as Promise<Record<string, string>>) : null))
    .catch(() => null)
  return textesP
}

export const CONTROLE_LABEL: Record<Controle['kind'], string> = {
  dysfonctionnement: 'Dysfonctionnement',
  redondance: 'Redondance',
  recommandation: 'Recommandation',
  alerte: 'Alerte',
  constat: 'Constat',
}

export const TITRE_LABEL: Record<number, string> = {
  1: 'Dotations des pouvoirs publics',
  2: 'Dépenses de personnel',
  3: 'Dépenses de fonctionnement',
  4: 'Charge de la dette',
  5: 'Dépenses d’investissement',
  6: 'Dépenses d’intervention',
  7: 'Opérations financières',
}

export const TITRE_COLOR: Record<number, string> = {
  1: '#8b95ad', 2: '#6aa3e8', 3: '#e0b84c', 4: '#e5645a', 5: '#7fd1a0', 6: '#c58af0', 7: '#8fa0b8',
}

export const CATEGORIE_COLOR: Record<number, string> = {
  61: '#e5a35a', 62: '#5ab0e5', 63: '#7fd1a0', 64: '#c58af0', 65: '#e5645a', 66: '#8fa0b8',
}

export const fmtM = (m?: number | null): string =>
  m === undefined || m === null
    ? 'non documenté'
    : Math.abs(m) >= 1000
      ? `${(m / 1000).toLocaleString('fr-FR', { maximumFractionDigits: 2 })} Md€`
      : `${m.toLocaleString('fr-FR', { maximumFractionDigits: 2 })} M€`

/** Lien vers la page exacte du document source (visionneuse PDF du navigateur). */
export const sourceUrl = (ds: Dataset, doc: number, page: number): string =>
  `${ds.documents[String(doc)]?.url ?? '#'}#page=${page}`
