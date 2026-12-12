// Lexique : définitions d'usage budgétaire (LOLF, annexes du projet de loi de finances), rédigées pour le grand public.
// Ce ne sont pas des données extraites des documents : ce sont des explications de vocabulaire. Les chiffres, eux, sont
// toujours sourcés dans les fiches.

export interface Entree {
  id: string
  terme: string
  /** définition courte, affichée en infobulle */
  court: string
  /** précisions affichées dans le lexique */
  detail?: string
  voir?: string[]
}

export const GLOSSAIRE: Entree[] = [
  {
    id: 'etpt',
    terme: 'ETPT — équivalent temps plein travaillé',
    court: 'Nombre d’agents compté en tenant compte de leur temps de travail et de leur durée de présence dans l’année.',
    detail:
      'Un agent à temps plein présent toute l’année compte 1 ETPT. Un agent à mi-temps présent six mois compte 0,25 ETPT. ' +
      'C’est l’unité des plafonds d’emplois votés par le Parlement. Ce n’est donc pas un nombre de personnes : ' +
      'un organisme peut compter plus de personnes physiques que d’ETPT.',
    voir: ['sous_plafond', 'hors_plafond'],
  },
  {
    id: 'sous_plafond',
    terme: 'ETPT sous plafond',
    court: 'Emplois de l’organisme comptés dans le plafond d’emplois voté par le Parlement.',
    detail:
      'Chaque loi de finances fixe, pour l’ensemble des opérateurs d’un programme, un plafond d’emplois exprimé en ETPT. ' +
      'Les emplois « sous plafond » sont ceux qui entrent dans ce plafond : c’est la mesure officielle de la taille ' +
      'de l’organisme du point de vue du budget de l’État. Les deux colonnes affichées sont la LFI 2025 puis le PLF 2026.',
    voir: ['etpt', 'hors_plafond', 'lfi', 'plf'],
  },
  {
    id: 'hors_plafond',
    terme: 'ETPT hors plafond',
    court: 'Emplois de l’organisme qui ne sont pas comptés dans le plafond d’emplois voté.',
    detail:
      'Il s’agit d’emplois non soumis au plafond, par exemple ceux financés par des ressources propres de l’organisme ' +
      '(contrats de recherche, recettes commerciales…) ou certaines catégories comme les contrats aidés et les apprentis, ' +
      'que le jaune budgétaire détaille à part. Ils s’ajoutent aux emplois sous plafond.',
    voir: ['sous_plafond', 'etpt'],
  },
  {
    id: 'ae',
    terme: 'AE — autorisations d’engagement',
    court: 'Montant maximal que l’État peut s’engager juridiquement à dépenser (contrats, commandes, subventions décidées).',
    detail:
      'Une AE couvre la totalité d’un engagement, même si le paiement s’étale sur plusieurs années. ' +
      'Pour un investissement pluriannuel, les AE sont donc ouvertes en une fois, alors que les paiements suivent plus tard.',
    voir: ['cp'],
  },
  {
    id: 'cp',
    terme: 'CP — crédits de paiement',
    court: 'Montant maximal que l’État peut effectivement payer pendant l’année.',
    detail:
      'C’est la mesure de l’argent qui sort réellement dans l’année, et celle que ce site utilise pour dimensionner les ' +
      'nœuds et les flux. Les AE annoncent les engagements, les CP les paiements.',
    voir: ['ae'],
  },
  {
    id: 'lfi',
    terme: 'LFI — loi de finances initiale',
    court: 'Budget de l’année tel qu’il a été voté par le Parlement (ici 2025).',
    voir: ['plf'],
  },
  {
    id: 'plf',
    terme: 'PLF — projet de loi de finances',
    court: 'Budget proposé par le gouvernement au Parlement pour l’année suivante (ici 2026).',
    detail:
      'Les chiffres 2026 de ce site sont ceux du projet déposé : ils peuvent être modifiés par les amendements puis ' +
      'par le vote final. Une fois voté, le texte devient la LFI 2026.',
    voir: ['lfi', 'pap'],
  },
  {
    id: 'pap',
    terme: 'PAP — projet annuel de performances',
    court: 'Annexe du projet de loi de finances qui détaille, pour chaque mission, les crédits, les emplois et les opérateurs.',
    detail:
      'Un PAP existe pour chaque mission du budget. C’est la source principale des montants par programme et par opérateur. ' +
      'Chaque montant de ce site renvoie à la page exacte du PAP.',
    voir: ['mission', 'programme'],
  },
  {
    id: 'jaune',
    terme: 'Jaune budgétaire « Opérateurs de l’État »',
    court: 'Annexe du projet de loi de finances qui recense tous les opérateurs de l’État : emplois, rémunérations, taxes affectées.',
    detail: 'Les « jaunes » sont des annexes thématiques du budget, ainsi nommées d’après la couleur de leur couverture.',
    voir: ['operateur', 'taxe_affectee'],
  },
  {
    id: 'mission',
    terme: 'Mission',
    court: 'Grand ensemble du budget de l’État regroupant plusieurs programmes (ex. « Recherche et enseignement supérieur »).',
    detail: 'Sur ce site, chaque mission est un grand territoire coloré du graphe.',
    voir: ['programme'],
  },
  {
    id: 'programme',
    terme: 'Programme',
    court: 'Unité de vote du budget : un ensemble de crédits destinés à une politique publique, placé sous la responsabilité d’un ministère.',
    detail:
      'Les programmes sont découpés en actions. Un programme finance des opérateurs, mais aussi des dépenses de personnel ' +
      'de l’État, des aides directes aux particuliers, etc. : la part versée aux opérateurs n’est donc qu’une fraction de ses crédits.',
    voir: ['mission', 'operateur', 'action'],
  },
  {
    id: 'action',
    terme: 'Action, sous-action',
    court: 'Subdivision d’un programme qui dit à quoi servent ses crédits (ex. « Renseignement extérieur » dans le programme 144).',
    detail:
      'Le Parlement vote les crédits par programme ; la répartition entre actions est indicative et le responsable du ' +
      'programme peut la modifier en cours d’année. Certaines actions sont elles-mêmes découpées en sous-actions. ' +
      'Les montants affichés sont ceux du projet annuel de performances, personnel compris.',
    voir: ['programme', 'pap'],
  },
  {
    id: 'operateur',
    terme: 'Opérateur de l’État',
    court: 'Organisme distinct de l’État qui exerce une mission de service public, est contrôlé par lui et financé en majorité par des fonds publics.',
    detail:
      'Agences, établissements publics, universités, associations subventionnées… Leur liste officielle est publiée chaque année ' +
      'dans le jaune budgétaire. Un organisme financé par l’État qui n’y figure pas n’est pas un « opérateur » au sens budgétaire.',
    voir: ['tutelle', 'jaune'],
  },
  {
    id: 'categorie',
    terme: 'Catégorie d’opérateurs',
    court: 'Regroupement d’opérateurs semblables que le PAP finance en bloc (ex. « Universités et assimilés », « ARS »).',
    detail:
      'Pour ces groupes, le PAP ne donne qu’un montant global. Le site affiche alors celui du groupe, sans le répartir ' +
      'entre les membres, car aucune clé de répartition n’est publiée.',
  },
  {
    id: 'tutelle',
    terme: 'Tutelle',
    court: 'Autorité (ministère, autre organisme) qui contrôle un organisme et en oriente l’action.',
    detail:
      'Sur ce site, la tutelle n’est affichée que lorsqu’une phrase d’un document officiel collecté la mentionne ; elle est alors ' +
      'recopiée telle quelle, avec sa source. Sinon la fiche indique « non relevée » : cela ne veut pas dire qu’il n’y en a pas.',
  },
  {
    id: 'epa',
    terme: 'EPA — établissement public administratif',
    court: 'Établissement public chargé d’une mission de service public administratif, financé surtout par des subventions.',
  },
  {
    id: 'epic',
    terme: 'EPIC — établissement public industriel et commercial',
    court: 'Établissement public dont l’activité ressemble à celle d’une entreprise (vente de biens ou de services), avec des recettes propres importantes.',
  },
  {
    id: 'epscp',
    terme: 'EPSCP — établissement public à caractère scientifique, culturel et professionnel',
    court: 'Statut des universités et de plusieurs grandes écoles.',
  },
  {
    id: 'gip',
    terme: 'GIP — groupement d’intérêt public',
    court: 'Structure associant plusieurs partenaires publics (et parfois privés) pour mener ensemble une mission d’intérêt général.',
  },
  {
    id: 'scsp',
    terme: 'Subvention pour charges de service public',
    court: 'Subvention versée par un programme à un opérateur pour financer son fonctionnement courant, personnel compris.',
    detail: 'C’est la forme de financement la plus courante. Elle se distingue des dotations en fonds propres et des subventions d’investissement.',
  },
  {
    id: 'taxe_affectee',
    terme: 'Taxe affectée',
    court: 'Recette fiscale dont le produit est attribué directement à un organisme, sans passer par un programme du budget de l’État.',
    detail:
      'Les taxes affectées s’ajoutent aux crédits de paiement. Le jaune retient le montant après plafonnement. ' +
      'Elles sont indiquées à part dans les fiches : elles ne sont pas incluses dans les crédits de paiement.',
    voir: ['jaune', 'cp'],
  },
  {
    id: 'fdc_adp',
    terme: 'FdC et AdP — fonds de concours et attributions de produits',
    court: 'Recettes extérieures (dons, participations, produits de services) qui s’ajoutent aux crédits votés d’un programme.',
    detail: 'Les montants de ce site sont ceux avant fonds de concours et attributions de produits.',
  },
  {
    id: 'remuneration',
    terme: 'Dix plus fortes rémunérations',
    court: 'Somme des dix plus importantes rémunérations brutes totales versées par l’organisme dans l’année.',
    detail:
      'Indicateur publié dans le jaune pour 2022, 2023 et 2024, en milliers d’euros. Ce n’est ni une moyenne ni le salaire d’une personne, ' +
      'et il ne dit rien sur les autres agents. « 0 k€ (?) » signale une valeur que le jaune indique à zéro, probablement non renseignée.',
  },
  {
    id: 'unites',
    terme: 'k€, M€, Md€',
    court: 'Milliers, millions et milliards d’euros.',
    detail: '1 Md€ = 1 000 M€ = 1 000 000 k€.',
  },
  {
    id: 'neb',
    terme: 'Note d’exécution budgétaire',
    court: 'Note de la Cour des comptes qui analyse l’exécution du budget d’une mission au cours de l’année écoulée.',
    detail: 'Avec les rapports spéciaux du Sénat, c’est la source des observations de contrôle affichées dans les fiches.',
  },
  {
    id: 'k_dysfonctionnement',
    terme: 'Dysfonctionnement (contrôles)',
    court: 'Défaillance constatée par l’organe de contrôle : irrégularité, manquement, retard, gestion défaillante.',
    detail: 'Classement fait automatiquement d’après la formulation de l’extrait ; l’extrait recopié mot pour mot reste la référence.',
    voir: ['k_constat', 'k_alerte'],
  },
  {
    id: 'k_redondance',
    terme: 'Redondance (contrôles)',
    court: 'Doublon ou chevauchement de missions entre l’organisme et une autre structure, relevé par l’organe de contrôle.',
  },
  {
    id: 'k_recommandation',
    terme: 'Recommandation (contrôles)',
    court: 'Demande formulée par l’organe de contrôle (Cour des comptes, Sénat) à l’organisme ou à sa tutelle.',
    detail: 'Ce n’est pas une obligation : l’organisme et le ministère répondent, et la Cour vérifie ensuite si elle a été suivie.',
  },
  {
    id: 'k_alerte',
    terme: 'Alerte (contrôles)',
    court: 'Risque, fragilité ou trajectoire préoccupante signalés par l’organe de contrôle.',
  },
  {
    id: 'k_constat',
    terme: 'Constat (contrôles)',
    court: 'Fait significatif sur le fonctionnement ou la gouvernance, relevé par l’organe de contrôle sans qualification particulière.',
  },
  {
    id: 'rapport_observations',
    terme: 'Rapport d’observations définitives',
    court: 'Rapport de la Cour des comptes à l’issue du contrôle des comptes et de la gestion d’un organisme.',
    detail:
      'Les observations sont d’abord provisoires, l’organisme et les ministères y répondent, puis la Cour publie ses observations ' +
      'définitives. Les réponses sont publiées avec le rapport ; ce site ne retient que les affirmations de la Cour elle-même.',
  },
  {
    id: 'cop',
    terme: 'COP — contrat d’objectifs et de performance',
    court: 'Contrat pluriannuel entre l’État (la tutelle) et un opérateur qui fixe ses objectifs, ses moyens et ses indicateurs.',
  },
  {
    id: 'ratio',
    terme: 'Financement public par ETPT',
    court: 'Crédits de paiement des programmes plus taxes affectées 2026, divisés par les ETPT 2026 (sous plafond et hors plafond).',
    detail:
      'Il mesure l’argent public documenté par emploi de l’organisme. Il est élevé pour les organismes qui redistribuent ' +
      'des aides ou financent des projets (le budget n’y sert pas qu’à payer des agents) : ce n’est pas un indicateur ' +
      'd’efficacité. Il ne tient pas compte des ressources propres ni des financements non documentés.',
    voir: ['etpt', 'mediane'],
  },
  {
    id: 'mediane',
    terme: 'Médiane',
    court: 'Valeur du milieu : la moitié des organismes comparables est au-dessus, l’autre moitié en dessous.',
    detail:
      'Plus représentative que la moyenne quand quelques cas extrêmes tirent la moyenne vers le haut, comme ici. ' +
      'Le « percentile » indique la part des organismes comparables qui ont une valeur plus faible.',
  },
  {
    id: 'depenses_etat',
    terme: 'Dépenses de l’État',
    court: 'Crédits que l’État est autorisé à dépenser dans l’année : budget général, budgets annexes et comptes spéciaux.',
    detail:
      'Le budget général en forme la plus grande part (ministères, aides, transferts). Les crédits sont répartis en missions ' +
      'puis en programmes. Ce sont des autorisations de dépenser votées par le Parlement, pas des dépenses déjà constatées.',
    voir: ['mission', 'programme', 'depenses_publiques'],
  },
  {
    id: 'depenses_publiques',
    terme: 'Dépenses publiques',
    court: 'Ensemble des dépenses de l’État, des collectivités locales, de la Sécurité sociale et des organismes qui leur sont rattachés.',
    detail: 'C’est un périmètre plus large que les dépenses de l’État : une partie de l’argent de l’État est reversée aux collectivités ou à la Sécurité sociale.',
    voir: ['depenses_etat'],
  },
  {
    id: 'regimes_base',
    terme: 'Régimes obligatoires de base',
    court: 'Régimes de Sécurité sociale auxquels l’affiliation est obligatoire (maladie, retraite de base, famille, accidents du travail, autonomie).',
    detail: 'Le tableau du PLFSS cité ici ne couvre que ces régimes de base, pas les régimes complémentaires (retraite complémentaire, assurance chômage…).',
    voir: ['branche'],
  },
  {
    id: 'branche',
    terme: 'Branche (Sécurité sociale)',
    court: 'Grand risque couvert : maladie, vieillesse, famille, accidents du travail et maladies professionnelles (AT-MP), autonomie.',
    detail: 'Les transferts financiers entre branches sont neutralisés dans le total : la somme des branches dépasse donc le total des régimes de base.',
  },
  {
    id: 'ondam',
    terme: 'ONDAM',
    court: 'Objectif national de dépenses d’assurance maladie : le plafond de dépenses de santé fixé chaque année par le Parlement dans la loi de financement de la Sécurité sociale.',
    detail: 'Il est divisé en sous-objectifs : soins de ville, établissements de santé, établissements médico-sociaux (personnes âgées, personnes handicapées), fonds d’intervention régional et autres prises en charge.',
    voir: ['branche', 'regimes_base'],
  },
  {
    id: 'cotisation',
    terme: 'Cotisation sociale',
    court: 'Prélèvement sur les salaires (ou les revenus d’un indépendant), à la charge de l’employeur et du salarié, qui ouvre des droits : retraite, indemnités journalières, etc.',
    detail: 'C’est la contrepartie d’une protection : le montant de la retraite dépend par exemple des cotisations versées. L’impôt, lui, n’ouvre aucun droit en échange.',
    voir: ['csg', 'branche'],
  },
  {
    id: 'acoss',
    terme: 'ACOSS — Urssaf Caisse nationale',
    court: 'Caisse qui centralise la trésorerie du régime général de la Sécurité sociale et emprunte quand l’argent manque.',
    detail: 'Elle collecte, par le réseau des Urssaf, les cotisations et la CSG, et paie les caisses nationales. Ses emprunts sont de court terme : ils couvrent des besoins de trésorerie, pas un remboursement. Quand les déficits s’accumulent chez elle sans être transférés à la CADES, ils ne sont pas amortis.',
    voir: ['cades', 'dette_sociale'],
  },
  {
    id: 'cades',
    terme: 'CADES — Caisse d’amortissement de la dette sociale',
    court: 'Caisse créée en 1996 pour rembourser, avec des ressources propres, la dette sociale que la loi lui transfère.',
    detail: 'Elle emprunte sur les marchés pour reprendre la dette de l’ACOSS, puis la rembourse avec des recettes qui lui sont réservées (la CRDS et une part de CSG notamment). Un transfert de dette à la CADES doit s’accompagner des recettes qui permettent de la rembourser.',
    voir: ['crds', 'acoss', 'dette_sociale'],
  },
  {
    id: 'crds',
    terme: 'CRDS — contribution au remboursement de la dette sociale',
    court: 'Prélèvement de 0,5 % sur la plupart des revenus, entièrement affecté à la CADES pour rembourser la dette sociale.',
    voir: ['cades', 'csg'],
  },
  {
    id: 'dette_sociale',
    terme: 'Dette sociale',
    court: 'Dette née des déficits cumulés de la Sécurité sociale : portée par l’ACOSS tant qu’elle n’est pas transférée à la CADES.',
    voir: ['acoss', 'cades'],
  },
  {
    id: 'csg',
    terme: 'CSG — contribution sociale généralisée',
    court: 'Prélèvement proportionnel sur presque tous les revenus (activité, retraites et allocations, patrimoine, placements, jeux), affecté à la Sécurité sociale.',
    detail: 'Créée en 1991 pour élargir le financement de la Sécurité sociale au-delà des salaires. Contrairement aux cotisations, elle n’ouvre pas de droits. Elle est aujourd’hui la deuxième ressource des régimes de base, après les cotisations.',
    voir: ['cotisation'],
  },
  {
    id: 'subvention_equilibre',
    terme: 'Subvention d’équilibre',
    court: 'Somme versée par l’État à un régime de retraite déficitaire pour équilibrer ses comptes, quand ses cotisants sont trop peu nombreux face à ses retraités.',
    detail: 'Elle concerne surtout des régimes spéciaux propres à une entreprise ou à une profession (SNCF, RATP, marins, mines, etc.), fermés aux nouveaux embauchés depuis 2020 (SNCF) ou 2023 (RATP, industries électriques et gazières, etc.).',
    voir: ['branche'],
  },
  {
    id: 'apul',
    terme: 'APUL — administrations publiques locales',
    court: 'Communes, intercommunalités, départements, régions et leurs organismes dépendants, au sens de la comptabilité nationale.',
  },
  {
    id: 'odal',
    terme: 'ODAL — organismes divers d’administration locale',
    court: 'Unités à compétence spécialisée rattachées aux collectivités, comme Île-de-France Mobilités ou la Société des grands projets (définition de l’OFGL, vue d’ensemble 2025).',
  },
  {
    id: 'titre',
    terme: 'Titre (nature de dépense)',
    court: 'Classement des dépenses de l’État selon leur nature : personnel, fonctionnement, investissement, intervention, opérations financières.',
    detail:
      'Chaque programme répartit ses crédits entre ces titres. Les subventions versées aux opérateurs pour leur fonctionnement ' +
      'sont rangées dans le titre 3 (fonctionnement) ; leurs investissements dans les titres 5 et 6.',
    voir: ['titre_2', 'titre_3', 'titre_6'],
  },
  {
    id: 'titre_2',
    terme: 'Titre 2 — dépenses de personnel',
    court: 'Rémunérations et cotisations des agents payés directement par l’État (hors personnel des opérateurs).',
  },
  {
    id: 'titre_3',
    terme: 'Titre 3 — dépenses de fonctionnement',
    court: 'Dépenses courantes de l’État et subventions pour charges de service public versées aux opérateurs.',
  },
  {
    id: 'titre_4',
    terme: 'Titre 4 — charge de la dette',
    court: 'Intérêts de la dette de l’État.',
  },
  {
    id: 'titre_5',
    terme: 'Titre 5 — dépenses d’investissement',
    court: 'Construction, grands équipements et acquisitions durables.',
  },
  {
    id: 'titre_6',
    terme: 'Titre 6 — dépenses d’intervention',
    court: 'Aides et transferts versés à d’autres que l’État : ménages, entreprises, collectivités, associations.',
    detail:
      'C’est la catégorie où se trouvent la plupart des aides directes et des dotations aux collectivités. Le PAP la détaille en ' +
      'transferts aux ménages (61), aux entreprises (62), aux collectivités territoriales (63) et aux autres collectivités (64). ' +
      'Ce classement est celui du PAP ; le contenu exact de « autres collectivités » n’y est pas détaillé ici.',
  },
  {
    id: 'titre_7',
    terme: 'Titre 7 — opérations financières',
    court: 'Prêts, avances, dotations en capital et prises de participation.',
  },
  {
    id: 'rap',
    terme: 'RAP — rapport annuel de performances',
    court: 'Bilan d’un programme pour l’année écoulée : crédits réellement dépensés, objectifs, indicateurs et résultats obtenus.',
    detail:
      'Il est annexé au projet de loi relatif aux résultats de la gestion (ancienne « loi de règlement »), voté au ' +
      'printemps de l’année suivante. C’est le pendant du PAP : le PAP annonce les objectifs et les cibles, le RAP dit ' +
      'si elles ont été atteintes.',
    voir: ['indicateur_performance'],
  },
  {
    id: 'aft',
    terme: 'AFT — Agence France Trésor',
    court: 'Service de la direction générale du Trésor chargé d’emprunter pour l’État et de gérer sa trésorerie.',
    detail:
      'Elle émet les titres de dette de l’État, surtout par adjudication, et veille à ce que le compte du Trésor à la ' +
      'Banque de France reste créditeur chaque soir. Elle met en œuvre le programme 117 « Charge de la dette et ' +
      'trésorerie de l’État ».',
    voir: ['adjudication', 'oat', 'btf'],
  },
  {
    id: 'adjudication',
    terme: 'Adjudication',
    court: 'Vente aux enchères de titres de dette : une quantité fixée à l’avance est vendue aux meilleurs prix proposés.',
    detail:
      'C’est le principal moyen de financement de l’État. Seules les banques agréées comme spécialistes en valeurs du ' +
      'Trésor (SVT) peuvent faire des offres. Le taux de couverture compare la demande au montant vendu : 300 % signifie ' +
      'que les offres représentaient trois fois ce qui a été vendu.',
    voir: ['aft', 'svt'],
  },
  {
    id: 'svt',
    terme: 'SVT — spécialistes en valeurs du Trésor',
    court: 'Banques seules autorisées à faire des offres lors des adjudications de titres de l’État.',
    voir: ['adjudication'],
  },
  {
    id: 'oat',
    terme: 'OAT — obligation assimilable du Trésor',
    court: 'Emprunt de l’État à moyen ou long terme (de 3 à 50 ans), à taux fixe ou indexé sur l’inflation.',
    detail:
      '« Assimilable » : l’État peut émettre de nouveaux titres d’un emprunt déjà existant, aux mêmes conditions, ' +
      'au lieu d’en créer un nouveau.',
    voir: ['btf', 'adjudication'],
  },
  {
    id: 'btf',
    terme: 'BTF — bon du Trésor à taux fixe',
    court: 'Emprunt de l’État à court terme (3, 6 ou 12 mois), utilisé pour faire face aux échéances de paiement.',
    voir: ['oat'],
  },
  {
    id: 'indicateur_performance',
    terme: 'Indicateur de performance',
    court: 'Mesure chiffrée associée à un objectif du programme, avec une cible fixée à l’avance et un résultat constaté.',
    detail:
      'Les objectifs et indicateurs sont choisis par le ministère responsable du programme. Le ministère publie aussi son ' +
      'appréciation de chaque résultat : « cible atteinte », « amélioration » (progrès par rapport à l’année précédente ' +
      'sans atteindre la cible), « absence d’amélioration », ou donnée non renseignée ou non retenue. Un indicateur mesure ' +
      'une partie de l’action, pas toute son utilité.',
    voir: ['rap'],
  },
  {
    id: 'titre_1',
    terme: 'Titre 1 — dotations des pouvoirs publics',
    court: 'Crédits de la Présidence de la République, des assemblées parlementaires et d’autres institutions.',
  },
]

export const PAR_ID: Record<string, Entree> = Object.fromEntries(GLOSSAIRE.map((e) => [e.id, e]))
