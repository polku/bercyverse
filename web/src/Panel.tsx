import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { ActionProg, Dataset, DetteSociale, DNode, Detail, IndicateurPerf, ImpositionSecu, LigneSourcee, VersementSecu } from './dataset'
import { manquee } from './dataset'
import { loadPerformance, loadTextesActions,CONTROLE_LABEL, KIND_LABEL, TITRE_COLOR, CATEGORIE_COLOR, TITRE_LABEL, fmtM, sourceUrl } from './dataset'
import { colorOf, coordLabel } from './graph'
import { Gl } from './Lexique'

interface Props {
  ds: Dataset
  node: DNode
  byId: Map<string, DNode>
  onJump: (id: string) => void
  onMinistere: (id: string) => void
  onShare: () => void
  onClose: () => void
  actions: ActionProg[] | null
  actionCible: string | null
}

function Src({ ds, doc, page }: { ds: Dataset; doc: number; page: number }) {
  return (
    <a className="src" href={sourceUrl(ds, doc, page)} target="_blank" rel="noreferrer"
       title={ds.documents[String(doc)]?.title}>
      p.{page}
    </a>
  )
}

type Onglet = 'recettes' | 'depenses' | 'dette' | 'actions' | 'performance' | 'personnel' | 'relations' | 'controles' | 'sources'
let dernierOnglet: Onglet = 'depenses'

