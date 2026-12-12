import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Sigma from 'sigma'
import { sdfCircle, sdfDiamond, sdfSquare, layerFill, pathLine, pathCurved } from 'sigma/rendering'
import type Graph from 'graphology'
import { loadActions, loadDataset, fmtM, type Actions, type Dataset, type DNode, type Kind, type Monde } from './dataset'
import { buildGraph, pathFromRoot } from './graph'
import Panel from './Panel'
import Lexique, { LexiqueContext } from './Lexique'
import Ministeres from './Ministeres'
import Dysfonctionnements from './Dysfonctionnements'
import Recherche from './Recherche'
import { CarteCouche } from './carte/couche'
import { lieuGouffre } from './carte/mer'
import { enMer, estIle, ileCentrale } from './carte/relief'
import { territoires, type Territoire } from './carte/territoires'
import './App.css'

const STORAGE_KEY = 'bercyverse:revealed:v2'
const FOG = '#46547a'
/** Types de nœuds filtrables (la racine reste toujours affichée). */
const TYPES: { kind: Kind; label: string }[] = [
  { kind: 'mission', label: 'Missions' },
  { kind: 'programme', label: 'Programmes' },
  { kind: 'categorie', label: 'Catégories d’opérateurs' },
  { kind: 'operateur', label: 'Opérateurs' },
  { kind: 'ensemble', label: 'Ensembles hors budget de l’État' },
  { kind: 'branche', label: 'Branches de la Sécu' },
  { kind: 'ressource', label: 'Financeurs de la Sécu' },
  { kind: 'recette', label: 'Recettes de la Sécu' },
  { kind: 'groupe', label: 'Groupes (impôts, ONDAM)' },
  { kind: 'imposition', label: 'Impositions affectées' },
  { kind: 'poste', label: 'Postes de dépense de la Sécu' },
  { kind: 'hors_liste_plf', label: 'Hors liste PLF' },
]
// nœuds : disque, losange ou carré selon le type, rempli de la couleur du territoire, pictogramme sombre par-dessus ;
// liens : droits pour la hiérarchie, courbes pour les flux d'argent
const PRIMITIVES = {
  nodes: { shapes: [sdfCircle(), sdfDiamond(), sdfSquare()], layers: [layerFill()] },
  edges: { paths: [pathLine(), pathCurved()] },
}

function loadRevealed(root: string): Set<string> {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) return new Set(JSON.parse(raw) as string[])
  } catch {
    /* stockage indisponible */
  }
  return new Set([root])
}

/** Lien partagé : #/o/<id>?via=a,b,c  (via = chemin de découverte depuis la racine). */
function parseHash(): { id: string | null; via: string[] } {
  const m = location.hash.match(/^#\/o\/([\w-]+)(?:\?via=([\w,-]*))?/)
  if (!m) return { id: null, via: [] }
  return { id: m[1], via: m[2] ? m[2].split(',').filter(Boolean) : [] }
}

export default function App() {
  const [ds, setDs] = useState<Dataset | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    loadDataset().then(setDs, (e: Error) => setError(e.message))
  }, [])
  if (error) return <div className="app center">Erreur : {error}</div>
  if (!ds) return <div className="app center">Chargement de l’administration…</div>
  return <Explorer dsTout={ds} />
}

const MONDES: { id: Monde; label: string; racine: string }[] = [
  { id: 'etat', label: 'État', racine: 'etat' },
  { id: 'secu', label: 'Sécurité sociale', racine: 'secu' },
]
const mondeDe = (n?: DNode) => n?.monde ?? 'etat'