export default function Panel({ ds, node, byId, onJump, onMinistere, onShare, onClose, actions, actionCible }: Props) {
  const d = node.detail
  const children = useMemo(() => ds.nodes.filter((n) => n.parent === node.id), [ds, node.id])
  const parent = node.parent ? byId.get(node.parent) : undefined
  const terr = ds.territories.find((t) => t.id === node.territory)
  const isOrg = node.kind === 'operateur' || node.kind === 'categorie' || node.kind === 'hors_liste_plf'
  const mission = typeof d.mission === 'object' && d.mission ? d.mission : null
  const groupe =
    isOrg && (d.financements?.length ?? 0) === 0 && parent?.kind === 'categorie' && (parent.detail.financements?.length ?? 0) > 0
      ? parent.detail.financements!
      : null
  const groupeTotal = (groupe ?? []).reduce((a, f) => a + (f.cp26 ?? 0), 0)
  const finTotal = (d.financements ?? []).reduce((a, f) => a + (f.cp26 ?? 0), 0)
  const sources = new Map<string, { doc: number; page: number }>()
  const track = (doc?: number, page?: number) => {
    if (doc !== undefined && page !== undefined) sources.set(`${doc}:${page}`, { doc, page })
  }
  d.financements?.forEach((f) => track(f.doc, f.page))
  d.beneficiaires?.forEach((f) => track(f.doc, f.page))
  if (mission) track(mission.doc, mission.page)
  if (d.credits) track(d.credits.doc, d.credits.page)
  if (d.vote && 'cp' in d.vote) track(d.vote.doc, d.vote.page)
  d.ventilation?.forEach((v) => track(v.doc, v.page))
  d.ensemble?.transferts?.forEach((v) => track(v.doc, v.page))
  d.ensemble?.niveaux?.forEach((v) => track(v.doc, v.page))
  d.ensemble?.retraites_cor?.forEach((v) => track(v.doc, v.page))
  d.ensemble?.fonctions?.forEach((v) => track(v.doc, v.page))
  d.ensemble?.soldes_cn?.forEach((v) => track(v.doc, v.page))
  for (const v of [d.ensemble?.total, d.ensemble?.recu_etat, d.ensemble?.depenses_apul]) if (v) track(v.doc, v.page)
  d.branche?.lignes.forEach((v) => track(v.doc, v.page))
  if (d.branche?.vote) track(d.branche.vote.doc, d.branche.vote.page)
  if (d.ensemble?.vote) for (const v of [d.ensemble.vote.total, ...d.ensemble.vote.branches, ...d.ensemble.vote.ondam]) track(v.doc, v.page)
  if (d.dette?.deficit_vote) track(d.dette.deficit_vote.doc, d.dette.deficit_vote.page)
  if (d.recette) track(d.recette.doc, d.recette.page)
  for (const v of [d.imposition, d.poste]) if (v) track(v.doc, v.page)
  if (d.groupe?.doc && d.groupe.page) track(d.groupe.doc, d.groupe.page)
  if (d.dette) {
    track(d.dette.deficit.doc, d.dette.deficit.page)
    for (const l of [d.dette.acoss, d.dette.acoss_2026, d.dette.acoss_autre, d.dette.cades, d.dette.cades_ressources, d.dette.cades_annexe3,
      d.dette.acoss_constat, d.dette.acoss_tresorerie, d.dette.lfss]) l.forEach((v) => track(v.doc, v.page))
  }
  if (node.kind === 'groupe') children.forEach((c) => { for (const v of [c.detail.imposition, c.detail.poste]) if (v) track(v.doc, v.page) })
  d.ressource?.impositions?.forEach((v) => track(v.doc, v.page))
  for (const v of [...(d.ressource?.regimes ?? []), ...(d.versements_secu ?? [])]) { track(v.doc, v.page); track(v.action_doc, v.action_page) }
  if (d.ressource) children.forEach((c) => c.detail.recette && track(c.detail.recette.doc, c.detail.recette.page))
  d.tutelles?.forEach((t) => track(t.doc, t.page))
  groupe?.forEach((f) => track(f.doc, f.page))
  Object.values(d.personnel ?? {}).forEach((p) => track(p.doc, p.page))
  if (d.source) track(d.source.doc, d.source.page)
  d.controles?.forEach((c) => track(c.doc, c.page))
  if (d.taxes_affectees) track(d.taxes_affectees.doc, d.taxes_affectees.page)
  if (d.remuneration) Object.values(d.remuneration.annees).forEach((a) => track(d.remuneration!.doc, a.page))

  // Onglets : chaque section de la fiche, affichée une à la fois. Seules existent celles qui ont un sens pour ce type
  // de nœud ; l'onglet choisi est conservé d'une fiche à l'autre quand il existe.
  const aMissions = !!(mission || d.mission_site || d.titre || (node.kind === 'programme' && !d.documente))
  const nbActions = node.kind === 'programme' ? (actions?.length ?? 0) : 0
  // ce que le nœud reçoit / ce qu'il dépense : un organisme n'est connu que par ses financements, une recette ou un financeur
  // de la Sécu que par ce qu'ils apportent ; programmes, missions et racine dépensent
  // un poste est une dépense, sauf s'il porte une somme reçue (subvention d'équilibre d'un régime) ; un groupe suit ses membres
  const posteRecette = node.kind === 'poste' && d.poste?.sens === 'recette'
  const groupeRecettes = node.kind === 'groupe' && children.some((c) => c.kind === 'imposition' || c.detail.poste?.sens === 'recette')
  const aRecettes = isOrg || groupeRecettes || posteRecette || ['recette', 'ressource', 'branche', 'ensemble', 'imposition'].includes(node.kind)
  const aDepenses = !isOrg && !groupeRecettes && !posteRecette && !['recette', 'ressource', 'imposition', 'dette'].includes(node.kind)
  const onglets = ([
    aRecettes && { id: 'recettes', label: 'Recettes 2026' },
    aDepenses && { id: 'depenses', label: 'Dépenses 2026' },
    d.dette && { id: 'dette', label: 'Dette sociale' },
    nbActions > 0 && { id: 'actions', label: 'Actions', n: nbActions },
    node.kind === 'programme' && d.performance && { id: 'performance', label: 'Performance', n: d.performance.n },
    isOrg && { id: 'personnel', label: 'Personnel' },
    { id: 'relations', label: 'Relations' },
    (isOrg || node.kind === 'mission' || node.kind === 'programme') && { id: 'controles', label: 'Contrôles', n: d.controles?.length ?? 0 },
    { id: 'sources', label: 'Sources', n: sources.size },
  ].filter(Boolean)) as { id: Onglet; label: string; n?: number }[]
  const [choix, setChoix] = useState<Onglet>(dernierOnglet)
  useEffect(() => {
    if (actionCible) setChoix('actions')
  }, [actionCible])
  const onglet = onglets.some((o) => o.id === choix) ? choix : onglets[0].id
  const choisir = (o: Onglet) => {
    dernierOnglet = o
    setChoix(o)
  }

  return (
    <aside className="panel">
      <button className="close" onClick={onClose} aria-label="Fermer">×</button>
      <span className="tag" style={{ background: colorOf(ds, node) }}>
        {node.kind === 'root' ? 'Racine' : (terr?.name ?? '—')}
      </span>
      <h2>{node.name}</h2>
      <p className="muted">
        {node.kind === 'operateur' ? <Gl id="operateur">{KIND_LABEL[node.kind]}</Gl> : node.kind === 'categorie' ? <Gl id="categorie">{KIND_LABEL[node.kind]}</Gl> : node.kind === 'programme' ? <Gl id="programme">{KIND_LABEL[node.kind]}</Gl> : node.kind === 'mission' ? <Gl id="mission">{KIND_LABEL[node.kind]}</Gl> : posteRecette ? 'Régime spécial de retraite subventionné par l’État' : KIND_LABEL[node.kind]}
        {d.statut ? ` · ${d.statut}` : ''}
        {d.categorie ? ` · membre de « ${d.categorie} »` : ''}
        {d.rattachement_corrige && (
          <>
            {' · '}
            <a href={sourceUrl(ds, d.rattachement_corrige.doc, d.rattachement_corrige.page)} target="_blank" rel="noopener noreferrer"
              title="Le fichier CSV de la liste des opérateurs se trompe sur ce rattachement ; corrigé d'après la version PDF du même document">
              rattachement corrigé (p.{d.rattachement_corrige.page})
            </a>
          </>
        )}
      </p>
      {d.site && (
        <p className="site">
          🔗 <a href={d.site.url} target="_blank" rel="noopener noreferrer">{new URL(d.site.url).hostname.replace(/^www\./, '')} ↗</a>{' '}
          <small className="muted">
            {d.site.source.includes('wikidata') ? <>site officiel · d’après <a href={d.site.source} target="_blank" rel="noopener noreferrer">Wikidata</a></> : 'site officiel'}
          </small>
        </p>
      )}
      <p className="coord" title="Coordonnées stables de ce nœud">📍 {coordLabel(node.x, node.y)}</p>
      <button className="share" onClick={onShare}>Inviter à explorer cette ramification</button>

      {node.kind === 'root' && (
        <p className="muted">
          Nœud synthétique : il regroupe les missions du budget général, des budgets annexes et des comptes
          spéciaux du PLF 2026. Il ne correspond à aucun organisme.
        </p>
      )}

      {d.description && (
        <div className="enbref">
          <p>{d.description.resume}</p>
          <blockquote>
            « {d.description.extrait} » <Src ds={ds} doc={d.description.doc} page={d.description.page} />
          </blockquote>
          <p className="muted small">Résumé rédigé automatiquement à partir du PAP ; l’extrait est recopié mot pour mot.</p>
        </div>
      )}

      {aMissions && <h3>Missions</h3>}
      {mission && (
        <p>{mission.texte} <Src ds={ds} doc={mission.doc} page={mission.page} /></p>
      )}
      {!mission && d.mission_site && (
        <p>
          « {d.mission_site.texte} »{' '}
          <a href={d.mission_site.page} target="_blank" rel="noopener noreferrer"><small>site de l’organisme ↗</small></a>
        </p>
      )}
      {node.kind === 'programme' && (
        <p>
          {d.titre}
          {d.source && <> <Src ds={ds} doc={d.source.doc} page={d.source.page} /></>}
          {!d.documente && (
            <span className="warn"> Programme cité par la liste des opérateurs mais absent des PAP collectés :
            aucun flux n’est disponible.</span>
          )}
        </p>
      )}

      <nav className="onglets-fiche" role="tablist">
        {onglets.map((o) => (
          <button key={o.id} role="tab" aria-selected={onglet === o.id} className={onglet === o.id ? 'actif' : ''}
            onClick={() => choisir(o.id)}>
            {o.label}
            {o.n !== undefined && <span className="n">{o.n}</span>}
          </button>
        ))}
      </nav>

      {onglet === 'recettes' && <>
      {isOrg && (
        (d.financements?.length ?? 0) > 0 ? (
          <>
            <dl>
              <dt><Gl id="cp">Crédits de paiement</Gl> reçus</dt>
              <dd><b>{fmtM(finTotal)}</b></dd>
            </dl>
            <ul className="rel">
              {d.financements!.map((f, i) => (
                <li key={i}>
                  ← <a onClick={() => onJump(`p${f.programme}`)}>
                    {byId.get(`p${f.programme}`)?.name ?? `P${f.programme}`}
                  </a>{' '}
                  <b>{fmtM(f.cp26)}</b> <Src ds={ds} doc={f.doc} page={f.page} />
                  <small>
                    {f.nature} · <Gl id="ae">AE</Gl> {fmtM(f.ae26)} · <Gl id="lfi">LFI</Gl> 2025 : <Gl id="cp">CP</Gl> {fmtM(f.cp25)}
                  </small>
                </li>
              ))}
            </ul>
          </>
        ) : d.taxes_affectees ? null : groupe ? (
          <>
            <p className="muted">
              Le PAP ne chiffre pas cet organisme seul : il finance la catégorie{' '}
              <a onClick={() => onJump(parent!.id)}>{parent!.name}</a> en bloc ({parent!.detail.nb_membres} membres).
              Le montant ci-dessous est celui du groupe, pas celui de cet organisme.
            </p>
            <dl>
              <dt><Gl id="cp">Crédits de paiement</Gl> du groupe</dt>
              <dd><b>{fmtM(groupeTotal)}</b></dd>
            </dl>
            <ul className="rel">
              {groupe.map((f, i) => (
                <li key={i}>
                  ← {byId.get(`p${f.programme}`)?.name ?? `P${f.programme}`} <b>{fmtM(f.cp26)}</b>{' '}
                  <Src ds={ds} doc={f.doc} page={f.page} />
                  <small>{f.nature}</small>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="muted">Aucun financement documenté dans les PAP collectés.</p>
        )
      )}
      {isOrg && d.taxes_affectees && (
        <>
          <dl>
            <dt><Gl id="taxe_affectee">Taxes affectées</Gl> 2026</dt>
            <dd>
              <b>{fmtM(d.taxes_affectees.ta26)}</b>{' '}
              <Src ds={ds} doc={d.taxes_affectees.doc} page={d.taxes_affectees.page} />
            </dd>
            <dt>Prévision 2025</dt>
            <dd>{fmtM(d.taxes_affectees.ta25)}</dd>
          </dl>
          <p className="muted small">
            Recettes de taxes affectées directement à l’organisme (jaune « Opérateurs de l’État ») : elles ne
            passent pas par un programme du budget et ne sont pas incluses dans les crédits de paiement ci-dessus.
          </p>
        </>
      )}
      {node.kind === 'ensemble' && d.ensemble && <Ensemble ds={ds} e={d.ensemble} vue="recettes" financeurs={children} onJump={onJump} />}
      {node.kind === 'branche' && d.branche && <Branche ds={ds} b={d.branche} vue="recettes" />}
      {node.kind === 'recette' && d.recette && <Recette ds={ds} r={d.recette} byId={byId} onJump={onJump} />}
      {node.kind === 'imposition' && d.imposition && <Imposition ds={ds} i={d.imposition} />}
      {posteRecette && <Poste ds={ds} p={d.poste!} parent={parent} byId={byId} onJump={onJump} />}
      {groupeRecettes && <Groupe ds={ds} node={node} membres={children} freres={[]} onJump={onJump} />}
      {node.kind === 'ressource' && d.ressource && (
        <Ressource ds={ds} ile={d.ressource.ile} regimes={d.ressource.regimes ?? []} imp={d.ressource.impositions ?? undefined} recettes={children} byId={byId} onJump={onJump} />
      )}
      </>}

      {onglet === 'dette' && d.dette && <Dette ds={ds} t={d.dette} />}

      {onglet === 'depenses' && <>
      {node.kind === 'ensemble' && d.ensemble ? (
        <Ensemble ds={ds} e={d.ensemble} vue="depenses" financeurs={children} onJump={onJump} />
      ) : node.kind === 'branche' && d.branche ? (
        <Branche ds={ds} b={d.branche} vue="depenses" />
      ) : node.kind === 'groupe' ? (
        <Groupe ds={ds} node={node} membres={children} onJump={onJump}
          freres={ds.nodes.filter((n) => n.kind === 'groupe' && n.parent === node.parent && n.id !== node.id && !ds.nodes.some((m) => m.parent === n.id && (m.kind === 'imposition' || m.detail.poste?.sens === 'recette')))} />
      ) : node.kind === 'poste' && d.poste ? (
        <Poste ds={ds} p={d.poste} parent={parent} byId={byId} onJump={onJump} />
      ) : node.kind === 'programme' ? (
        d.credits ? (
          <>
            <dl>
              <dt><Gl id="cp">Crédits de paiement</Gl> 2026</dt>
              <dd>{d.credits.cp26 != null
                ? <ProjetVote ds={ds} p={d.credits.cp26} src={d.credits} v={d.vote && { meur: d.vote.cp, doc: d.vote.doc, page: d.vote.page }} />
                : <b>{fmtM(null)}</b>}</dd>
              <dt><Gl id="ae">Autorisations d’engagement</Gl> 2026</dt>
              <dd>{d.vote && d.credits.ae26 != null
                ? <span className="pv">{fmtM(d.vote.ae)} voté<small>projet : {fmtM(d.credits.ae26)}</small></span>
                : fmtM(d.credits.ae26)}</dd>
              <dt><Gl id="lfi">LFI</Gl> 2025 (CP)</dt>
              <dd>{fmtM(d.credits.cp25)}</dd>
              <dt>Versé aux opérateurs documentés</dt>
              <dd>
                <b>{fmtM(d.verse_operateurs)}</b>
                {d.verse_operateurs && d.credits.cp26
                  ? ` (${((100 * d.verse_operateurs) / d.credits.cp26).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} % du programme)`
                  : ''}
              </dd>
            </dl>
            {d.ventilation && d.ventilation.length > 0 && (
              <>
                <h4>Ventilation des crédits par <Gl id="titre">nature de dépense</Gl></h4>
                <Ventilation ds={ds} lignes={d.ventilation} src={d.ventilation[0]} />
                <p className="muted small">
                  Les subventions aux opérateurs sont comprises dans ces titres (surtout fonctionnement et intervention) :
                  elles ne s’y ajoutent pas.
                </p>
              </>
            )}
            {d.interventions && d.interventions.length > 0 && (
              <>
                <h4>À qui vont les <Gl id="titre_6">dépenses d’intervention</Gl></h4>
                <Destinataires ds={ds} lignes={d.interventions} src={d.interventions[0]} />
              </>
            )}
            <p className="muted small">
              Total des crédits du programme avant fonds de concours et attributions de produits. Le reste ne passe
              pas par un opérateur documenté (intervention, personnel de l’État, dépenses fiscales hors crédits…).
            </p>
            {d.vote && <p className="muted small">{NOTE_VOTE_ETAT}</p>}
          </>
        ) : (
          <>
            <p className="muted">Total du programme non extrait du projet (format du tableau ambigu ou programme absent de la récapitulation).</p>
            {d.vote && (
              <dl>
                <dt><Gl id="cp">Crédits de paiement</Gl> 2026 votés</dt>
                <dd><b>{fmtM(d.vote.cp)}</b> <Src ds={ds} doc={d.vote.doc} page={d.vote.page} /></dd>
              </dl>
            )}
            {d.verse_operateurs ? (
              <dl><dt>Versé aux opérateurs documentés</dt><dd><b>{fmtM(d.verse_operateurs)}</b></dd></dl>
            ) : null}
          </>
        )
      ) : (
        <>
          <dl>
            <dt>Somme des programmes chiffrés (CP)</dt>
            <dd><b>{fmtM(node.budget)}</b></dd>
            {d.vote && (<>
              <dt><Gl id="cp">Crédits de paiement</Gl> votés pour la mission</dt>
              <dd><b>{fmtM(d.vote.cp)}</b> <Src ds={ds} doc={d.vote.doc} page={d.vote.page} /></dd>
            </>)}
          </dl>
          {d.vote && <p className="muted small">{NOTE_VOTE_ETAT}</p>}
          {d.couverture && (
            <p className="muted small">
              {d.couverture.chiffres} programme{d.couverture.chiffres > 1 ? 's' : ''} sur {d.couverture.programmes}{' '}
              chiffré{d.couverture.chiffres > 1 ? 's' : ''} : les autres ne sont pas comptés (jamais estimés). Ce
              n’est donc pas le budget total.
            </p>
          )}
          {d.ventilation_agregee && d.ventilation_agregee.length > 0 && (
            <>
              <h4>Ventilation par <Gl id="titre">nature de dépense</Gl></h4>
              <Ventilation ds={ds} lignes={d.ventilation_agregee} />
              {d.interventions_agregees && d.interventions_agregees.length > 0 && (
                <>
                  <h4>À qui vont les <Gl id="titre_6">dépenses d’intervention</Gl></h4>
                  <Destinataires ds={ds} lignes={d.interventions_agregees} />
                </>
              )}
              {d.couverture?.ventiles !== undefined && (
                <p className="muted small">
                  Somme des {d.couverture.ventiles} programme{d.couverture.ventiles > 1 ? 's' : ''} ventilé
                  {d.couverture.ventiles > 1 ? 's' : ''} (crédits de paiement 2026).
                </p>
              )}
            </>
          )}
        </>
      )}

      {d.versements_secu && d.versements_secu.length > 0 && (
        <>
          <h4>Versé à la Sécurité sociale</h4>
          <ul className="rel">
            {d.versements_secu.map((v) => (
              <li key={v.regime}>
                → {v.regime} <b>{fmtM(v.meur)}</b> <Src ds={ds} doc={v.doc} page={v.page} />
                <small>action {v.action} « {v.action_libelle} » : {fmtM(v.action_cp)} <Src ds={ds} doc={v.action_doc} page={v.action_page} /></small>
              </li>
            ))}
          </ul>
          <p className="muted small">
            Subventions d’équilibre aux régimes spéciaux de retraite (PLFSS 2026, annexe 3, tableau 17). Chaque régime est rattaché à
            l’action du programme dont les crédits valent son montant. <a onClick={() => onJump(d.versements_secu![0].cible)}>Voir le
            financement de la Sécurité sociale</a>
          </p>
        </>
      )}
      </>}

      {onglet === 'actions' && actions && (
        <ActionsProgramme key={node.id} ds={ds} prog={node.id} actions={actions} cible={actionCible} />
      )}

      {onglet === 'performance' && d.performance && (
        <PerformanceProgramme key={`perf-${node.id}`} ds={ds} prog={node.id} bilan={d.performance} />
      )}

      {onglet === 'personnel' && (
        <>
          {d.personnel && Object.keys(d.personnel).length > 0 ? (
            <dl>
              {(['sous_plafond', 'hors_plafond'] as const).map((k) => {
                const p = d.personnel?.[k]
                if (!p) return null
                return (
                  <FragmentRow key={k} label={k === 'sous_plafond' ? <Gl id="sous_plafond">ETPT sous plafond</Gl> : <Gl id="hors_plafond">ETPT hors plafond</Gl>}>
                    {p.lfi25 ?? '—'} → <b>{p.plf26 ?? '—'}</b> <Src ds={ds} doc={p.doc} page={p.page} />
                  </FragmentRow>
                )
              })}
            </dl>
          ) : (
            <p className="muted">Effectifs non documentés.</p>
          )}
          {d.ratio && ds.stats_ratio && (() => {
            const r = d.ratio!
            const st = ds.stats_ratio!
            const niveau =
              r.percentile >= 90 ? ['très au-dessus', 'tres-haut'] :
              r.percentile >= 75 ? ['au-dessus', 'haut'] :
              r.percentile >= 25 ? ['dans la zone centrale', 'milieu'] : ['en dessous', 'bas']
            const k = (v: number) => (v >= 1000 ? fmtM(v / 1000) : `${Math.round(v).toLocaleString('fr-FR')} k€`)
            return (
              <div className={`ratio niveau-${niveau[1]}`}>
                <dl>
                  <dt><Gl id="ratio">Financement public par ETPT</Gl></dt>
                  <dd>
                    <b>{k(r.keur_par_etpt)}</b> <small>{fmtM(r.budget)} ÷ {r.etpt.toLocaleString('fr-FR')} ETPT</small>
                  </dd>
                </dl>
                <p className="niveau-ligne">
                  <span className="badge">{niveau[0]} de la <Gl id="mediane">médiane</Gl></span>{' '}
                  ×{r.x_mediane.toLocaleString('fr-FR')} la médiane ({k(st.mediane)}) · plus élevé que {r.percentile} % des{' '}
                  {st.n} organismes comparables
                </p>
                <p className="muted small">
                  Moyenne : {k(st.moyenne)}, tirée vers le haut par quelques cas extrêmes ; la médiane est plus
                  représentative. Un montant élevé par agent peut être justifié (organisme qui redistribue des aides ou
                  finance des projets, investissements, activité à forte intensité capitalistique…) : c’est un signal
                  pour aller regarder, pas un jugement. Le calcul ne compte ni les ressources propres de l’organisme,
                  ni les crédits non documentés ; il n’existe que lorsque budget et effectifs sont tous deux connus.
                </p>
              </div>
            )
          })()}
          {d.remuneration ? (
            <>
              <dl>
                {Object.entries(d.remuneration.annees).map(([an, v]) => (
                  <FragmentRow key={an} label={<><Gl id="remuneration">Dix plus fortes rémunérations</Gl> {an}</>}>
                    <b>{v.keur === 0 ? '0 k€ (?)' : `${v.keur.toLocaleString('fr-FR')} k€`}</b>{' '}
                    <Src ds={ds} doc={d.remuneration!.doc} page={v.page} />
                  </FragmentRow>
                ))}
              </dl>
              <p className="muted small">
                Somme des dix plus importantes rémunérations brutes totales (jaune budgétaire).
                {Object.values(d.remuneration.annees).some((v) => v.keur === 0) &&
                  ' (?) Le jaune indique 0 : valeur probablement non renseignée, à ne pas lire comme une absence de rémunération.'}
              </p>
            </>
          ) : (
            <p className="muted small">Rémunérations non documentées pour cet organisme.</p>
          )}
          <p className="muted small">Dirigeants : non collectés pour l’instant.</p>
        </>
      )}

      {onglet === 'relations' && <ul className="rel">
        {isOrg && (d.tutelles?.length ?? 0) > 0 && (
          <li>
            <Gl id="tutelle">Tutelle</Gl> :{' '}
            {[...new Set(d.tutelles!.map((t) => t.tutelle))].join(' · ')}{' '}
            <Src ds={ds} doc={d.tutelles![0].doc} page={d.tutelles![0].page} />
            <small>« {d.tutelles![0].excerpt} »</small>
            <small>
              Ministères (par domaine) :{' '}
              {[...new Set(d.tutelles!.flatMap((t) => t.ministeres))].map((m, i) => (
                <span key={m}>
                  {i > 0 && ' · '}
                  <a onClick={() => onMinistere(m)}>{ds.ministeres.find((x) => x.id === m)?.name ?? m}</a>
                </span>
              ))}
            </small>
          </li>
        )}
        {isOrg && !(d.tutelles?.length ?? 0) && (
          <li className="muted">
            <Gl id="tutelle">Tutelle</Gl> : non relevée dans les documents collectés.
          </li>
        )}
        {parent && (
          <li>
            Rattachement : <a onClick={() => onJump(parent.id)}>{parent.name}</a>
          </li>
        )}
        {node.kind === 'programme' &&
          (d.beneficiaires ?? []).slice(0, 12).map((b, i) => (
            <li key={i}>
              → <a onClick={() => onJump(b.organisme)}>{byId.get(b.organisme)?.name ?? b.organisme}</a>{' '}
              <b>{fmtM(b.cp26)}</b> <Src ds={ds} doc={b.doc} page={b.page} />
              <small>{b.nature}</small>
            </li>
          ))}
        {node.kind === 'programme' && (d.beneficiaires?.length ?? 0) > 12 && (
          <li className="muted">… et {d.beneficiaires!.length - 12} autres flux</li>
        )}
        {node.kind !== 'programme' &&
          children.slice(0, 25).map((c) => (
            <li key={c.id}>
              Contient : <a onClick={() => onJump(c.id)}>{c.name}</a>
            </li>
          ))}
        {node.kind !== 'programme' && children.length > 25 && (
          <li className="muted">… et {children.length - 25} autres</li>
        )}
      </ul>}

      {onglet === 'controles' && (
        <>
          {d.controles && d.controles.length > 0 ? (
            <>
              <ul className="obs">
                {d.controles.map((c, i) => (
                  <li key={i}>
                    <span className={`kind kind-${c.kind}`}><Gl id={`k_${c.kind}`}>{CONTROLE_LABEL[c.kind]}</Gl></span>{' '}
                    <span className="origin">
                      {ds.documents[String(c.doc)]?.title.startsWith('Cour') ? 'Cour des comptes' : 'Sénat'}
                      {ds.documents[String(c.doc)]?.date && <>, {ds.documents[String(c.doc)].date}</>}
                    </span>{' '}
                    <Src ds={ds} doc={c.doc} page={c.page} />
                    <p>{c.summary}</p>
                    <blockquote>« {c.excerpt} »</blockquote>
                  </li>
                ))}
              </ul>
              <p className="muted small">
                Les extraits entre guillemets sont recopiés mot pour mot des documents ; les résumés sont rédigés
                automatiquement. Seules les affirmations des auteurs sont retenues, pas les positions qu’ils rapportent.
              </p>
            </>
          ) : (
            <p className="muted">
              {isOrg
                ? 'Aucune observation retenue dans les documents collectés (notes d’exécution 2025 de la Cour des comptes, rapports de la Cour consacrés à certains organismes, synthèses des rapports spéciaux du Sénat sur le PLF 2026).'
                : 'Aucune observation retenue dans la synthèse et les recommandations de la note d’exécution budgétaire 2025 de la Cour des comptes (un programme n’y figure que s’il est nommé).'}{' '}
              Cela ne signifie pas l’absence de critique ailleurs.
            </p>
          )}
        </>
      )}

      {onglet === 'sources' && (sources.size > 0 ? (
        <ul className="rel">
          {[...sources.values()].map((s) => (
            <li key={`${s.doc}:${s.page}`}>
              <a href={sourceUrl(ds, s.doc, s.page)} target="_blank" rel="noreferrer">
                {ds.documents[String(s.doc)]?.title ?? `Document ${s.doc}`}, p. {s.page}
              </a>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">
          {d.liste_plf === false
            ? 'Organisme cité dans les PAP mais absent de la liste officielle des opérateurs PLF 2026.'
            : 'Liste officielle des opérateurs de l’État (jaune budgétaire, PLF 2026, data.gouv.fr).'}
        </p>
      ))}
    </aside>
  )
}

const GROUPES: Record<string, string> = {
  concours: 'Concours financiers de l’État',
  divers: 'Transferts divers',
  transferee: 'Fiscalité transférée',
  tva: 'Fractions de TVA (réformes de la fiscalité locale)',
}

function Ondam({ ds, lignes, vote, eco }: {
  ds: Dataset; lignes: NonNullable<NonNullable<Detail['ensemble']>['ondam']>
  vote?: NonNullable<NonNullable<Detail['ensemble']>['vote']>['ondam']; eco?: NonNullable<Detail['ensemble']>['ondam_economies']
}) {
  const total = lignes.find((l) => l.libelle === 'ONDAM total')
  const voteDe = (lib: string) => vote?.find((v) => v.libelle === lib)
  const totalVote = voteDe('ONDAM total')
  const parts = lignes.filter((l) => l.libelle !== 'ONDAM total').sort((a, b) => b.meur - a.meur)
  if (!total) return null
  const couleurs = ['#6aa3e8', '#7fd1a0', '#c58af0', '#e0b84c', '#e5645a', '#8fa0b8']
  return (
    <>
      <h4>Dépenses de santé : l’<Gl id="ondam">ONDAM</Gl> 2026 · <ProjetVote ds={ds} p={total.meur} src={total} v={totalVote} /></h4>
      <div className="ventil">
        <div className="ventil-bar">
          {parts.map((l, i) => (
            <span key={l.libelle} style={{ width: `${(100 * l.meur) / total.meur}%`, background: couleurs[i % couleurs.length] }}
                  title={`${l.libelle} : ${fmtM(l.meur)}`} />
          ))}
        </div>
        <ul className="rel">
          {parts.map((l, i) => (
            <li key={l.libelle}>
              <i style={{ background: couleurs[i % couleurs.length] }} />
              {l.libelle} <b>{fmtM(l.meur)}</b>{' '}
              <small className="pct">{((100 * l.meur) / total.meur).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %</small>
              {voteDe(l.libelle) && <small> · voté {fmtM(voteDe(l.libelle)!.meur)}</small>}
            </li>
          ))}
        </ul>
        <p className="muted small">
          L’ONDAM est un objectif de dépenses qui traverse les branches : il ne correspond pas exactement à la branche maladie
          (267,5 Md€ de charges) et ne s’y ajoute pas. Il recouvre les soins de ville, les hôpitaux et les établissements médico-sociaux.
        </p>
        {eco && eco.length > 0 && <Economies ds={ds} eco={eco} />}
      </div>
    </>
  )
}

function Retraites({ ds, lignes, aa, vieillesse }: { ds: Dataset; lignes: NonNullable<NonNullable<Detail['ensemble']>['retraites_cor']>; aa?: NonNullable<Detail['ensemble']>['agirc_arrco']; vieillesse?: number }) {
  const brut = lignes.find((l) => l.libelle.startsWith('Dépenses brutes'))
  if (!brut) return null
  return (
    <>
      <h4>Repère : l’ensemble des retraites, {brut.annee} (Conseil d’orientation des retraites)</h4>
      <ul className="rel">
        {lignes.map((l) => (
          <li key={l.libelle}>{l.libelle} <b>{fmtM(l.meur)}</b> <Src ds={ds} doc={l.doc} page={l.page} /></li>
        ))}
      </ul>
      {aa && aa.length > 0 && (
        <>
          <p className="small"><b>Un régime complémentaire : l’Agirc-Arrco</b> (salariés du privé, communiqué officiel du 31 mars 2026)</p>
          <ul className="rel">
            {aa.map((l) => (
              <li key={l.libelle}>{l.libelle} <b>{fmtM(l.meur)}</b> <Src ds={ds} doc={l.doc} page={l.page} /></li>
            ))}
          </ul>
        </>
      )}
      <p className="muted small">
        Tous les régimes de retraite obligatoires, base et complémentaires, y compris ceux de l’État : un périmètre bien plus large que la
        branche vieillesse ci-dessus{vieillesse ? ` (${fmtM(vieillesse)} de charges, régimes de base de la Sécurité sociale)` : ''}. Le document ne
        détaille pas ces montants par régime. Montants constatés en {brut.annee}, hors du total de la racine : ne les additionnez pas aux
        branches ni à la mission « Pensions ».
      </p>
    </>
  )
}

function Economies({ ds, eco }: { ds: Dataset; eco: NonNullable<NonNullable<Detail['ensemble']>['ondam_economies']> }) {
  const total = eco.find((x) => x.section === 'ondam_economies')
  if (!total) return null
  const groupes = [
    { id: 'tarifaire', titre: 'Maîtrise tarifaire et régulation' },
    { id: 'transferts', titre: 'Transferts de charges vers les complémentaires, les employeurs et les assurés' },
  ]
  return (
    <>
      <h5>Économies prévues dans l’ONDAM 2026 : {fmtM(total.meur)} <Src ds={ds} doc={total.doc} page={total.page} /></h5>
      {groupes.map((g) => {
        const tete = eco.find((x) => x.section === 'ondam_economies_groupe' && x.libelle === g.id)
        const mesures = eco.filter((x) => x.section === `ondam_economies_${g.id}`).sort((a, b) => b.meur - a.meur)
        if (!tete) return null
        return (
          <div key={g.id}>
            <p className="small"><b>{g.titre}</b> · {fmtM(tete.meur)} <Src ds={ds} doc={tete.doc} page={tete.page} /></p>
            <ul className="rel">
              {mesures.map((m) => (
                <li key={m.libelle}>{m.libelle} <b>{fmtM(m.meur)}</b> <Src ds={ds} doc={m.doc} page={m.page} /></li>
              ))}
            </ul>
          </div>
        )
      })}
      <p className="muted small">
        Montants arrondis à 0,1 Md€ dans le document : les mesures d’un groupe peuvent différer de son total de 0,1 Md€. Ce sont des économies
        annoncées dans le PLFSS, pas des dépenses constatées.
      </p>
    </>
  )
}

function Branche({ ds, b, vue }: { ds: Dataset; b: NonNullable<Detail['branche']>; vue: 'recettes' | 'depenses' }) {
  const par = (code: string) => b.lignes.find((l) => l.code === code)
  const enfants = (code: string) => b.lignes.filter((l) => l.parent === code && l.meur !== 0)
  const ch = par('C'), pr = par('P'), v = b.vote
  if (!ch || !pr) return null
  const arbre = (racine: string, titre: string) => {
    const tete = par(racine)!
    return (
      <>
        <h4>{titre} · {fmtM(tete.meur)} <Src ds={ds} doc={tete.doc} page={tete.page} /></h4>
        <ul className="rel">
          {enfants(racine).sort((x, y) => Math.abs(y.meur) - Math.abs(x.meur)).map((l) => (
            <li key={l.code}>
              {l.libelle} <b>{fmtM(l.meur)}</b>{' '}
              <small className="pct">{((100 * l.meur) / tete.meur).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %</small>
              {enfants(l.code).length > 1 && (
                <ul className="rel">
                  {enfants(l.code).sort((x, y) => Math.abs(y.meur) - Math.abs(x.meur)).map((s) => (
                    <li key={s.code}>{s.libelle} <b>{fmtM(s.meur)}</b></li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ul>
      </>
    )
  }
  return (
    <>
      <dl>
        {vue === 'depenses'
          ? <><dt>Charges nettes 2026</dt><dd><ProjetVote ds={ds} p={ch.meur} src={ch} v={v && { meur: v.depenses, doc: v.doc, page: v.page }} /></dd></>
          : <><dt>Produits nets 2026</dt><dd><ProjetVote ds={ds} p={pr.meur} src={pr} v={v && { meur: v.recettes, doc: v.doc, page: v.page }} /></dd></>}
        <dt>Résultat net 2026 (produits − charges)</dt>
        <dd>{v
          ? <span className="pv"><b>{fmtM(v.solde)}</b> voté <Src ds={ds} doc={v.doc} page={v.page} /><small>projet : {fmtM(pr.meur - ch.meur)}</small></span>
          : fmtM(pr.meur - ch.meur)}</dd>
      </dl>
      {v && <p className="muted small">{NOTE_VOTE}</p>}
      {vue === 'depenses' ? arbre('C', 'Ce que la branche dépense') : arbre('P', 'Ce qui la finance')}
      <p className="muted small">
        Régimes obligatoires de base, prévision du PLFSS 2026. Les montants sont arrondis à 0,1 Md€ dans le document : une ligne peut
        différer de 0,1 Md€ de la somme de ses détails. Les transferts entre branches figurent ici en charges pour l’une et en produits pour
        l’autre ; ils sont neutralisés dans le total des régimes de base. Ces montants sont hors du budget de l’État.
      </p>
    </>
  )
}

const pct = (a: number, b: number) => `${((100 * a) / b).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %`

/** Un poste de la Sécurité sociale : montant, cadre, et pour une subvention de l'État, le programme qui la paie. */
function Poste({ ds, p, parent, byId, onJump }: {
  ds: Dataset; p: NonNullable<Detail['poste']>; parent?: DNode; byId: Map<string, DNode>; onJump: (id: string) => void
}) {
  return (
    <>
      <dl>
        <dt>{p.cadre}</dt>
        <dd><b>{fmtM(p.meur)}</b> <Src ds={ds} doc={p.doc} page={p.page} /></dd>
      </dl>
      {p.programme && (
        <p className="small">
          Payée par le budget de l’État : <a onClick={() => onJump(p.programme!)}>{byId.get(p.programme)?.name ?? p.programme}</a>,
          action {p.action} « {p.action_libelle} ». C’est une recette du régime, pas une dépense de la Sécurité sociale.
        </p>
      )}
      {p.rattachement && (
        <p className="small">
          Rattachée à cette branche par le rapport : « {p.rattachement.citation} » <Src ds={ds} doc={p.doc} page={p.rattachement.page} />
        </p>
      )}
      {parent && <p className="muted small">Fait partie de <a onClick={() => onJump(parent.id)}>{parent.name}</a>.</p>}
    </>
  )
}

/** Une imposition du tableau 31 (annexe 3 du PLFSS 2026). */
function Imposition({ ds, i }: { ds: Dataset; i: ImpositionSecu }) {
  return (
    <>
      {i.libelles.length > 1 && (
        <>
          <p className="muted small">{i.libelles.length} impositions dont le document donne le montant en commun :</p>
          <ul className="rel">{i.libelles.map((l) => <li key={l}>{l}</li>)}</ul>
        </>
      )}
      <dl>
        <dt>Prévision 2026</dt>
        <dd><b>{i.m2026 === null ? 'non chiffré' : fmtM(i.m2026)}</b> <Src ds={ds} doc={i.doc} page={i.page} /></dd>
        <dt>Prévision 2025</dt>
        <dd>{i.m2025 === null ? 'non chiffré' : fmtM(i.m2025)}</dd>
        <dt>Recouvrée par</dt>
        <dd>{i.recouvrement || '—'}</dd>
        <dt>Catégorie du tableau</dt>
        <dd>{i.categorie}</dd>
      </dl>
      <p className="muted small">
        Tableau 31 de l’annexe 3 du PLFSS 2026. Il couvre toutes les impositions affectées à la Sécurité sociale, au-delà des seuls
        régimes de base (par exemple la CRDS, affectée à la CADES) : ces montants ne se comparent pas aux recettes du tableau 5. La
        répartition entre caisses et fonds n’est pas reprise.
      </p>
    </>
  )
}

/** Un groupe de lignes (catégorie d'impositions, ONDAM…) : ses membres, du plus gros au plus petit. */
function Groupe({ ds, node, membres, freres, onJump }: {
  ds: Dataset; node: DNode; membres: DNode[]; freres: DNode[]; onJump: (id: string) => void
}) {
  const g = node.detail.groupe
  const total = membres.reduce((a, m) => a + (m.budget ?? 0), 0)
  return (
    <>
      <dl>
        <dt>Total 2026</dt>
        <dd><b>{fmtM(total)}</b></dd>
        {g?.total !== undefined && Math.abs(g.total - total) > 2 && (
          <><dt>Total imprimé du tableau</dt><dd>{fmtM(g.total)} {g.doc && g.page ? <Src ds={ds} doc={g.doc} page={g.page} /> : null}</dd></>
        )}
      </dl>
      <ul className="rel">
        {[...membres].sort((a, b) => (b.budget ?? -1) - (a.budget ?? -1)).map((m) => (
          <li key={m.id}>
            <a onClick={() => onJump(m.id)}>{m.name}</a> <b>{m.budget === null || m.budget === undefined ? 'non chiffré' : fmtM(m.budget)}</b>{' '}
            {m.budget ? <small className="pct">{pct(m.budget, total)}</small> : null}
          </li>
        ))}
      </ul>
      {g && <p className="muted small">{g.source}{g.doc && g.page ? <> <Src ds={ds} doc={g.doc} page={g.page} /></> : null}</p>}
      {freres.length > 0 && !membres.some((m) => m.kind === 'imposition') && (
        <p className="muted small">
          Les autres territoires de cette île ({freres.map((f, i) => <span key={f.id}>{i > 0 && ', '}<a onClick={() => onJump(f.id)}>{f.name}</a></span>)})
          viennent d’autres tableaux, qui ventilent la dépense autrement : ils peuvent décrire en partie les mêmes sommes. Ne pas les
          additionner.
        </p>
      )}
    </>
  )
}

/** Ce que l'île « État » de la carte de la Sécu représente, et le risque de double compte. */
function NoteEtat({ ds, onJump }: { ds: Dataset; onJump: (id: string) => void }) {
  return (
    <p className="muted small">
      Ces sommes sont versées par le budget de l’État : elles y sont déjà comptées comme des dépenses, dans les programmes qui les
      paient. Elles ne s’ajoutent donc pas aux dépenses de l’État. <a onClick={() => onJump(ds.root)}>Ouvrir la carte de l’État</a>
    </p>
  )
}

/** Ce qu'est chaque ligne de recettes du tableau 5 (annexe 3 du PLFSS 2026). `page` : la description reprend le document
 *  (annexe 3, partie 3) ; sans page, c'est une explication de vocabulaire, comme le lexique. */
const RECETTE_DESCR: Record<string, { texte: ReactNode; page?: number }> = {
  P1a: { texte: <>Prélèvements calculés sur les salaires et les revenus des travailleurs indépendants, à la charge de l’employeur et du salarié. Contrairement à l’impôt, ils ouvrent des droits : retraite, indemnités journalières, etc. C’est la première ressource de la Sécurité sociale. Voir <Gl id="cotisation">cotisation sociale</Gl>.</> },
  P1c: { texte: <>Certains régimes spéciaux comptent trop peu de cotisants pour payer les pensions de leurs retraités. Leur financement est alors assuré en grande partie par une contribution à la charge de l’employeur principal ou par une subvention d’équilibre de l’État, jusqu’à 60 % à 100 % de leurs recettes.</>, page: 17 },
  P1d: { texte: <>Contribution sociale généralisée : un prélèvement proportionnel sur presque tous les revenus. Elle porte sur les revenus d’activité, les revenus de remplacement (retraites, allocations chômage), les revenus du patrimoine et des placements, ainsi que sur les jeux. Contrairement aux cotisations, elle n’ouvre pas de droits. Voir <Gl id="csg">CSG</Gl>.</> },
  P1e: { texte: <>Prélèvements sociaux qui ne sont ni des cotisations, ni la CSG, ni des impôts. Le tableau 5 les regroupe sur une seule ligne, sans détail.</> },
  P1f: { texte: <>Impôts et taxes dont le produit est affecté, en tout ou en partie, à la Sécurité sociale : une fraction de la TVA, la taxe sur les salaires, les droits sur les tabacs et les alcools, des taxes sur les contrats d’assurance, etc. Le détail impôt par impôt figure dans la fiche des prélèvements affectés.</> },
  P1b: { texte: <>L’État accorde des exonérations de cotisations sociales pour atteindre des objectifs de politique publique (les « niches sociales »). Il doit compenser intégralement, par des crédits de son budget, la perte de recettes qu’elles causent à la Sécurité sociale. Les règles de cette compensation sont présentées en annexe 4 du PLFSS.</>, page: 17 },
  P2c: { texte: <>Versements de l’État aux régimes de base autres que la compensation des exonérations, notamment des <Gl id="subvention_equilibre">subventions d’équilibre</Gl> à des régimes spéciaux déficitaires. Les régimes concernés figurent dans la fiche « État (budget de l’État) ».</>, page: 16 },
}

function Recette({ ds, r, byId, onJump }: {
  ds: Dataset; r: NonNullable<Detail['recette']>; byId: Map<string, DNode>; onJump: (id: string) => void
}) {
  const d = RECETTE_DESCR[r.code]
  return (
    <>
      {d && (
        <div className="enbref">
          <p>{d.texte}{d.page && <> <Src ds={ds} doc={r.doc} page={d.page} /></>}</p>
          <p className="muted small">
            {d.page ? 'D’après l’annexe 3 du PLFSS 2026 (partie 3, relations financières avec l’État).' : 'Explication de vocabulaire, comme le lexique : pas une donnée extraite du document.'}
          </p>
        </div>
      )}
      <dl>
        <dt>Montant 2026 (régimes de base)</dt>
        <dd><b>{fmtM(r.meur)}</b> <Src ds={ds} doc={r.doc} page={r.page} /></dd>
      </dl>
      <h4>Versée aux branches</h4>
      <ul className="rel">
        {[...r.branches].sort((a, b) => b.meur - a.meur).map((b) => (
          <li key={b.id}>
            → <a onClick={() => onJump(b.id)}>{byId.get(b.id)?.name ?? b.nom}</a> <b>{fmtM(b.meur)}</b>{' '}
            <small className="pct">{pct(b.meur, r.meur)}</small>
          </li>
        ))}
      </ul>
      <p className="muted small">
        Tableau 5 de l’annexe 3 du PLFSS 2026, prévision. Le montant des régimes de base est celui imprimé dans le document ; la somme
        des branches peut en différer d’un arrondi.
      </p>
      {r.ile === 'etat' && <NoteEtat ds={ds} onJump={onJump} />}
    </>
  )
}

function Ressource({ ds, ile, regimes, imp, recettes, byId, onJump }: {
  ds: Dataset; ile: 'prelevements' | 'etat'; regimes: VersementSecu[]; imp?: ImpositionSecu[]; recettes: DNode[]; byId: Map<string, DNode>
  onJump: (id: string) => void
}) {
  const totalRs = regimes.reduce((a, r) => a + r.meur, 0)
  const impositions = imp ?? []
  const total = recettes.reduce((a, n) => a + (n.budget ?? 0), 0)
  return (
    <>
      <dl>
        <dt>Total 2026 (régimes de base)</dt>
        <dd><b>{fmtM(total)}</b></dd>
      </dl>
      <h4>Recettes</h4>
      <ul className="rel">
        {[...recettes].sort((a, b) => (b.budget ?? 0) - (a.budget ?? 0)).map((n) => (
          <li key={n.id}>
            <a onClick={() => onJump(n.id)}>{n.name}</a> <b>{fmtM(n.budget ?? 0)}</b>{' '}
            {n.detail.recette && <Src ds={ds} doc={n.detail.recette.doc} page={n.detail.recette.page} />}
          </li>
        ))}
      </ul>
      {ile === 'prelevements' ? (
        <p className="muted small">
          Cotisations, contributions et impôts affectés aux régimes de base (tableau 5 de l’annexe 3 du PLFSS 2026). Ne figurent pas ici
          les charges liées au non-recouvrement, les transferts entre régimes et fonds, ni les autres produits : ils restent dans la
          fiche de chaque branche.
        </p>
      ) : (
        <NoteEtat ds={ds} onJump={onJump} />
      )}
      {impositions.length > 0 && (
        <>
          <h4>Impôts et contributions affectés, un par un</h4>
          {[...new Set(impositions.map((i) => i.categorie))].map((cat) => {
            const ls = impositions.filter((i) => i.categorie === cat)
            const s = ls.reduce((a, i) => a + (i.m2026 ?? 0), 0)
            return (
              <details key={cat} className="imposition">
                <summary><small>{cat}</small> <b>{fmtM(s)}</b></summary>
                <ul className="rel">
                  {[...ls].sort((a, b) => (b.m2026 ?? -1) - (a.m2026 ?? -1)).map((i) => (
                    <li key={i.extrait}>
                      {i.libelles.length > 1 ? <>{i.libelles.length} impositions, montant commun :<ul className="rel">
                        {i.libelles.map((l) => <li key={l}>{l}</li>)}</ul></> : i.libelles[0]}{' '}
                      <b>{i.m2026 === null ? 'non chiffré' : fmtM(i.m2026)}</b> <Src ds={ds} doc={i.doc} page={i.page} />
                      <small>recouvrement : {i.recouvrement || 'non indiqué'}</small>
                    </li>
                  ))}
                </ul>
              </details>
            )
          })}
          <p className="muted small">
            Tableau 31 de l’annexe 3 du PLFSS 2026, prévisions 2026 ({fmtM(impositions.reduce((a, i) => a + (i.m2026 ?? 0), 0))} au
            total). Son périmètre dépasse les régimes de base : il inclut la CRDS (affectée à la CADES) et des recettes de fonds ou
            d’autres organismes ; il ne se compare donc pas aux montants ci-dessus. Le document n’imprime pas de total : la lecture
            n’est contrôlée que ligne par ligne. Une cellule de montant commune à plusieurs impositions est reprise telle quelle. La
            répartition entre caisses n’est pas reprise.
          </p>
        </>
      )}
      {regimes.length > 0 && (
        <>
          <h4>Subventions d’équilibre aux régimes spéciaux · {fmtM(totalRs)} <Src ds={ds} doc={regimes[0].doc} page={regimes[0].page} /></h4>
          <ul className="rel">
            {[...regimes].sort((a, b) => b.meur - a.meur).map((r) => (
              <li key={r.regime}>
                {r.regime} <b>{fmtM(r.meur)}</b>
                <small>← <a onClick={() => onJump(r.programme)}>{byId.get(r.programme)?.name ?? r.programme}</a>, action {r.action}</small>
              </li>
            ))}
          </ul>
          <p className="muted small">
            Tableau 17 de l’annexe 3 du PLFSS 2026 (PLF 2026). Chaque régime est rattaché à l’action du programme dont les crédits 2026
            du PAP valent son montant. Le document ne dit pas dans quelle ligne du tableau 5 ces subventions sont comptées : elles ne
            sont donc pas tracées vers une branche.
          </p>
        </>
      )}
    </>
  )
}

/** Dette sociale : le déficit de l'année, où il s'accumule (ACOSS), ce que la CADES rembourse ; et les chiffres qui,
 *  d'un document à l'autre ou dans le même, ne concordent pas. */
function Dette({ ds, t }: { ds: Dataset; t: DetteSociale }) {
  const liste = (ls: LigneSourcee[]) => (
    <ul className="rel">
      {ls.map((l) => <li key={l.libelle}>{l.libelle} <b>{fmtM(l.meur)}</b> <Src ds={ds} doc={l.doc} page={l.page} /></li>)}
    </ul>
  )
  const fin26 = t.acoss.find((l) => l.annee === 2026)
  const reste = t.cades.find((l) => l.libelle.startsWith('Dette restant'))
  const amort = t.cades.find((l) => l.libelle.startsWith('Amortissement'))
  // même encours CADES, daté d'une autre année par l'annexe 3 (à 0,1 Md€ près)
  const autreDate = reste ? t.cades_annexe3.filter((l) => Math.abs(l.meur - reste.meur) <= 100 && l.annee !== reste.annee) : []
  const acoss24 = t.acoss.find((l) => l.annee === 2024)
  const acossAutre = t.acoss_autre.filter((l) => acoss24 && l.annee === 2024 && Math.abs(l.meur - acoss24.meur) > 100)
  // l'autre chiffre est-il, à 0,2 Md€ près, le solde de trésorerie de la même année ? (dette ≠ trésorerie)
  const tresoDe = (l: LigneSourcee) => t.acoss_tresorerie.find((x) => x.annee === l.annee && Math.abs(Math.abs(x.meur) - l.meur) <= 200)
  const treso25 = t.acoss_tresorerie.find((x) => x.annee === 2025)
  return (
    <>
      <p className="small"><a href="dette-secu.html">Comment la Sécu gère-t-elle sa dette ? →</a></p>
      <dl>
        <dt>Déficit {t.deficit.annee} des <Gl id="regimes_base">régimes de base</Gl></dt>
        <dd><ProjetVote ds={ds} p={t.deficit.meur} src={t.deficit} v={t.deficit_vote} /></dd>
      </dl>

      <h4>Il s’accumule à l’<Gl id="acoss">ACOSS</Gl></h4>
      {fin26 && (
        <p className="small">
          Les reprises de dette par la CADES décidées en 2020 se sont achevées en 2024 ; depuis, les déficits restent à l’ACOSS,
          financés par des emprunts de court terme : « L’accumulation de dettes par l’ACOSS sans perspective d’amortissement ».{' '}
          <Src ds={ds} doc={fin26.doc} page={fin26.page} />
        </p>
      )}
      <p className="small muted">Dette sociale portée par l’ACOSS, prévisions d’octobre 2025 (avant le vote de la loi) :</p>
      {liste(t.acoss)}
      {fin26 && t.acoss_2026.length > 0 && <><p className="small muted">dont, fin 2026 :</p>{liste(t.acoss_2026)}</>}
      {t.acoss_constat.length > 0 && <><p className="small muted">Constaté, puis revu après la loi (Sénat, juin 2026) :</p>{liste(t.acoss_constat)}</>}
      {treso25 && (
        <p className="small muted">
          Sa trésorerie, elle, n’est qu’à {fmtM(treso25.meur)} fin 2025 <Src ds={ds} doc={treso25.doc} page={treso25.page} /> :
          les excédents passés des autres branches compensent une partie de la dette.
        </p>
      )}

      {t.lfss.length > 0 && (
        <>
          <h4>Ce que la loi votée a ajouté</h4>
          <p className="small">La loi de financement pour 2026, telle que votée, va plus loin que le projet présenté ici :</p>
          {liste(t.lfss)}
          <p className="small muted">La reprise par la CADES ne repousse pas l’échéance de 2033.</p>
        </>
      )}

      <h4>La <Gl id="cades">CADES</Gl> rembourse l’ancienne dette</h4>
      <dl>
        {amort && <><dt>Dette amortie en {amort.annee}</dt><dd><b>{fmtM(amort.meur)}</b> <Src ds={ds} doc={amort.doc} page={amort.page} /></dd></>}
        {reste && <><dt>Dette restant à amortir fin {reste.annee}</dt><dd><b>{fmtM(reste.meur)}</b> <Src ds={ds} doc={reste.doc} page={reste.page} /></dd></>}
      </dl>
      {t.cades_ressources.length > 0 && <><p className="small muted">Ses ressources en {t.cades_ressources[0].annee} :</p>{liste(t.cades_ressources)}</>}
      {t.cades_ressources.some((l) => l.libelle.startsWith('CRDS')) && (
        <p className="small muted">La <Gl id="crds">CRDS</Gl> n’existe que pour rembourser cette dette.</p>
      )}

      {(autreDate.length > 0 || acossAutre.length > 0) && (
        <>
          <h4>Les sources ne concordent pas</h4>
          <ul className="rel">
            {acoss24 && acossAutre.map((l) => (
              <li key={'a' + l.page}>
                <span className="warn">Dette de l’ACOSS fin 2024 :</span> {fmtM(acoss24.meur)} <Src ds={ds} doc={acoss24.doc} page={acoss24.page} />
                {' '}ou {fmtM(l.meur)} <Src ds={ds} doc={l.doc} page={l.page} />, dans le même rapport.
                {tresoDe(l) ? <> Le second correspond au solde de trésorerie de l’ACOSS ({fmtM(tresoDe(l)!.meur)}{' '}
                  <Src ds={ds} doc={tresoDe(l)!.doc} page={tresoDe(l)!.page} />), pas à sa dette.</> : ' Le rapport n’explique pas l’écart.'}
              </li>
            ))}
            {reste && autreDate.map((l) => (
              <li key={'c' + l.page}>
                <span className="warn">Dette restant à la CADES :</span> {fmtM(reste.meur)} fin {reste.annee} selon le rapport à la CCSS{' '}
                <Src ds={ds} doc={reste.doc} page={reste.page} />, mais fin {l.annee} selon l’annexe 3 du PLFSS <Src ds={ds} doc={l.doc} page={l.page} />.
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  )
}

/** Montant du projet de loi (sur lequel repose la carte) suivi, s'il existe, du montant voté par le Parlement. */
function ProjetVote({ ds, p, src, v }: {
  ds: Dataset; p: number; src?: { doc: number; page: number }; v?: { meur: number; doc: number; page: number } | null
}) {
  if (!v) return <><b>{fmtM(p)}</b>{src && <> <Src ds={ds} doc={src.doc} page={src.page} /></>}</>
  return (
    <span className="pv">
      <b>{fmtM(v.meur)}</b> voté <Src ds={ds} doc={v.doc} page={v.page} />
      <small>projet : {fmtM(p)}{src && <> <Src ds={ds} doc={src.doc} page={src.page} /></>}</small>
    </span>
  )
}

const NOTE_VOTE = 'Projet : projet de loi de financement d’octobre 2025, sur lequel reposent la carte (surface des îles) et tout le détail des fiches. ' +
  'Voté : loi de financement définitive, adoptée le 16 décembre 2025, qui ne fixe que les totaux par branche et ceux de l’ONDAM.'

const NOTE_VOTE_ETAT = 'Projet : projet de loi de finances d’octobre 2025 (projets annuels de performances), sur lequel reposent la carte (surface des îles) et tout le détail des fiches. ' +
  'Voté : loi de finances pour 2026 (loi n° 2026-103 du 19 février 2026), crédits par mission et programme, avant toute loi de finances rectificative.'

function Ensemble({ ds, e, vue, financeurs, onJump }: {
  ds: Dataset; e: NonNullable<Detail['ensemble']>; vue: 'recettes' | 'depenses'; financeurs: DNode[]; onJump: (id: string) => void
}) {
  const vo = e.vote
  if (e.branches && e.total && vue === 'recettes') {
    const fin = financeurs.filter((n) => n.kind === 'ressource')
    return (
      <>
        <dl>
          {vo && e.total.produits !== undefined && (<><dt>Recettes 2026</dt>
            <dd><ProjetVote ds={ds} p={e.total.produits ?? 0} src={e.total} v={{ meur: vo.total.recettes, doc: vo.total.doc, page: vo.total.page }} /></dd></>)}
          <dt>Résultat net 2026</dt>
          <dd><ProjetVote ds={ds} p={e.total.resultat} src={e.total} v={vo && { meur: vo.total.solde, doc: vo.total.doc, page: vo.total.page }} /></dd>
          {e.recu_etat && (<><dt>Reçu de l’État (produits)</dt><dd>{fmtM(e.recu_etat.meur)} <Src ds={ds} doc={e.recu_etat.doc} page={e.recu_etat.page} /></dd></>)}
        </dl>
        {fin.length > 0 && (
          <>
            <h4>Qui la finance</h4>
            <ul className="rel">
              {fin.map((n) => (
                <li key={n.id}>← <a onClick={() => onJump(n.id)}>{n.name}</a> <b>{fmtM(n.budget)}</b></li>
              ))}
            </ul>
            <p className="muted small">Le détail de chaque recette (cotisations, CSG, impôts affectés…) est dans la fiche de chaque financeur.</p>
          </>
        )}
        {vo && <p className="muted small">{NOTE_VOTE}</p>}
      </>
    )
  }
  if (e.branches && e.total) {
    const somme = e.branches.reduce((a, b) => a + b.charges, 0)
    return (
      <>
        <dl>
          <dt><Gl id="regimes_base">Charges nettes 2026 des régimes de base</Gl></dt>
          <dd><ProjetVote ds={ds} p={e.total.charges} src={e.total} v={vo && { meur: vo.total.depenses, doc: vo.total.doc, page: vo.total.page }} /></dd>
          <dt>Résultat net 2026</dt>
          <dd><ProjetVote ds={ds} p={e.total.resultat} src={e.total} v={vo && { meur: vo.total.solde, doc: vo.total.doc, page: vo.total.page }} /></dd>
        </dl>
        <h4>Charges par <Gl id="branche">branche</Gl></h4>
        <ul className="rel">
          {[...e.branches].sort((a, b) => b.charges - a.charges).map((b) => {
            const v = vo?.branches.find((x) => x.nom === b.nom)
            return (
              <li key={b.nom}>
                {b.nom} <b>{fmtM(b.charges)}</b>{' '}
                <small className="pct">{((100 * b.charges) / somme).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %</small>
                <small>résultat {fmtM(b.resultat)}</small>
                {v && <small> · voté : charges {fmtM(v.depenses)}, résultat {fmtM(v.solde)}</small>}
              </li>
            )
          })}
        </ul>
        {vo && <p className="muted small">{NOTE_VOTE}</p>}
        {e.retraites_cor && e.retraites_cor.length > 0 && <Retraites ds={ds} lignes={e.retraites_cor} aa={e.agirc_arrco} vieillesse={e.branches.find((b) => b.nom === 'Vieillesse')?.charges} />}
        {e.ondam && e.ondam.length > 0 && <Ondam ds={ds} lignes={e.ondam} vote={vo?.ondam} eco={e.ondam_economies} />}
        <p className="muted small">
          La somme des branches ({fmtM(somme)}) dépasse le total des régimes de base ({fmtM(e.total.charges)}) : les transferts
          entre branches sont neutralisés dans le total. Ce tableau ne couvre que les régimes obligatoires de base de la Sécurité sociale : ni les régimes complémentaires, ni
          les pensions des fonctionnaires de l’État (mission « Pensions » du budget de l’État). Ces dépenses sont hors du budget de l’État : elles ne s’ajoutent pas aux 816 Md€ de la racine,
          et une partie de leur financement (« reçu de l’État », TVA affectée) provient de l’État.
        </p>
      </>
    )
  }
  const tr = e.transferts ?? []
  const total = tr.reduce((a, t) => a + t.meur, 0)
  const groupes = Object.keys(GROUPES).filter((g) => tr.some((t) => t.groupe === g))
  const sub = (g: string) => tr.filter((t) => t.groupe === g).reduce((a, t) => a + t.meur, 0)
  if (vue === 'depenses') return (
    <>
      {e.depenses_apul && (
        <dl>
          <dt>Dépenses des <Gl id="apul">administrations publiques locales</Gl> ({e.depenses_apul.annee})</dt>
          <dd><b>{fmtM(e.depenses_apul.meur)}</b> <Src ds={ds} doc={e.depenses_apul.doc} page={e.depenses_apul.page} /></dd>
        </dl>
      )}
      {e.niveaux && e.niveaux.length > 0 && <Niveaux ds={ds} niveaux={e.niveaux} soldes={e.soldes_cn ?? []} />}
      {e.fonctions && e.fonctions.length > 0 && <Fonctions ds={ds} niveaux={e.fonctions} />}
      <p className="muted small">
        Les dépenses propres des collectivités sont des montants constatés (2024 pour les administrations publiques locales, 2025 par
        niveau) : elles sont affichées à titre de repère, sans être comparées aux montants 2026 de l’État. Elles sont hors du budget de
        l’État : elles ne s’ajoutent pas aux 816 Md€ de la racine.
      </p>
    </>
  )
  return (
    <>
      <dl>
        <dt>Transferts financiers élargis de l’État, 2026</dt>
        <dd><b>{fmtM(total)}</b> {tr[0] && <Src ds={ds} doc={tr[0].doc} page={tr[0].page} />}</dd>
      </dl>
      {groupes.map((g) => (
        <div key={g}>
          <h4>{GROUPES[g]} · {fmtM(sub(g))}</h4>
          <ul className="rel">
            {tr.filter((t) => t.groupe === g).sort((a, b) => b.meur - a.meur).map((t) => (
              <li key={t.libelle}>
                {t.libelle} <b>{fmtM(t.meur)}</b>{' '}
                <small className="pct">{((100 * t.meur) / total).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %</small>
              </li>
            ))}
          </ul>
        </div>
      ))}
      <p className="muted small">
        Les montants de transferts sont ceux du PLF 2026. Une partie (ex. mission « Relations avec les collectivités territoriales »)
        est déjà comptée dans les programmes de l’État : ils ne s’ajoutent pas aux 816 Md€ de la racine.
      </p>
    </>
  )
}

function Niveaux({ ds, niveaux, soldes }: {
  ds: Dataset
  niveaux: NonNullable<NonNullable<Detail['ensemble']>['niveaux']>
  soldes: NonNullable<NonNullable<Detail['ensemble']>['soldes_cn']>
}) {
  const total = niveaux.reduce((a, n) => a + n.total, 0)
  const couleurs = ['#e5a35a', '#5ab0e5', '#7fd1a0', '#c58af0']
  return (
    <>
      <h4>Qui dépense ? Par niveau, {niveaux[0].annee} (constaté) · {fmtM(total)}</h4>
      <div className="ventil">
        <div className="ventil-bar">
          {niveaux.map((n, i) => (
            <span key={n.code} style={{ width: `${(100 * n.total) / total}%`, background: couleurs[i % couleurs.length] }} title={`${n.nom} : ${fmtM(n.total)}`} />
          ))}
        </div>
        <ul className="rel">
          {niveaux.map((n, i) => (
            <li key={n.code}>
              <i style={{ background: couleurs[i % couleurs.length] }} />
              {n.nom} <b>{fmtM(n.total)}</b> <Src ds={ds} doc={n.doc} page={n.page} />
              <div className="small muted">
                fonctionnement {fmtM(n.fonctionnement)} (dont personnel {fmtM(n.personnel)}, interventions {fmtM(n.intervention)}) · investissement{' '}
                {fmtM(n.investissement)} · concours de l’État reçus {fmtM(n.concours)}
              </div>
            </li>
          ))}
        </ul>
        <p className="muted small">
          Budgets principaux, hors remboursements de dette, hors syndicats et budgets annexes (OFGL, exercice {niveaux[0].annee}, valeurs
          provisoires). Les flux entre niveaux (par exemple les subventions des régions au bloc communal) ne sont pas neutralisés :
          cette somme n’est ni les {fmtM(329700)} des administrations publiques locales de 2024, ni les transferts de l’État ci-dessus.
          Les quatre niveaux somment la fiche « ensemble des collectivités locales » du même document.
        </p>
      </div>
      {soldes.length > 0 && (
        <>
          <h4>Solde 2025 en comptabilité nationale</h4>
          <ul className="rel">
            {soldes.map((x) => (
              <li key={x.libelle}>{x.libelle === 'ODAL' ? <Gl id="odal">ODAL</Gl> : x.libelle} <b>{fmtM(x.meur)}</b> <Src ds={ds} doc={x.doc} page={x.page} /></li>
            ))}
          </ul>
          <p className="muted small">
            Le solde par niveau n’est pas celui des tableaux ci-dessus (capacité ou besoin de financement des budgets principaux) : le
            document l’exprime en comptabilité nationale. Communes, départements et régions ne somment pas le solde des collectivités
            locales, le texte ne détaillant pas les autres.
          </p>
        </>
      )}
    </>
  )
}

const COULEURS_FONCTION = ['#8b95ad', '#e5645a', '#6aa3e8', '#c58af0', '#e5a35a', '#7fd1a0', '#4fb8a8', '#e0b84c', '#d98ab8']

function Fonctions({ ds, niveaux }: { ds: Dataset; niveaux: NonNullable<NonNullable<Detail['ensemble']>['fonctions']> }) {
  const [code, setCode] = useState(niveaux[niveaux.length > 2 ? 2 : 0].code)
  const n = niveaux.find((x) => x.code === code) ?? niveaux[0]
  const total = n.groupes.reduce((a, g) => a + g.meur, 0)
  const noms = niveaux[0].groupes.map((g) => g.groupe)
  return (
    <>
      <h4>Pour quoi dépensent-ils ? Par fonction, {n.annee} (constaté)</h4>
      <div className="onglets">
        {niveaux.map((x) => (
          <button key={x.code} className={x.code === code ? 'on' : ''} onClick={() => setCode(x.code)}>
            {x.code === 'gfp' ? 'Groupements' : x.code === 'regions' ? 'Régions' : x.code === 'departements' ? 'Départements' : 'Communes'}
          </button>
        ))}
      </div>
      <div className="ventil">
        <p className="small"><b>{n.nom}</b> · {fmtM(total)} <Src ds={ds} doc={n.doc} page={n.page} /></p>
        <div className="ventil-bar">
          {n.groupes.map((g) => (
            <span key={g.groupe} style={{ width: `${(100 * g.meur) / total}%`, background: COULEURS_FONCTION[noms.indexOf(g.groupe) % 9] }} title={`${g.groupe} : ${fmtM(g.meur)}`} />
          ))}
        </div>
        <ul className="rel">
          {[...n.groupes].sort((a, b) => b.meur - a.meur).map((g) => (
            <li key={g.groupe}>
              <i style={{ background: COULEURS_FONCTION[noms.indexOf(g.groupe) % 9] }} />
              {g.groupe} <b>{fmtM(g.meur)}</b>{' '}
              <small className="pct">{((100 * g.meur) / total).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %</small>
            </li>
          ))}
        </ul>
        <p className="muted small">
          Fonctionnement hors charges financières plus investissement hors remboursements de dette, budgets principaux, valeurs
          provisoires (OFGL, annexe 2F). Seules les collectivités tenues de ventiler leurs dépenses par fonction sont comptées : pour le
          bloc communal, les communes d’au moins 3 500 habitants et les groupements concernés. Les totaux diffèrent donc de ceux
          du tableau par niveau ci-dessus. Les neuf groupes somment la ligne « total » de chaque fiche.
        </p>
      </div>
    </>
  )
}

function Destinataires({ ds, lignes, src }: {
  ds: Dataset
  lignes: { categorie: number; libelle: string; cp26: number | null }[]
  src?: { doc: number; page: number }
}) {
  const total = lignes.reduce((a, l) => a + (l.cp26 ?? 0), 0)
  if (total <= 0) return null
  const ls = lignes.filter((l) => (l.cp26 ?? 0) > 0).sort((a, b) => (b.cp26 ?? 0) - (a.cp26 ?? 0))
  return (
    <div className="ventil">
      <div className="ventil-bar">
        {ls.map((l) => (
          <span key={l.categorie} style={{ width: `${(100 * (l.cp26 ?? 0)) / total}%`, background: CATEGORIE_COLOR[l.categorie] ?? '#8fa0b8' }}
                title={`${l.libelle} : ${fmtM(l.cp26)}`} />
        ))}
      </div>
      <ul className="rel">
        {ls.map((l) => (
          <li key={l.categorie}>
            <i style={{ background: CATEGORIE_COLOR[l.categorie] ?? '#8fa0b8' }} />
            {l.libelle} <b>{fmtM(l.cp26)}</b>{' '}
            <small className="pct">{((100 * (l.cp26 ?? 0)) / total).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %</small>
          </li>
        ))}
      </ul>
      <p className="muted small">
        Crédits de paiement 2026 du titre 6, par catégorie de bénéficiaires telle que classée dans le PAP (catégories 61 à 66).
        {src ? <> Source : <Src ds={ds} doc={src.doc} page={src.page} />.</> : ' Somme des programmes détaillés.'}
      </p>
    </div>
  )
}

function Ventilation({ ds, lignes, src }: {
  ds: Dataset
  lignes: { titre: number; cp26: number | null }[]
  src?: { doc: number; page: number }
}) {
  const total = lignes.reduce((a, l) => a + (l.cp26 ?? 0), 0)
  if (total <= 0) return null
  return (
    <div className="ventil">
      <div className="ventil-bar">
        {lignes.filter((l) => (l.cp26 ?? 0) > 0).map((l) => (
          <span key={l.titre} style={{ width: `${(100 * (l.cp26 ?? 0)) / total}%`, background: TITRE_COLOR[l.titre] }}
                title={`${TITRE_LABEL[l.titre]} : ${fmtM(l.cp26)}`} />
        ))}
      </div>
      <ul className="rel">
        {lignes.filter((l) => (l.cp26 ?? 0) > 0).sort((a, b) => (b.cp26 ?? 0) - (a.cp26 ?? 0)).map((l) => (
          <li key={l.titre}>
            <i style={{ background: TITRE_COLOR[l.titre] }} />
            <Gl id={`titre_${l.titre}`}>{TITRE_LABEL[l.titre]}</Gl> <b>{fmtM(l.cp26)}</b>{' '}
            <small className="pct">{((100 * (l.cp26 ?? 0)) / total).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %</small>
          </li>
        ))}
      </ul>
      {src && <p className="muted small">Source : <Src ds={ds} doc={src.doc} page={src.page} /></p>}
    </div>
  )
}

function FragmentRow({ label, children }: { label: React.ReactNode; children: React.ReactNode }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </>
  )
}

/** Appréciations publiées par le ministère dans le jeu de données RAP, dans l'ordre d'affichage. */
const ATTEINTES: { cle: string; libelle: string; classe: string }[] = [
  { cle: 'cible atteinte', libelle: 'cible atteinte', classe: 'ok' },
  { cle: 'amélioration', libelle: 'amélioration sans atteindre la cible', classe: 'mieux' },
  { cle: 'absence amélioration', libelle: 'ni cible atteinte ni amélioration', classe: 'non' },
  { cle: 'donnée non renseignée', libelle: 'donnée non renseignée', classe: 'vide' },
  { cle: 'donnée non retenue', libelle: 'donnée non retenue', classe: 'vide' },
  { cle: '', libelle: 'sans appréciation', classe: 'vide' },
]

/** Indicateurs de performance du programme (RAP) : décompte des appréciations, puis liste par objectif. */
function PerformanceProgramme({ ds, prog, bilan }: {
  ds: Dataset; prog: string; bilan: { annee: number; n: number; atteinte: Record<string, number>; manquee_deux_ans: number }
}) {
  const [liste, setListe] = useState<IndicateurPerf[] | null>(null)
  const [ouvert, setOuvert] = useState(false)
  const [seulsManques, setSeulsManques] = useState(false)
  const deuxAns = (x: IndicateurPerf) => manquee(x.atteinte) && manquee(x.precedent?.atteinte)
  useEffect(() => {
    let vivant = true
    loadPerformance().then((p) => vivant && setListe(p?.[prog] ?? []))
    return () => { vivant = false }
  }, [prog])
  const objectifs = useMemo(() => {
    const m = new Map<string, IndicateurPerf[]>()
    for (const x of liste ?? []) if (!seulsManques || deuxAns(x)) m.set(x.objectif, [...(m.get(x.objectif) ?? []), x])
    return [...m]
  }, [liste, seulsManques])
  const source = (x: { doc: number; page: number | null }) =>
    x.page !== null ? <Src ds={ds} doc={x.doc} page={x.page} /> : (
      <a className="src" href={ds.documents[String(x.doc)]?.url} target="_blank" rel="noreferrer"
         title="RAP absent du corpus ou tableau introuvable : la source est le jeu de données du ministère">données</a>
    )
  // unité ajoutée aux seules valeurs chiffrées (« Non déterminé », « Sans objet » restent tels quels)
  const val = (v: string | null, u: string | null) => (v ? `${v}${u && /\d/.test(v) && !/^nb$/i.test(u) ? ` ${u}` : ''}` : '—')
  return (
    <>
      <h3><Gl id="indicateur_performance">Performance</Gl> {bilan.annee} (<Gl id="rap">RAP</Gl>)</h3>
      <div className="perf-barre" aria-hidden>
        {ATTEINTES.map((a) => bilan.atteinte[a.cle] ? (
          <i key={a.cle} className={a.classe} style={{ flex: bilan.atteinte[a.cle] }} />
        ) : null)}
      </div>
      <ul className="perf-bilan">
        {ATTEINTES.map((a) => bilan.atteinte[a.cle] ? (
          <li key={a.cle}>
            <span className={`perf-pastille ${a.classe}`} /> {a.libelle[0].toUpperCase() + a.libelle.slice(1)} : <b>{bilan.atteinte[a.cle]}</b>
          </li>
        ) : null)}
      </ul>
      {bilan.manquee_deux_ans > 0 && (
        <p className="perf-deux-ans">
          Cible manquée en {bilan.annee - 1} <b>et</b> en {bilan.annee} : <b>{bilan.manquee_deux_ans}</b>{' '}
          <button className="lienBouton" onClick={() => { setSeulsManques(true); setOuvert(true) }}>voir lesquels</button>
        </p>
      )}
      <button className="lienBouton" onClick={() => { setSeulsManques(false); setOuvert((o) => seulsManques || !o) }}>
        {ouvert && !seulsManques ? 'Masquer' : 'Voir'} les {bilan.n} indicateur{bilan.n > 1 ? 's' : ''}
      </button>
      {ouvert && liste && objectifs.map(([obj, xs]) => (
        <div key={obj} className="perf-objectif">
          <h4>{obj}</h4>
          <ul className="perf-liste">
            {xs.map((x, i) => {
              const a = ATTEINTES.find((t) => t.cle === (x.atteinte ?? '')) ?? ATTEINTES[ATTEINTES.length - 1]
              return (
                <li key={i}>
                  <div className="perf-nom">
                    <span className={`perf-pastille ${a.classe}`} title={a.libelle} />
                    <span>{x.indicateur}{x.sous_indicateur && <span className="muted"> — {x.sous_indicateur}</span>}</span>
                  </div>
                  <div className="perf-chiffres">
                    {x.annee} : <b>{val(x.realise, x.unite)}</b> pour une cible de {val(x.cible, x.unite)}
                    {x.sens && <span className="muted"> (évolution souhaitée : {x.sens.toLowerCase()})</span>}
                    {(x.realise_n1 || x.realise_n2) && (
                      <span className="muted"> · {x.annee - 2} : {val(x.realise_n2, x.unite)} · {x.annee - 1} : {val(x.realise_n1, x.unite)}</span>
                    )}{' '}
                    {source(x)}
                  </div>
                  {x.precedent && (
                    <div className="perf-chiffres muted">
                      {deuxAns(x) && <span className="perf-badge">manquée 2 ans de suite</span>}
                      {x.annee - 1} : {val(x.precedent.realise, x.unite)} pour une cible de {val(x.precedent.cible, x.unite)}
                      {x.precedent.atteinte && <> ({x.precedent.atteinte})</>}{' '}
                      {source(x.precedent)}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        </div>
      ))}
      <p className="muted small">
        Objectifs et indicateurs choisis par le ministère ; l’appréciation de chaque résultat est celle qu’il publie
        (jeu de données « Performance de la dépense »), elle n’est pas recalculée ici. Un indicateur ne mesure qu’une
        partie de l’action du programme. L’année précédente est rapprochée par programme et libellés identiques
        (indicateur et sous-indicateur) ; un indicateur renommé ou nouveau n’a donc pas d’historique. Les chiffres de l’année précédente sont ceux publiés
        alors : le ministère a pu les réviser depuis.
      </p>
    </>
  )
}

/** Actions et sous-actions du programme : montant (CP 2026) et, au clic, le texte de présentation du PAP. */
function ActionsProgramme({ ds, prog, actions, cible }: { ds: Dataset; prog: string; actions: ActionProg[]; cible: string | null }) {
  const [ouvertes, setOuvertes] = useState<Set<string>>(() => new Set())
  const refCible = useRef<HTMLLIElement>(null)
  // texte complet, seulement sur demande (« Lire la suite »)
  const [complets, setComplets] = useState<Record<string, string>>({})
  const lireSuite = (code: string) =>
    loadTextesActions().then((t) => {
      const x = t?.[`${prog}#${code}`]
      if (x) setComplets((c) => ({ ...c, [code]: x }))
    })
  useEffect(() => {
    if (!cible) return
    const t = setTimeout(() => refCible.current?.scrollIntoView({ block: 'center', behavior: 'smooth' }), 100)
    return () => clearTimeout(t)
  }, [cible])
  const racines = actions.filter((a) => !a.code.includes('.'))
  const total = racines.reduce((s, a) => s + (a.cp ?? 0), 0)
  const basculer = (code: string) =>
    setOuvertes((o) => {
      const n = new Set(o)
      if (n.has(code)) n.delete(code)
      else n.add(code)
      return n
    })
  const ligne = (a: ActionProg, sous: boolean) => {
    const part = total > 0 && a.cp ? (100 * a.cp) / total : 0
    const ouverte = ouvertes.has(a.code)
    return (
      <li key={a.code} ref={a.code === cible ? refCible : undefined}
          className={`action ${sous ? 'sous' : ''} ${a.code === cible ? 'cible' : ''}`}>
        <div className="action-tete" onClick={() => a.description && basculer(a.code)}
             role={a.description ? 'button' : undefined} aria-expanded={a.description ? ouverte : undefined}>
          <span className="action-code">{a.code}</span>
          <span className="action-nom">{a.libelle}</span>
          <b className="action-montant">{fmtM(a.cp)}</b>
          {a.description && <span className="action-plus" aria-hidden>{ouverte ? '−' : '+'}</span>}
        </div>
        {!sous && <div className="action-barre"><i style={{ width: `${Math.min(100, part)}%` }} /></div>}
        {ouverte && a.description && (
          <blockquote className="action-texte">
            {(complets[a.code] ?? a.description).split('\n').map((p, i) => <p key={i}>{p}</p>)}
            {a.tronque && !complets[a.code] && (
              <button className="lienBouton" onClick={() => lireSuite(a.code)}>Lire la suite…</button>
            )}
            <Src ds={ds} doc={a.doc} page={a.description_page ?? a.page} />
          </blockquote>
        )}
      </li>
    )
  }
  return (
    <>
      <h3><Gl id="action">Actions</Gl> du programme</h3>
      <ul className="actions">
        {racines.map((r) => [ligne(r, false), ...actions.filter((a) => a.code.startsWith(`${r.code}.`)).map((a) => ligne(a, true))])}
      </ul>
      <p className="muted small">
        Crédits de paiement 2026 par action (tableau « Éléments de synthèse du programme »{' '}
        <Src ds={ds} doc={actions[0].doc} page={actions[0].page} />), personnel compris. Le texte est recopié du PAP.
      </p>
    </>
  )
}