/** Le monde affiché : ses nœuds, ses liens internes, sa racine (pour la Sécu, le nœud « secu » tient le rôle de la racine). */
function vueMonde(ds: Dataset, monde: Monde): Dataset {
  const racine = MONDES.find((m) => m.id === monde)!.racine
  if (monde === 'etat' && !ds.nodes.some((n) => n.monde)) return ds // données antérieures aux mondes
  const nodes = ds.nodes.filter((n) => mondeDe(n) === monde).map((n) => (n.id === racine && n.kind !== 'root' ? { ...n, kind: 'root' as Kind, parent: null } : n))
  const ids = new Set(nodes.map((n) => n.id))
  const terr = new Set(nodes.map((n) => n.territory))
  return { ...ds, root: racine, nodes, edges: ds.edges.filter((e) => ids.has(e.s) && ids.has(e.t)), territories: ds.territories.filter((t) => terr.has(t.id)) }
}

function Explorer({ dsTout }: { dsTout: Dataset }) {
  const byIdTout = useMemo(() => new Map<string, DNode>(dsTout.nodes.map((n) => [n.id, n])), [dsTout])
  const [monde, setMonde] = useState<Monde>(() => {
    const { id } = parseHash()
    if (id && byIdTout.has(id)) return mondeDe(byIdTout.get(id))
    try { return localStorage.getItem('bercyverse:monde') === 'secu' ? 'secu' : 'etat' } catch { return 'etat' }
  })
  useEffect(() => {
    try { localStorage.setItem('bercyverse:monde', monde) } catch { /* ignoré */ }
  }, [monde])
  const ds = useMemo(() => vueMonde(dsTout, monde), [dsTout, monde])
  const containerRef = useRef<HTMLDivElement>(null)
  const sigmaRef = useRef<Sigma | null>(null)
  // vue « carte » (îles en relief, rivières, brouillard) ou vue « graphe » (nœuds et liens)
  const [carte, setCarte] = useState<boolean>(() => {
    try { return localStorage.getItem('bercyverse:carte') !== '0' } catch { return true }
  })
  // chaque vue a sa disposition : îles (cx, cy) pour la carte, disques imbriqués (x, y) pour le graphe
  // sur la carte, chaque catégorie d'opérateurs est un territoire autour de ses membres ; son nœud se place au cœur
  // du territoire, là où son nom est écrit
  const { dsVue, terr } = useMemo(() => {
    if (!carte) return { dsVue: ds, terr: new Map<string, Territoire>() }
    const nodes = ds.nodes.map((n) => ({ ...n, x: n.cx ?? n.x, y: n.cy ?? n.y }))
    const terr = territoires(nodes)
    for (const n of nodes) {
      const t = terr.get(n.id)
      if (t) [n.x, n.y] = t.centre
    }
    // la dette sociale n'est pas une terre : son nœud se pose au centre du maelström, en mer
    const dette = nodes.find(enMer)
    if (dette) [dette.x, dette.y] = lieuGouffre(nodes, ds.root)
    return { dsVue: { ...ds, nodes }, terr }
  }, [ds, carte])
  const graph: Graph = useMemo(() => buildGraph(dsVue), [dsVue])
  const byId = byIdTout // les fiches, la recherche et les listes voient tous les mondes

  const [revealed, setRevealed] = useState<Set<string>>(() => {
    const base = loadRevealed(dsTout.root)
    for (const id of [...base]) if (!byId.has(id)) base.delete(id) // identifiants obsolètes
    base.add(dsTout.root)
    base.add(ds.root)
    const { id, via } = parseHash()
    if (id && byId.has(id)) {
      for (const v of via) if (byId.has(v)) base.add(v)
      base.add(id)
    }
    return base
  })
  const [selected, setSelected] = useState<string | null>(() => {
    const { id } = parseHash()
    return id && byId.has(id) ? id : null
  })
  const [toast, setToast] = useState<string | null>(null)
  // actions et sous-actions des programmes (fichier chargé après la carte) ; action à montrer dans la fiche
  const [actions, setActions] = useState<Actions | null>(null)
  useEffect(() => {
    loadActions().then(setActions)
  }, [])
  const [actionCible, setActionCible] = useState<{ prog: string; code: string } | null>(null)
  const [min, setMin] = useState<{ focus?: string } | null>(null)
  const [lexique, setLexique] = useState<{ focus?: string } | null>(null)
  const ouvrirLexique = useCallback((id?: string) => {
    if (document.pointerLockElement) document.exitPointerLock()
    setLexique({ focus: id })
  }, [])

  const [menu, setMenu] = useState(false)
  const carteRef = useRef(carte)
  carteRef.current = carte
  const carteHote = useRef<HTMLDivElement>(null)
  const coucheRef = useRef<CarteCouche | null>(null)
  const [dysf, setDysf] = useState(false)
  const [surligne, setSurligne] = useState(false)
  const controles = useMemo(() => new Set(ds.nodes.filter((n) => (n.detail.controles?.length ?? 0) > 0).map((n) => n.id)), [ds])
  const surligneRef = useRef(false)
  surligneRef.current = surligne
  const [masques, setMasques] = useState<Set<Kind>>(new Set())
  const kindOf = useMemo(() => new Map(ds.nodes.map((n) => [n.id, n.kind])), [ds])
  // carte de la Sécu : une île occupe le centre à la place de Bercy ; le marqueur de la racine, posé sur sa capitale, est masqué
  const racineSousIle = useMemo(() => !!ileCentrale(ds), [ds])
  const racineSousIleRef = useRef(racineSousIle)
  racineSousIleRef.current = racineSousIle
  // îles de la carte (enfants de la racine) : leur nom est écrit par la couche carte
  const iles = useMemo(() => new Set(ds.nodes.filter((n) => estIle(n, ds.root)).map((n) => n.id)), [ds])
  const masquesRef = useRef(masques)
  masquesRef.current = masques
  const estMasque = useCallback((id: string) => masquesRef.current.has(kindOf.get(id) as Kind), [kindOf])
  const basculer = (k: Kind) =>
    setMasques((prev) => {
      const n = new Set(prev)
      if (n.has(k)) n.delete(k)
      else n.add(k)
      return n
    })
  const nbParType = useMemo(() => {
    const m = new Map<Kind, number>()
    for (const n of ds.nodes) if (!carte || revealed.has(n.id)) m.set(n.kind, (m.get(n.kind) ?? 0) + 1)
    return m
  }, [ds, revealed, carte])
  const revealedRef = useRef(revealed)
  const selectedRef = useRef(selected)
  revealedRef.current = revealed
  selectedRef.current = selected

  const frontier = useMemo(() => {
    const f = new Set<string>()
    for (const id of revealed) if (graph.hasNode(id)) for (const n of graph.neighbors(id)) if (!revealed.has(n)) f.add(n) // nœuds de l'autre monde : ignorés
    return f
  }, [revealed, graph])
  const frontierRef = useRef(frontier)
  frontierRef.current = frontier

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify([...revealed]))
    } catch {
      /* ignoré */
    }
    sigmaRef.current?.refresh()
    coucheRef.current?.maj(revealed, frontier, selected, estMasque)
  }, [revealed, selected, masques, surligne, frontier])

  const reveal = useCallback((id: string) => {
    setRevealed((prev) => (prev.has(id) ? prev : new Set(prev).add(id)))
  }, [])

  const focusNode = useCallback((id: string, ratio = 0.12) => {
    const s = sigmaRef.current
    if (!s) return
    const d = s.getNodeDisplayData(id)
    if (d) s.getCamera().animate({ x: d.x, y: d.y, ratio }, { duration: 600 })
  }, [])

  /** Cadre la caméra sur un ensemble de nœuds (par défaut : tout ce qui est découvert ou en brouillard). */
  const fitView = useCallback((ids: Set<string>) => {
    const s = sigmaRef.current
    if (!s) return
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity
    for (const id of ids) {
      const d = s.getNodeDisplayData(id)
      if (!d) continue
      x0 = Math.min(x0, d.x); x1 = Math.max(x1, d.x)
      y0 = Math.min(y0, d.y); y1 = Math.max(y1, d.y)
    }
    if (!isFinite(x0)) return
    const span = Math.max(x1 - x0, y1 - y0)
    // le panneau de gauche flotte sur la carte : on cadre dans la partie visible, à sa droite (sur grand écran seulement ;
    // sur téléphone, il est en haut et ne masque pas les côtés)
    const W = s.getContainer().clientWidth, H = s.getContainer().clientHeight
    const hud = document.querySelector('.hud')?.getBoundingClientRect()
    const L = hud && hud.height < H * 0.8 && W > 760 ? Math.min(hud.right + 8, W * 0.45) : 0
    const cx = (x0 + x1) / 2
    const cible = { x: cx, y: (y0 + y1) / 2, ratio: Math.min(1.2, Math.max(0.05, span * 1.3 * W / (W - L))) }
    if (L) {
      // point de la carte qui serait affiché au milieu de la partie visible : on décale la caméra pour y mettre le centre
      const q = s.viewportToFramedGraph({ x: (W + L) / 2, y: H / 2 }, { cameraState: { ...cible, angle: 0 } })
      cible.x = 2 * cx - q.x
    }
    s.getCamera().animate(cible, { duration: 500 })
  }, [])

  const mondeRef = useRef(monde)
  mondeRef.current = monde
  const changerMonde = useCallback((m: Monde) => {
    if (m === mondeRef.current) return
    setMonde(m)
    const racine = MONDES.find((x) => x.id === m)!.racine
    setRevealed((prev) => (prev.has(racine) ? prev : new Set(prev).add(racine)))
  }, [])
  const select = useCallback(
    (id: string | null) => {
      if (id && byIdTout.has(id)) changerMonde(mondeDe(byIdTout.get(id))) // une fiche d'un autre monde ouvre sa carte
      setSelected(id)
      if (id) {
        reveal(id)
        // Mobile : la fiche couvre le bas de l'écran (46vh) ; on amène le nœud au centre de la partie visible.
        const s = sigmaRef.current
        const d = s?.getNodeDisplayData(id)
        if (s && d && window.matchMedia('(max-width: 700px)').matches) {
          const { width: W, height: H } = s.getDimensions()
          const cible = s.viewportToFramedGraph({ x: W / 2, y: H * 0.27 })
          const cam = s.getCamera().getState()
          s.getCamera().animate({ x: cam.x + d.x - cible.x, y: cam.y + d.y - cible.y }, { duration: 400 })
        }
        history.replaceState(null, '', `#/o/${id}`)
      } else {
        history.replaceState(null, '', location.pathname)
      }
    },
    [reveal, byIdTout, changerMonde],
  )

  // Instance Sigma (vue carte)
  useEffect(() => {
    if (!containerRef.current) return
    const s = new Sigma(graph, containerRef.current, {
      primitives: PRIMITIVES,
      styles: {
        nodes: { shape: { attribute: 'shape' }, color: { attribute: 'color' }, size: { attribute: 'size' }, label: { attribute: 'label' }, labelColor: '#e8ecf4', ...(carteRef.current ? { labelFont: "Georgia, 'Times New Roman', serif" } : {}) },
        edges: { path: { attribute: 'path' }, color: { attribute: 'color' }, size: { attribute: 'size' } },
      },
      settings: { enableCameraRotation: false, minCameraRatio: 0.02, maxCameraRatio: 4, labelRenderedSizeThreshold: 8, labelDensity: 0.35, labelGridCellSize: 200 },
      nodeReducer: (id, data) => {
        const rev = !carteRef.current || revealedRef.current.has(id) // vue graphe : tout est visible d'emblée
        const fr = frontierRef.current.has(id)
        const res = { ...data }
        res.labelColor = '#e8ecf4'
        if (estMasque(id)) {
          res.visibility = 'hidden'
          return res
        }
        if (carteRef.current) {
          // sur la carte, des marqueurs discrets : le relief et les rivières portent l'information
          const k = kindOf.get(id)
          res.size = Math.min(data.size, k === 'root' ? 10 : k === 'ensemble' ? 12 : k === 'mission' || k === 'branche' || k === 'ressource' ? 8 : k === 'programme' ? 5.5 : 4)
          if (k === 'root') res.labelVisibility = 'hidden'
          if ((k === 'root' && racineSousIleRef.current) || k === 'dette') { // la racine sous l'île centrale ; la dette : le maelström
            res.visibility = 'hidden'
            return res
          }
        }
        if (rev) {
          res.zIndex = 2
          if (surligneRef.current) {
            if (controles.has(id)) {
              res.color = '#ff5a4d'
              res.size = data.size * 1.5
              res.labelVisibility = 'visible'
              res.zIndex = 4
            } else res.color = '#2a3148'
          }
          if (id === ds.root || id === 'secu' || id === 'collectivites') res.labelVisibility = 'visible'
          if (carteRef.current && id === ds.root) res.labelVisibility = 'hidden' // « BERCY » est écrit par la carte
          if (id === selectedRef.current) {
            res.highlighted = true
            res.labelVisibility = 'visible'
            res.zIndex = 3
          }
        } else if (fr) {
          res.color = FOG
          res.label = '?'
          res.size = Math.max(7.5, data.size * 0.7)
          res.zIndex = 1
        } else {
          res.visibility = 'hidden'
        }
        if (carteRef.current) {
          // la carte dessine ses propres symboles ; le nœud Sigma reste pour le clic et l'étiquette
          res.color = '#00000000'
          if (!revealedRef.current.has(id) || iles.has(id) || terr.has(id)) res.label = '' // nom des territoires écrit par la carte
        }
        return res
      },
      edgeReducer: (edge, data) => {
        if (carteRef.current) return { ...data, visibility: 'hidden' as const } // rivières, routes et liaisons dessinées par la carte
        const [a, b] = graph.extremities(edge)
        if (estMasque(a) || estMasque(b)) return { ...data, visibility: 'hidden' as const }
        return data // vue graphe : tout est visible d'emblée
      },
    })
    sigmaRef.current = s
    // Nos reducers ne lisent que l'état de l'application (exploration, sélection, filtres), et l'application appelle
    // refresh() quand il change. Sigma, par prudence, les suppose dépendants de son propre état (zoom, déplacement) et
    // retraitait tous les nœuds et liens au début et à la fin de chaque cran de zoom. On lui dit qu'ils n'en dépendent pas.
    const interne = s as unknown as { internals?: { nodeStyleAnalysis?: { dependency: string } }; edgeStyleAnalysis?: { dependency: string } }
    if (interne.internals?.nodeStyleAnalysis) interne.internals.nodeStyleAnalysis.dependency = 'static'
    if (interne.edgeStyleAnalysis) interne.edgeStyleAnalysis.dependency = 'static'
    if (carteRef.current && carteHote.current) {
      coucheRef.current = new CarteCouche(s, dsVue, carteHote.current, terr)
      coucheRef.current.maj(revealedRef.current, frontierRef.current, selectedRef.current, estMasque)
    }
    // Zone de clic élargie : les marqueurs font quelques pixels, un clic à côté prend le point visible le plus proche.
    const pointProche = (x: number, y: number, rayon: number): string | null => {
      let best: string | null = null
      let bestD = rayon * rayon
      graph.forEachNode((id) => {
        if (estMasque(id)) return
        if (carteRef.current && !revealedRef.current.has(id) && !frontierRef.current.has(id)) return
        const d = s.getNodeDisplayData(id)
        if (!d) return
        const p = s.framedGraphToViewport(d)
        const dist = (p.x - x) ** 2 + (p.y - y) ** 2
        if (dist < bestD) {
          bestD = dist
          best = id
        }
      })
      return best
    }
    const rayonClic = (e: MouseEvent | TouchEvent) => ('touches' in e || (e as PointerEvent).pointerType === 'touch' ? 32 : 22)
    s.on('clickNode', ({ node }) => select(node))
    s.on('clickStage', ({ event }) => select(coucheRef.current?.nomSous(event.x, event.y) ?? pointProche(event.x, event.y, rayonClic(event.original))))
    s.on('moveBody', ({ event }) => {
      const conteneur = s.getContainer()
      conteneur.style.cursor = coucheRef.current?.nomSous(event.x, event.y) || pointProche(event.x, event.y, 22) ? 'pointer' : ''
    })
    const sel = selectedRef.current
    const t = setTimeout(
      () => (sel ? focusNode(sel) : fitView(carteRef.current ? new Set([...revealedRef.current, ...frontierRef.current]) : new Set(graph.nodes()))),
      150,
    )
    return () => {
      clearTimeout(t)
      coucheRef.current?.detruire()
      coucheRef.current = null
      s.kill()
      sigmaRef.current = null
    }
  }, [graph, select, focusNode, fitView, estMasque, controles, carte, dsVue, terr, kindOf])

  const node = selected ? byId.get(selected) : null

  const share = async () => {
    if (!selected) return
    const path = pathFromRoot(graph, ds.root, selected).filter((p) => p !== selected)
    const url = `${location.origin}${location.pathname}#/o/${selected}${path.length ? `?via=${path.join(',')}` : ''}`
    try {
      await navigator.clipboard.writeText(url)
      setToast('Lien copié — la ramification sera révélée pour la personne qui l’ouvrira.')
    } catch {
      setToast(url)
    }
    setTimeout(() => setToast(null), 3500)
  }

  const resetFog = () => {
    setRevealed(new Set([dsTout.root, ds.root]))
    select(null)
    setTimeout(() => fitView(new Set([ds.root, ...graph.neighbors(ds.root)])), 50)
  }
  const revealAll = () => setRevealed(new Set(dsTout.nodes.map((n) => n.id)))
  const jump = (id: string) => {
    const autre = mondeDe(byIdTout.get(id)) !== monde
    select(id)
    if (!autre) setTimeout(() => focusNode(id), 50) // sinon la nouvelle carte se centre d'elle-même sur la sélection
  }
  // Depuis la recherche : on révèle le chemin depuis la racine (comme un lien partagé), puis on y va.
  const decouvrir = (id: string) => {
    const chemin: string[] = []
    for (let c: string | null | undefined = id; c; c = byIdTout.get(c)?.parent) chemin.push(c)
    setRevealed((prev) => new Set([...prev, ...chemin]))
    jump(id)
  }
  const decouvrirAction = (prog: string, code: string) => {
    decouvrir(prog)
    setActionCible({ prog, code })
  }

  // Dépenses de l'État révélées : crédits de paiement 2026 des programmes découverts (les programmes sont disjoints :
  // aucun montant n'est compté deux fois). Les opérateurs, flux et ensembles hors État ne s'y ajoutent pas.
  const depensesRevelees = useMemo(
    () => dsTout.nodes.filter((n) => n.kind === 'programme' && revealed.has(n.id)).reduce((a, n) => a + (n.budget ?? 0), 0),
    [dsTout, revealed],
  )
  const depensesTotal = dsTout.nodes.find((n) => n.id === dsTout.root)?.budget ?? 0
  const decouvertsMonde = useMemo(() => ds.nodes.filter((n) => revealed.has(n.id)).length, [ds, revealed])
  const missionsSeen = carte ? ds.territories.filter((t) => revealed.has(t.id)) : ds.territories

  return (
    <LexiqueContext.Provider value={ouvrirLexique}>
    <div className={`app${node ? ' avec-fiche' : ''}${menu ? ' menu-ouvert' : ''}`}>
      {carte && <div ref={carteHote} className="carte-couche" />}
      <div ref={containerRef} className="canvas" />

      <Recherche ds={dsTout} actions={actions} revealed={revealed} onPickNode={decouvrir} onPickAction={decouvrirAction} onPickMinistere={(id) => setMin({ focus: id })} />

      <header className="hud">
        <h1>Bercyverse</h1>
        <div className="mondes" role="tablist" aria-label="Carte affichée">
          {MONDES.map((m) => (
            <button key={m.id} role="tab" aria-selected={monde === m.id} className={monde === m.id ? 'actif' : ''}
                    onClick={() => { select(null); changerMonde(m.id) }}>
              {m.label}
            </button>
          ))}
        </div>
        {carte && <div className="progress">
          <div className="bar">
            <div style={{ width: `${(decouvertsMonde / ds.nodes.length) * 100}%` }} />
          </div>
          <span>
            {decouvertsMonde} / {ds.nodes.length} nœuds découverts
            {monde === 'etat' && <> · {fmtM(depensesRevelees)} de dépenses de l’État révélées sur {fmtM(depensesTotal)}</>}
            {monde === 'secu' && <> · régimes de base de la Sécurité sociale, hors budget de l’État</>}
          </span>
        </div>}
        <button className="menu-toggle" onClick={() => setMenu(!menu)} aria-expanded={menu}>
          {menu ? 'Fermer le menu' : 'Menu et filtres'}
        </button>
        <div className="hud-corps">
        <div className="legend">
          {missionsSeen.slice(0, 12).map((t) => (
            <span key={t.id}>
              <i style={{ background: t.color }} />
              {t.name}
            </span>
          ))}
          {missionsSeen.length > 12 && <span>+{missionsSeen.length - 12} autres missions</span>}
        </div>
        <fieldset className="types">
          <legend>Types affichés</legend>
          {TYPES.filter((t) => ds.nodes.some((n) => n.kind === t.kind)).map((t) => (
            <label key={t.kind}>
              <input type="checkbox" checked={!masques.has(t.kind)} onChange={() => basculer(t.kind)} />
              {t.label} <small>{nbParType.get(t.kind) ?? 0}</small>
            </label>
          ))}
        </fieldset>
        <div className="actions">
          <button onClick={() => {
            const v = !carte
            setCarte(v)
            setMenu(false)
            try { localStorage.setItem('bercyverse:carte', v ? '1' : '0') } catch { /* ignoré */ }
          }}>
            {carte ? 'Vue graphe' : 'Vue carte'}
          </button>
          {carte && <button onClick={resetFog}>Recommencer</button>}
          {carte && <button onClick={revealAll}>Tout révéler</button>}
          <button onClick={() => setMin({})}>Ministères</button>
          <button onClick={() => setDysf(true)}>Contrôles</button>
          <button onClick={() => ouvrirLexique()}>Lexique</button>
        </div>
        <a className="budgetLien" href="budget.html">Comment se fait le budget de l’État ? →</a>
        <a className="budgetLien" href="dette.html">Comment l’État finance-t-il sa dette ? →</a>
        <a className="budgetLien" href="dette-secu.html">Comment la Sécu gère-t-elle sa dette ? →</a>
        <a className="budgetLien" href="instances.html">Commissions, comités, hauts conseils : combien, à quoi bon ? →</a>
        <a className="budgetLien" href="recits.html">L’individu face à l’administration : des récits →</a>
        <p className="demo">
          Données du PLF 2026 (PAP et liste des opérateurs). Extraction automatisée : en cas de doute, la
          source de chaque montant est liée dans la fiche.
        </p>
        </div>
      </header>

      {node && (
        <Panel ds={dsTout} node={node} byId={byId} actions={actions?.[node.id] ?? null} actionCible={actionCible?.prog === node.id ? actionCible.code : null} onJump={jump} onMinistere={(id) => setMin({ focus: id })} onShare={share} onClose={() => select(null)} />
      )}
      {min && <Ministeres key={min.focus ?? 'liste'} ds={dsTout} byId={byId} revealed={revealed} focus={min.focus} onJump={jump} onClose={() => setMin(null)} />}
      {dysf && <Dysfonctionnements ds={dsTout} byId={byId} revealed={revealed} surligne={surligne} onSurligne={setSurligne} onJump={decouvrir} onClose={() => setDysf(false)} />}
      {lexique && <Lexique focus={lexique.focus} onClose={() => setLexique(null)} />}
      {toast && <div className="toast">{toast}</div>}
    </div>
    </LexiqueContext.Provider>
  )
}
