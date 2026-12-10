// Couche « carte » sous le graphe Sigma : relief, côtes, brouillard d'exploration, rivières (subventions pour charges
// de service public) et routes (transferts) en arbre depuis chaque programme, routes maritimes entre îles, symboles
// cartographiques des nœuds.
//
// Performance : la carte est peinte dans un canvas une fois et demie plus grand que l'écran, à l'arrêt de la caméra.
// Pendant un déplacement ou un zoom, seul son transform CSS bouge (composité, rien n'est repeint). Les calculs lourds
// (image d'ensemble, relief détaillé d'une zone) tournent dans un worker. Seuls les flux animés de la sélection sont
// en SVG (quelques éléments).
import type Sigma from 'sigma'
import type { Dataset, DNode } from '../dataset'
import { fmtM } from '../dataset'
import { champ, ileCentrale, ilesCentrales, masqueVide, R_BERCY, rayonBranche, rayonCentral, tamponner, type Champ, type Tampon } from './relief'
import { arbre, type Nature, type Pt, type Segment } from './reseau'
import { embouchure, type Territoire } from './territoires'

const SVGNS = 'http://www.w3.org/2000/svg'
const SCSP = 'Subvention pour charges de service public'
const REPOS_MS = 110 // délai sans mouvement de caméra avant de repeindre
const MARGE = 0.25 // débord de chaque côté, en fraction de l'écran
const ENCRE = '#1b160f', PAPIER = '#f1e8cf'
/** Devises des terres inexplorées, à la manière du « Hic sunt dracones » des vieilles cartes. */
const DEVISES: Record<string, string> = { etat: 'Hic sunt comitia Theodulica', secu: 'Hic sunt tributa' } // par racine de carte
const RAYON_GOUFFRE = 44 // unités de la carte

const ptsD = (p: Pt[]) => 'M' + p.map(([x, y]) => `${x.toFixed(2)},${y.toFixed(2)}`).join('L')
/** Épaisseur à l'écran (px) d'un cours d'eau ou d'une route, selon le montant. */
const largeur = (m: number) => Math.min(7, 0.7 + Math.sqrt(m) / 14)
/** Arc entre deux îles qui contourne Bercy (disque `centre`, `rayon`) : on le courbe du côté opposé
 *  à Bercy, de plus en plus fort, jusqu'à ce qu'il passe au large. Renvoie le tracé et son milieu. */
const arcAuLarge = (a: Pt, b: Pt, k0: number, centre: Pt, rayon: number): { d: string; mid: Pt } => {
  const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2, dx = b[0] - a[0], dy = b[1] - a[1]
  // la normale (-dy, dx) pointe-t-elle à l'opposé de Bercy ?
  const signe = -dy * (mx - centre[0]) + dx * (my - centre[1]) >= 0 ? 1 : -1
  let k = k0 * signe
  const loin = (k: number) => {
    const cx = mx - dy * k, cy = my + dx * k
    for (let i = 1; i < 24; i++) {
      const t = i / 24, u = 1 - t
      const x = u * u * a[0] + 2 * u * t * cx + t * t * b[0], y = u * u * a[1] + 2 * u * t * cy + t * t * b[1]
      if (Math.hypot(x - centre[0], y - centre[1]) < rayon) return false
    }
    return true
  }
  while (!loin(k) && Math.abs(k) < 2) k += 0.08 * signe
  const cx = mx - dy * k, cy = my + dx * k
  return { d: `M${a[0]},${a[1]}Q${cx},${cy} ${b[0]},${b[1]}`, mid: [(a[0] + 2 * cx + b[0]) / 4, (a[1] + 2 * cy + b[1]) / 4] }
}

interface Cam { kx: number; ky: number; ax: number; ay: number; ratio: number }

/** Peint un disque de maelström de `S` px de côté : traînées d'écume en spirale qui s'enroulent vers un entonnoir
 *  sombre. `large` porte le fond et l'anneau extérieur, `coeur` l'entonnoir ; aléa fixe, donc toujours le même dessin. */
function peindreMaelstrom(ctx: CanvasRenderingContext2D, S: number, part: 'large' | 'coeur') {
  let graine = part === 'large' ? 0x5eed : 0xc0e4
  const alea = () => { graine = (graine * 1664525 + 1013904223) >>> 0; return graine / 2 ** 32 }
  const R = S / 2
  ctx.clearRect(0, 0, S, S)
  ctx.save(); ctx.translate(R, R)
  const disque = (r: number, stops: [number, string][]) => {
    const gr = ctx.createRadialGradient(0, 0, 0, 0, 0, r)
    for (const [o, c] of stops) gr.addColorStop(o, c)
    ctx.fillStyle = gr; ctx.beginPath(); ctx.arc(0, 0, r, 0, Math.PI * 2); ctx.fill()
  }
  if (part === 'large')
    disque(R, [[0, '#010307'], [0.22, '#04101b'], [0.5, 'rgba(12,38,56,0.92)'], [0.8, 'rgba(18,50,68,0.45)'], [1, 'rgba(18,50,68,0)']])
  // traînées : arcs de spirale logarithmique, l'eau tournant vers le centre
  const [n, rMin, rMax] = part === 'large' ? [170, 0.3, 0.97] : [110, 0.07, 0.42]
  ctx.lineCap = 'round'
  for (let i = 0; i < n; i++) {
    const r0 = R * (rMin + (rMax - rMin) * Math.sqrt(alea())), th0 = alea() * Math.PI * 2
    const span = 0.5 + alea() * (part === 'large' ? 1.1 : 1.8), serre = part === 'large' ? 0.22 : 0.38
    const ecume = alea() < 0.45
    const rel = r0 / R
    const op = (ecume ? 0.35 + 0.45 * alea() : 0.18 + 0.25 * alea()) * Math.min(1, (1 - rel) * 3.2)
    ctx.strokeStyle = ecume ? `rgba(222,238,246,${op.toFixed(3)})` : `rgba(96,160,186,${op.toFixed(3)})`
    ctx.lineWidth = Math.max(0.6, (0.4 + 1.8 * alea()) * (0.5 + rel) * (S / 260))
    ctx.beginPath()
    for (let k = 0; k <= 22; k++) {
      const t = (span * k) / 22, r = r0 * Math.exp(-serre * t), th = th0 + t
      if (k === 0) ctx.moveTo(r * Math.cos(th), r * Math.sin(th)); else ctx.lineTo(r * Math.cos(th), r * Math.sin(th))
    }
    ctx.stroke()
  }
  // embruns
  for (let i = 0; i < (part === 'large' ? 90 : 40); i++) {
    const r = R * (rMin + (rMax - rMin) * alea()), th = alea() * Math.PI * 2
    ctx.fillStyle = `rgba(236,246,250,${(0.25 + 0.5 * alea()).toFixed(2)})`
    ctx.beginPath(); ctx.arc(r * Math.cos(th), r * Math.sin(th), Math.max(0.5, alea() * S / 260), 0, Math.PI * 2); ctx.fill()
  }
  if (part === 'coeur') { // l'entonnoir : un puits noir bordé d'une lèvre d'écume, rougi au fond (le déficit)
    disque(R * 0.14, [[0, '#000000'], [0.55, 'rgba(40,6,8,0.98)'], [0.85, 'rgba(90,24,22,0.7)'], [1, 'rgba(90,24,22,0)']])
    ctx.strokeStyle = 'rgba(230,240,246,0.55)'; ctx.lineWidth = Math.max(0.8, S / 300)
    ctx.beginPath(); ctx.arc(0, 0, R * 0.135, 0, Math.PI * 2); ctx.stroke()
  }
  // bord fondu dans la mer
  ctx.globalCompositeOperation = 'destination-in'
  disque(part === 'large' ? R : R * 0.5, [[0, 'rgba(0,0,0,1)'], [0.75, 'rgba(0,0,0,1)'], [1, 'rgba(0,0,0,0)']])
  ctx.restore()
}

export class CarteCouche {
  private s: Sigma
  private ds: Dataset
  private hote: HTMLElement
  private canvas: HTMLCanvasElement
  private ctx: CanvasRenderingContext2D
  private svg: SVGSVGElement
  private gAnim: SVGElement
  private c: Champ
  private worker: Worker
  private masque: Float32Array
  private eclaires = new Set<string>()
  private tampons: Tampon[] = []
  private byId: Map<string, DNode>
  private imp: (m: number) => number
  private voisins = new Map<string, Set<string>>()
  private couleurs: string[]

  private segs: { sg: Segment; w: number; riv: boolean; path: Path2D; d: string }[] = []
  private routes: { a: DNode; b: DNode }[] = []
  private liaisons: { a: string; b: string; meur: number; n: number; path: Path2D; mid: Pt }[] = []
  private croises: { s: DNode; t: DNode; d: string }[] = []
  private amarres: { ile: DNode; a: Pt }[] = []
  private noms: { ile: DNode; taille: number }[] = []
  private rayonSym = new Map<string, number>()
  private terr: Map<string, Territoire>
  /** Cadres des noms de territoires peints (coordonnées de la vue), pour le clic. */
  private cadresNoms: { id: string; x0: number; y0: number; x1: number; y1: number }[] = []
  private devisesPos: Pt[] = []
  private devise = ''
  /** Gouffre du déficit : en mer, alimenté par les îles dont le résultat est négatif (fiche de l'ensemble). */
  private gouffre: { p: Pt; total: number; courants: { ile: DNode; meur: number; path: Path2D }[] } | null = null
  private cadreGouffre: { x0: number; y0: number; x1: number; y1: number } | null = null
  private maelstrom: HTMLCanvasElement[] = []
  private centrale: string | undefined // île posée au centre à la place de Bercy
  private dimW = 0
  private dimH = 0
  private dernierePeinture = 0

  private fond: ImageBitmap | null = null
  private zone: { img: ImageBitmap; x0: number; y0: number; x1: number; y1: number; cote: Path2D; coteB: Path2D; niv: Path2D } | null = null

  private revealed = new Set<string>()
  private frontier = new Set<string>()
  private selection: string | null = null
  private animSel: string | null | undefined = undefined
  private masqueType: (id: string) => boolean = () => false

  private ref: Cam | null = null
  private minuterie = 0
  private mort = false
  private idZone = 0
  private idEnsemble = 0
  private zoneVue = ''
  // une seule demande de zone à la fois au worker ; la plus récente attend son tour, les intermédiaires sont oubliées
  private zoneEnCours = false
  private zoneAttente: Record<string, unknown> | null = null
  private zoneMasque = -1 // version du masque de la zone affichée
  private versionMasque = 0
  private ensembleEnvoye = -1
  private dpr = Math.min(window.devicePixelRatio || 1, 1.5)

  constructor(s: Sigma, ds: Dataset, hote: HTMLElement, terr: Map<string, Territoire> = new Map()) {
    this.s = s
    this.terr = terr
    this.ds = ds
    this.hote = hote
    this.c = champ(ds)
    this.masque = masqueVide(this.c)
    this.byId = new Map(ds.nodes.map((n) => [n.id, n]))
    const maxRecu = Math.max(1, ...this.c.recu.values())
    this.imp = (m: number) => Math.log10(1 + m) / Math.log10(1 + maxRecu)
    const tc = new Map(ds.territories.map((t) => [t.id, t.color]))
    this.couleurs = this.c.iles.map((id) => tc.get(this.byId.get(id)!.territory) ?? '#8b95ad')

    while (hote.firstChild) hote.removeChild(hote.firstChild)
    this.canvas = document.createElement('canvas')
    this.ctx = this.canvas.getContext('2d')!
    this.svg = document.createElementNS(SVGNS, 'svg') as SVGSVGElement
    this.gAnim = document.createElementNS(SVGNS, 'g')
    this.svg.appendChild(this.gAnim)
    hote.append(this.canvas, this.svg)

    this.worker = new Worker(new URL('./zone.worker.ts', import.meta.url), { type: 'module' })
    this.worker.postMessage({
      type: 'donnees',
      zone: { sources: this.c.sources, grilleSrc: this.c.grilleSrc, couleurs: this.couleurs },
      ensemble: { res: this.c.res, borne: this.c.borne, pas: this.c.pas, H: this.c.H, dom: this.c.dom, couleurs: this.couleurs },
    })
    this.worker.onmessage = (e) => this.recevoir(e.data)

    const ile = this.c.ileDe
    const flux = ds.edges.filter((e) => e.kind === 'flux' && this.byId.has(e.s) && this.byId.has(e.t))
    const nature = (n?: string[]): Nature => (n && n.includes('Transferts') && !n.includes(SCSP) ? 'transfert' : 'scsp')
    for (const n of ds.nodes) if (n.kind === 'programme' && n.parent && this.byId.get(n.parent)?.kind === 'mission')
      this.routes.push({ a: this.byId.get(n.parent)!, b: n })
    for (const p of ds.nodes.filter((n) => n.kind === 'programme')) {
      const centre = this.byId.get(ile.get(p.id)!)!
      for (const nat of ['scsp', 'transfert'] as const) {
        const cibles = flux.filter((e) => e.s === p.id && ile.get(e.t) === ile.get(p.id) && nature(e.natures) === nat)
          .map((e) => { const [x, y] = this.arrivee(e.t, [p.x, p.y]); return { id: e.t, x, y, meur: e.amount ?? 0 } })
        if (!cibles.length) continue
        for (const sg of arbre(p.id, [p.x, p.y], cibles, nat, [centre.x, centre.y])) {
          const d = ptsD(sg.pts)
          this.segs.push({ sg, w: largeur(sg.meur), riv: nat === 'scsp', path: new Path2D(d), d })
        }
      }
    }
    // gros flux d'abord en dessous, petits par-dessus
    this.segs.sort((a, b) => b.sg.meur - a.sg.meur)
    const rc = this.byId.get(ds.root)!
    const centrale = ileCentrale(ds)?.id, rCentre = rayonCentral(ds)
    this.centrale = centrale
    const bercy: Pt = [rc.x, rc.y], auLarge = rCentre * 1.45
    // une route qui part de l'île centrale ou d'une de ses presqu'îles n'a pas à la contourner
    const centrales = ilesCentrales(ds)
    const contour = (a: string, b: string) => (centrales.has(a) || centrales.has(b) ? 0 : auLarge)
    const paires = new Map<string, { a: string; b: string; meur: number; n: number }>()
    for (const e of flux) {
      const a = ile.get(e.s)!, b = ile.get(e.t)!
      if (a === b || a === ds.root || b === ds.root) continue
      const [x, y] = [a, b].sort()
      const k = `${x}|${y}`
      const l = paires.get(k) ?? { a: x, b: y, meur: 0, n: 0 }
      l.meur += e.amount ?? 0; l.n += 1
      paires.set(k, l)
      const S = this.byId.get(e.s)!, T = this.byId.get(e.t)!
      this.croises.push({ s: S, t: T, d: arcAuLarge([S.x, S.y], this.arrivee(T.id, [S.x, S.y]), 0.12, bercy, contour(a, b)).d })
    }
    for (const l of paires.values()) {
      const A = this.byId.get(l.a)!, B = this.byId.get(l.b)!
      const r = arcAuLarge([A.x, A.y], [B.x, B.y], 0.15, bercy, contour(l.a, l.b))
      this.liaisons.push({ ...l, path: new Path2D(r.d), mid: r.mid })
    }
    const racine = this.byId.get(ds.root)!
    for (const n of ds.nodes) if (n.parent === ds.root) {
      const a = Math.atan2(n.y - racine.y, n.x - racine.x)
      if (!centrales.has(n.id))
        this.amarres.push({ ile: n, a: [racine.x + Math.cos(a) * rCentre * 1.1, racine.y + Math.sin(a) * rCentre * 1.1] })
      this.noms.push({ ile: n, taille: [...ile.values()].filter((x) => x === n.id).length })
    }
    for (const n of ds.nodes) this.voisins.set(n.id, new Set())
    for (const e of ds.edges) { this.voisins.get(e.s)?.add(e.t); this.voisins.get(e.t)?.add(e.s) }
    for (const n of ds.nodes) if (['operateur', 'categorie', 'hors_liste_plf', 'recette', 'imposition', 'poste', 'groupe'].includes(n.kind))
      this.rayonSym.set(n.id, 2 + 3.2 * this.imp(n.kind === 'recette' ? (n.budget ?? 0) : (this.c.recu.get(n.id) ?? 0))) // une recette : ce qu'elle verse

    // devise : une par carte, en mer, à l'intérieur de l'archipel (donc toujours dans le cadrage), au point le plus éloigné
    // des terres ; l'écart horizontal compte trois fois moins que le vertical, le texte étant bien plus large que haut
    const devise = DEVISES[ds.root]
    if (devise) {
      const xs = ds.nodes.map((n) => n.x), ys = ds.nodes.map((n) => n.y)
      const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
      const mx = (x1 - x0) * 0.1, my = (y1 - y0) * 0.1
      // Bercy est une grande île autour de la racine : l'écart s'y mesure depuis sa côte (avec son nom, écrit dessous)
      const ecart = (p: Pt) => Math.min(...ds.nodes.map((n) => n.kind === 'root' && !this.centrale
        ? Math.max(Math.hypot(n.x - p[0], n.y - p[1]) - R_BERCY * 1.4, 0)
        : Math.max(Math.abs(n.x - p[0]) / 3, Math.abs(n.y - p[1]))))
      let best: Pt = [(x0 + x1) / 2, y0 + my], score = -1
      for (let i = 0; i <= 24; i++) for (let j = 0; j <= 24; j++) {
        const p: Pt = [x0 + mx + ((x1 - x0 - 2 * mx) * i) / 24, y0 + my + ((y1 - y0 - 2 * my) * j) / 24]
        const s = ecart(p)
        if (s > score) { score = s; best = p }
      }
      this.devisesPos.push(best)
      this.devise = devise
    }

    // gouffre : le déficit de l'ensemble posé en mer, au point libre le plus proche du centre (loin de la devise),
    // et un courant depuis chaque île en déficit, d'autant plus large que son déficit est grand
    const ens = racine.detail?.ensemble
    if (ens?.total && ens.total.resultat < 0 && ens.branches) {
      const iles = ds.nodes.filter((n) => n.parent === ds.root)
      const deficits = ens.branches.filter((b) => b.resultat < 0).map((b) => {
        const slug = b.nom.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9]+/g, '-')
        return { ile: iles.find((n) => n.id.endsWith('-' + slug)), meur: -b.resultat }
      }).filter((d): d is { ile: DNode; meur: number } => !!d.ile)
      const xs = iles.map((n) => n.x), ys = iles.map((n) => n.y)
      const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
      const terre = (p: Pt) => Math.min(...ds.nodes.filter((n) => n.kind !== 'root').map((n) => Math.hypot(n.x - p[0], n.y - p[1])))
      const dev = this.devisesPos[0]
      let best: Pt = [0, 0], score = -Infinity
      for (let i = 0; i <= 30; i++) for (let j = 0; j <= 30; j++) {
        const p: Pt = [x0 + ((x1 - x0) * i) / 30, y0 + ((y1 - y0) * j) / 30]
        if (dev && Math.abs(p[0] - dev[0]) < 160 && Math.abs(p[1] - dev[1]) < 70) continue
        // la mer la plus dégagée, à peine retenue vers le centre de l'archipel
        const s = terre(p) - 0.25 * Math.hypot(p[0] - racine.x, p[1] - racine.y)
        if (s > score) { score = s; best = p }
      }
      this.gouffre = {
        p: best, total: -ens.total.resultat,
        courants: deficits.map((d) => {
          // le courant part de la côte, côté gouffre : au-delà du nœud de l'île le plus avancé dans cette direction
          const L = Math.hypot(best[0] - d.ile.x, best[1] - d.ile.y), ux = (best[0] - d.ile.x) / L, uy = (best[1] - d.ile.y) / L
          const avance = Math.max(rayonBranche(d.ile.budget) * 0.6, ...ds.nodes.filter((n) => this.c.ileDe.get(n.id) === d.ile.id)
            .map((n) => (n.x - d.ile.x) * ux + (n.y - d.ile.y) * uy)) + 14
          const a: Pt = [d.ile.x + ux * avance, d.ile.y + uy * avance], b: Pt = [best[0] - ux * 22, best[1] - uy * 22]
          return { ...d, path: new Path2D(arcAuLarge(a, b, 0.1, best, 0).d) }
        }),
      }
    }
    this.dessiner = this.dessiner.bind(this)
    s.on('afterRender', this.dessiner)
  }

  /** Dévoile le terrain autour d'un nœud découvert ; un programme éclaire aussi le cours de ses grands fleuves. */
  private eclairer(id: string) {
    const n = this.byId.get(id)
    if (!n || this.eclaires.has(id)) return
    this.eclaires.add(id)
    const t = (x: number, y: number, r: number) => { tamponner(this.c, this.masque, x, y, r); this.tampons.push({ x, y, r }) }
    switch (n.kind) {
      case 'root': t(n.x, n.y, this.centrale ? 34 : R_BERCY * 1.5); break // île centrale : dévoilée comme une capitale
      case 'ensemble': t(n.x, n.y, 75); break
      case 'branche':
      case 'ressource':
      case 'mission': t(n.x, n.y, 34); break
      case 'programme': {
        t(n.x, n.y, 24)
        const tronc = this.segs.filter((x) => x.sg.source === id).reduce((m, x) => Math.max(m, x.sg.meur), 0)
        for (const x of this.segs) if (x.sg.source === id && x.sg.meur >= 0.15 * tronc) for (const p of x.sg.pts) t(p[0], p[1], 7 + 9 * this.imp(x.sg.meur))
        break
      }
      default: {
        t(n.x, n.y, 12 + 22 * this.imp(this.c.recu.get(id) ?? 0))
        for (const x of this.segs) if (x.sg.feuille && x.sg.feuilles[0] === id) for (const p of x.sg.pts) t(p[0], p[1], 9)
      }
    }
  }

  /** À appeler quand l'exploration, la sélection ou les filtres changent. */
  maj(revealed: Set<string>, frontier: Set<string>, selection: string | null, masqueType?: (id: string) => boolean) {
    if (this.mort) return
    if (masqueType) this.masqueType = masqueType
    this.revealed = revealed
    this.frontier = frontier
    this.selection = selection
    if ([...this.eclaires].some((id) => !revealed.has(id))) { this.masque = masqueVide(this.c); this.eclaires.clear(); this.tampons = [] }
    let change = false
    for (const id of revealed) if (!this.eclaires.has(id)) { this.eclairer(id); change = true }
    if (change) this.versionMasque++
    if (this.ensembleEnvoye !== this.versionMasque) {
      this.ensembleEnvoye = this.versionMasque
      this.worker.postMessage({ type: 'ensemble', id: ++this.idEnsemble, masque: this.masque.slice() })
    }
    this.peindre()
  }

  private recevoir(m: { type: string; id: number; img: ImageBitmap; cote?: string; coteBrouillard?: string; niveaux?: string; x0?: number; y0?: number; x1?: number; y1?: number }) {
    if (this.mort) return
    if (m.type === 'ensemble') {
      if (m.id !== this.idEnsemble) { m.img.close(); return } // dépassée par une demande plus récente
      this.fond?.close()
      this.fond = m.img
      this.peindre()
    }
    if (m.type === 'zone') {
      this.zoneEnCours = false
      if (this.zoneAttente) { this.worker.postMessage(this.zoneAttente); this.zoneEnCours = true; this.zoneAttente = null }
      // même dépassée, une zone reste juste là où elle est (elle porte ses coordonnées) : mieux que rien en attendant
      this.zoneMasque = (m as { masque?: number }).masque ?? -1
      this.zone?.img.close()
      this.zone = { img: m.img, x0: m.x0!, y0: m.y0!, x1: m.x1!, y1: m.y1!, cote: new Path2D(m.cote!), coteB: new Path2D(m.coteBrouillard!), niv: new Path2D(m.niveaux!) }
      this.peindre()
    }
  }

  private camera(): Cam {
    const p0 = this.s.graphToViewport({ x: 0, y: 0 }), p1 = this.s.graphToViewport({ x: 100, y: 100 })
    return { kx: (p1.x - p0.x) / 100, ky: (p1.y - p0.y) / 100, ax: p0.x, ay: p0.y, ratio: this.s.getCamera().ratio }
  }

  /** À chaque image : seul le transform CSS bouge ; la peinture attend l'arrêt de la caméra. */
  dessiner() {
    if (this.mort) return
    const cam = this.camera()
    const { width: W, height: H } = this.s.getDimensions()
    // Taille d'écran changée (rotation, barre d'adresse mobile) : le canvas étiré serait déformé.
    if (!this.ref || W !== this.dimW || H !== this.dimH) { this.peindre(false); return }
    const r = this.ref
    const k = cam.kx / r.kx
    if (Math.abs(k - 1) < 1e-6 && Math.abs(cam.ax - r.ax) < 0.01 && Math.abs(cam.ay - r.ay) < 0.01) return
    // Geste continu (pincement mobile) : on ne laisse pas l'image s'étirer trop loin avant de repeindre.
    const tx = cam.ax - k * r.ax, ty = cam.ay - k * r.ay
    if ((k > 1.35 || k < 0.74 || Math.abs(tx) > W * MARGE * 0.8 || Math.abs(ty) > H * MARGE * 0.8) && performance.now() - this.dernierePeinture > 60) {
      this.peindre(false); return // en plein geste : pas de demande de relief détaillé
    }
    this.hote.style.transform = `translate(${tx}px, ${ty}px) scale(${k})`
    clearTimeout(this.minuterie)
    this.minuterie = window.setTimeout(() => this.peindre(), REPOS_MS)
  }

  /** Peint toute la carte pour la caméra courante ; `repos` : caméra arrêtée (on peut demander le relief détaillé). */
  private peindre(repos = true) {
    if (this.mort) return
    clearTimeout(this.minuterie)
    const cam = this.camera()
    this.ref = cam
    this.hote.style.transform = ''
    const { width: W, height: H } = this.s.getDimensions()
    this.dimW = W; this.dimH = H
    this.dernierePeinture = performance.now()
    const ox = W * MARGE, oy = H * MARGE // origine de l'écran dans le canvas
    const CW = Math.round(W * (1 + 2 * MARGE)), CH = Math.round(H * (1 + 2 * MARGE))
    const dpr = this.dpr
    if (this.canvas.width !== Math.round(CW * dpr) || this.canvas.height !== Math.round(CH * dpr)) {
      this.canvas.width = Math.round(CW * dpr); this.canvas.height = Math.round(CH * dpr)
    }
    const ctx = this.ctx
    const z = Math.abs(cam.kx)
    const r = cam.ratio
    const vu = (id: string) => this.revealed.has(id)
    const a = this.selection
    const lies = a ? this.voisins.get(a) : null
    const monde = () => ctx.setTransform(dpr * cam.kx, 0, 0, dpr * cam.ky, dpr * (cam.ax + ox), dpr * (cam.ay + oy))
    const ecran = (x: number, y: number): Pt => [cam.kx * x + cam.ax + ox, cam.ky * y + cam.ay + oy]
    const px = (v: number) => v / z

    ctx.setTransform(1, 0, 0, 1, 0, 0)
    ctx.fillStyle = '#070b16'
    ctx.fillRect(0, 0, this.canvas.width, this.canvas.height)
    monde()
    const { borne } = this.c
    if (this.fond) ctx.drawImage(this.fond, -borne, -borne, 2 * borne, 2 * borne)

    // rendu détaillé (zoom fort), demandé au worker pour la zone visible
    if (r <= 0.4) {
      const zn = this.zone
      if (zn) {
        ctx.drawImage(zn.img, zn.x0, zn.y0, zn.x1 - zn.x0, zn.y1 - zn.y0)
        ctx.lineJoin = 'round'
        ctx.strokeStyle = 'rgba(255,255,255,0.11)'; ctx.lineWidth = px(0.7); ctx.stroke(zn.niv)
        ctx.strokeStyle = 'rgba(216,230,242,0.6)'; ctx.lineWidth = px(1.3); ctx.stroke(zn.cote)
        ctx.setLineDash([px(5), px(5)]); ctx.strokeStyle = '#56627f'; ctx.lineWidth = px(1.2); ctx.stroke(zn.coteB); ctx.setLineDash([])
      }
      const vue = `${cam.ax.toFixed(1)},${cam.ay.toFixed(1)},${cam.kx.toFixed(5)},${this.versionMasque}`
      if (repos && vue !== this.zoneVue) {
        this.zoneVue = vue
        const p0 = this.s.viewportToGraph({ x: -ox, y: -oy }), p1 = this.s.viewportToGraph({ x: W + ox, y: H + oy })
        const f = Math.min(1, 640 / CW) // relief adouci de toute façon : 640 px de large suffisent (≈ 2,5 fois moins de calcul)
        const x0 = Math.min(p0.x, p1.x), x1 = Math.max(p0.x, p1.x), y0 = Math.min(p0.y, p1.y), y1 = Math.max(p0.y, p1.y)
        const req = { type: 'zone', id: ++this.idZone, tampons: this.tampons, masque: this.versionMasque, x0, x1, y0, y1, w: Math.round(CW * f), h: Math.round(CH * f) }
        // une zone déjà calculée couvre l'écran visible avec assez de détail : rien à redemander
        const mx = ((x1 - x0) * MARGE) / (1 + 2 * MARGE), my = ((y1 - y0) * MARGE) / (1 + 2 * MARGE)
        const couvre = zn !== null && this.zoneMasque === this.versionMasque
          && zn.x0 <= x0 + mx && zn.x1 >= x1 - mx && zn.y0 <= y0 + my && zn.y1 >= y1 - my
          && zn.img.width / (zn.x1 - zn.x0) >= 0.75 * (req.w / (x1 - x0))
        if (!couvre) {
          if (this.zoneEnCours) this.zoneAttente = req
          else { this.worker.postMessage(req); this.zoneEnCours = true }
        }
      }
    } else this.zoneVue = ''

    // mer : liaisons Bercy -> îles pas encore abordées, routes maritimes entre îles
    ctx.lineCap = 'round'
    ctx.strokeStyle = 'rgba(205,191,154,0.35)'; ctx.lineWidth = px(1); ctx.setLineDash([px(2), px(5)])
    for (const m of this.amarres) if (!vu(m.ile.id) && this.frontier.has(m.ile.id)) {
      ctx.beginPath(); ctx.moveTo(m.a[0], m.a[1]); ctx.lineTo(m.ile.x, m.ile.y); ctx.stroke()
    }
    ctx.setLineDash([px(7), px(5)]); ctx.strokeStyle = '#e0c27a'
    for (const l of this.liaisons) {
      if (!vu(l.a) || !vu(l.b)) continue
      const conc = a !== null && (this.c.ileDe.get(a) === l.a || this.c.ileDe.get(a) === l.b)
      ctx.globalAlpha = a && !conc ? 0.1 : conc ? 0.9 : r > 0.6 ? 0.35 : 0.6
      ctx.lineWidth = px(Math.min(7, 0.8 + Math.sqrt(l.meur) / 14))
      ctx.stroke(l.path)
    }
    ctx.globalAlpha = 1; ctx.setLineDash([])

    // gouffre du déficit : courants des îles en déficit, puis tourbillon
    const g = this.gouffre
    if (g) {
      // courants : seulement quand on regarde le gouffre (fiche de l'ensemble) ou une île qui s'y déverse
      const lieG = (id: string) => a === this.ds.root || (a !== null && this.c.ileDe.get(a) === id)
      ctx.strokeStyle = '#c4553f'; ctx.setLineDash([px(3), px(4)]); ctx.globalAlpha = 0.85
      for (const cr of g.courants) if (vu(cr.ile.id) && lieG(cr.ile.id)) { ctx.lineWidth = px(largeur(cr.meur)); ctx.stroke(cr.path) }
      ctx.globalAlpha = 1; ctx.setLineDash([])
    }
    this.placerMaelstrom(g ? ecran(g.p[0], g.p[1]) : null, z)

    // territoires des catégories d'opérateurs : une région tintée, bordée d'un trait mixte comme une limite de département
    ctx.setLineDash([px(5), px(2.5), px(1), px(2.5)]); ctx.lineWidth = px(1.1)
    for (const t of this.terr.values()) {
      if (!vu(t.id) || this.masqueType(t.id)) continue
      const choisi = a !== null && (a === t.id || this.byId.get(a)?.parent === t.id)
      ctx.globalAlpha = a && !choisi ? 0.45 : 1
      ctx.fillStyle = choisi ? 'rgba(240,210,122,0.10)' : 'rgba(241,232,207,0.06)'
      ctx.fill(t.path)
      ctx.strokeStyle = choisi ? 'rgba(240,210,122,0.9)' : 'rgba(217,203,164,0.55)'
      ctx.stroke(t.path)
    }
    ctx.globalAlpha = 1; ctx.setLineDash([])

    // routes terrestres (mission -> programmes), puis routes et rivières en arbre
    ctx.strokeStyle = 'rgba(230,214,172,0.55)'; ctx.lineWidth = px(1.3)
    for (const ro of this.routes) if (vu(ro.a.id) && (vu(ro.b.id) || this.frontier.has(ro.b.id))) {
      ctx.beginPath(); ctx.moveTo(ro.a.x, ro.a.y); ctx.lineTo(ro.b.x, ro.b.y); ctx.stroke()
    }
    ctx.lineJoin = 'round'
    const seuil = 1500 * r * r // M€ : de loin, seuls les gros flux
    const zf = Math.max(0.7, Math.min(2.6, 0.8 / Math.sqrt(r)))
    for (const passe of [0, 1]) for (const x of this.segs) {
      const lie = a !== null && (x.sg.source === a || x.sg.feuilles.includes(a))
      if (!vu(x.sg.source) || (x.sg.meur < seuil && !lie)) continue
      ctx.globalAlpha = a && !lie ? 0.22 : x.sg.feuilles.some(vu) ? 1 : 0.45
      const w = x.w * zf * (x.riv ? 1 : 0.8)
      if (passe === 0) { ctx.strokeStyle = x.riv ? '#0c1c30' : '#2a2216'; ctx.lineWidth = px(w + (x.riv ? 1.4 : 1.8)) }
      else { ctx.strokeStyle = x.riv ? '#6fb4dc' : '#e9d9ae'; ctx.lineWidth = px(w) }
      ctx.stroke(x.path)
    }
    ctx.globalAlpha = 1

    // à partir d'ici : coordonnées écran (symboles et textes à taille constante)
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    const kz = Math.max(0.65, Math.min(1.7, 0.75 / Math.sqrt(r)))
    const cercle = (x: number, y: number, rr: number, fill: string | null, stroke: string | null, lw = 1) => {
      ctx.beginPath(); ctx.arc(x, y, rr, 0, Math.PI * 2)
      if (fill) { ctx.fillStyle = fill; ctx.fill() }
      if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw; ctx.stroke() }
    }
    for (const n of this.ds.nodes) {
      if (n.kind === 'root' || this.masqueType(n.id) || this.terr.has(n.id)) continue // territoire : pas de symbole, son nom suffit
      const connu = vu(n.id), rumeur = !connu && this.frontier.has(n.id)
      if (!connu && !rumeur) continue
      const [x, y] = ecran(n.x, n.y)
      if (x < -20 || y < -20 || x > CW + 20 || y > CH + 20) continue
      if (rumeur) {
        ctx.setLineDash([2.5 * kz, 2 * kz]); cercle(x, y, 7 * kz, '#1d2333cc', '#c9bfa3', 1.3 * kz); ctx.setLineDash([])
        ctx.fillStyle = '#e8dcb8'; ctx.font = `700 ${11 * kz}px Georgia, serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'
        ctx.fillText('?', x, y + 0.5)
        continue
      }
      ctx.globalAlpha = a && n.id !== a && !lies?.has(n.id) ? 0.35 : 1
      switch (n.kind) {
        case 'branche':
        case 'ressource':
        case 'mission': cercle(x, y, 7 * kz, PAPIER, ENCRE, 1.6 * kz); cercle(x, y, 3 * kz, ENCRE, null); break
        case 'ensemble': cercle(x, y, 10 * kz, PAPIER, ENCRE, 1.8 * kz); cercle(x, y, 6.5 * kz, null, ENCRE, 1.2 * kz); cercle(x, y, 2.6 * kz, ENCRE, null); break
        case 'programme': cercle(x, y, 5.2 * kz, PAPIER, ENCRE, 1.3 * kz); ctx.fillStyle = ENCRE; ctx.fillRect(x - 2.2 * kz, y - 2.2 * kz, 4.4 * kz, 4.4 * kz); break
        default: {
          const rr = (this.rayonSym.get(n.id) ?? 3) * kz
          const groupe = n.kind === 'categorie' || n.kind === 'groupe'
          cercle(x, y, rr, groupe ? '#d9cba4' : PAPIER, ENCRE, 1.1 * kz)
          if (groupe) cercle(x, y, rr * 0.45, ENCRE, null)
        }
      }
      if (n.id === a) cercle(x, y, 11 * kz, null, '#ffd77a', 2)
      ctx.globalAlpha = 1
    }
    // textes
    const texte = (t: string, x: number, y: number, police: string, couleur: string, contour: number, alpha = 1) => {
      ctx.globalAlpha = alpha; ctx.font = police; ctx.textAlign = 'center'; ctx.textBaseline = 'alphabetic'
      ctx.lineJoin = 'round'; ctx.strokeStyle = '#070b16'; ctx.lineWidth = contour; ctx.strokeText(t, x, y)
      ctx.fillStyle = couleur; ctx.fillText(t, x, y); ctx.globalAlpha = 1
    }
    // devises en mer, une fois chacune
    this.devisesPos.forEach((p) => {
      const [x, y] = ecran(p[0], p[1])
      const fs = Math.max(14, Math.min(22, 13 / Math.sqrt(r)))
      ctx.save(); ctx.translate(x, y); ctx.rotate(-0.12)
      texte(this.devise, 0, 0, `italic ${fs}px Georgia, 'Times New Roman', serif`, '#d8cba6', 3, 0.75)
      ctx.restore()
    })
    // cadres des noms déjà écrits (coordonnées du canevas) : un nom de territoire qui en chevaucherait un est omis
    const occupes: { x0: number; y0: number; x1: number; y1: number }[] = []
    this.cadreGouffre = null
    if (g) {
      const [x, yc] = ecran(g.p[0], g.p[1]), y = yc + RAYON_GOUFFRE * z // bas du tourbillon à l'écran
      const fs = Math.max(11, Math.min(18, 12 / Math.sqrt(r)))
      const choisi = a === this.ds.root
      const titre = 'Gouffre du déficit', montant = `−${fmtM(g.total)} en 2026`
      ctx.font = `italic 700 ${fs}px Georgia, 'Times New Roman', serif`
      const w = Math.max(ctx.measureText(titre).width, ctx.measureText(montant).width)
      texte(titre, x, y + fs * 1.3, ctx.font, choisi ? '#f0d27a' : '#e59a82', 4)
      texte(montant, x, y + fs * 2.5, `italic ${fs * 0.85}px Georgia, 'Times New Roman', serif`, choisi ? '#f0d27a' : '#e59a82', 4)
      const c = { x0: x - w / 2, x1: x + w / 2, y0: y - 2 * RAYON_GOUFFRE * z, y1: y + fs * 2.8 }
      occupes.push(c)
      this.cadreGouffre = { x0: c.x0 - ox, x1: c.x1 - ox, y0: c.y0 - oy, y1: c.y1 - oy }
    }
    const libre = (c: { x0: number; y0: number; x1: number; y1: number }) =>
      !occupes.some((o) => c.x0 < o.x1 + 3 && c.x1 > o.x0 - 3 && c.y0 < o.y1 + 2 && c.y1 > o.y0 - 2)
    const peu = this.noms.length <= 12 // monde à quelques îles (carte de la Sécu) : tous les noms restent lisibles
    for (const nm of this.noms) {
      const choisie = nm.ile.id === a
      if (!vu(nm.ile.id) || (!choisie && !peu && ((nm.taille < 15 && r > 0.45) || (nm.taille < 6 && r > 0.25)))) continue
      const fs = Math.max(11, Math.min(22, 13 / Math.sqrt(r)))
      const [x, y] = ecran(nm.ile.x, nm.ile.y)
      const police = `italic 700 ${fs}px Georgia, 'Times New Roman', serif`
      ctx.font = police
      const w = ctx.measureText(nm.ile.name).width
      occupes.push({ x0: x - w / 2, x1: x + w / 2, y0: y - fs * 2.1, y1: y - fs * 0.8 })
      texte(nm.ile.name, x, y - fs * 1.1, police, choisie ? '#f0d27a' : '#e8ecf4', 4, choisie ? 1 : Math.max(0, Math.min(1, (r - 0.05) / 0.15)))
    }
    for (const l of this.liaisons) {
      if (!vu(l.a) || !vu(l.b) || r >= 0.5) continue
      const conc = a !== null && (this.c.ileDe.get(a) === l.a || this.c.ileDe.get(a) === l.b)
      if (a && !conc) continue
      const [x, y] = ecran(l.mid[0], l.mid[1])
      texte(`${fmtM(l.meur)} · ${l.n} flux`, x, y - 4, 'italic 10.5px Georgia, serif', '#f0dca3', 3)
    }
    // noms des territoires, en petites capitales espacées, quand la région est assez grande à l'écran
    this.cadresNoms = []
    // le territoire choisi d'abord, puis du plus grand au plus petit : en cas de chevauchement, le plus petit cède
    const estChoisi = (t: Territoire) => a !== null && (a === t.id || this.byId.get(a)?.parent === t.id)
    const ordre = [...this.terr.values()].sort((p, q) => Number(estChoisi(q)) - Number(estChoisi(p)) || q.largeur - p.largeur)
    for (const t of ordre) {
      if (!vu(t.id) || this.masqueType(t.id) || t.largeur * z < 70) continue
      const choisi = estChoisi(t)
      const fs = Math.max(8.5, Math.min(13, t.largeur * z / 14))
      const [x, y] = ecran(t.centre[0], t.centre[1])
      ctx.save(); ctx.letterSpacing = `${(fs * 0.18).toFixed(1)}px`
      ctx.font = `600 ${fs}px Georgia, 'Times New Roman', serif`
      const lh = fs * 1.25, y0 = y - ((t.lignes.length - 1) * lh) / 2 + fs * 0.35
      const w = Math.max(...t.lignes.map((l) => ctx.measureText(l.toUpperCase()).width))
      const cadre = { x0: x - w / 2, x1: x + w / 2, y0: y0 - fs, y1: y0 + (t.lignes.length - 1) * lh + fs * 0.3 }
      if (!choisi && !libre(cadre)) { ctx.restore(); continue }
      occupes.push(cadre)
      t.lignes.forEach((l, i) => {
        texte(l.toUpperCase(), x, y0 + i * lh, ctx.font, choisi ? '#f0d27a' : '#d9cba4', 3, a && !choisi ? 0.4 : 0.85)
      })
      ctx.restore()
      this.cadresNoms.push({ id: t.id, x0: x - ox - w / 2, x1: x - ox + w / 2, y0: y0 - oy - fs, y1: y0 - oy + (t.lignes.length - 1) * lh + fs * 0.3 })
    }

    if (!this.centrale) { // une île centrale porte son propre nom
      const racine = this.byId.get(this.ds.root)!
      const [sx, sy] = ecran(racine.x, racine.y - R_BERCY * 0.55)
      texte(racine.name, sx, sy + 14, 'italic 13px Georgia, serif', '#d9c99c', 4)
    }

    this.animer(cam, W, H, ox, oy)
  }

  /** Flux animés du nœud sélectionné : quelques chemins SVG, recréés quand la sélection change. */
  private animer(cam: Cam, W: number, H: number, ox: number, oy: number) {
    const svg = this.svg
    svg.setAttribute('width', String(W * (1 + 2 * MARGE))); svg.setAttribute('height', String(H * (1 + 2 * MARGE)))
    this.gAnim.setAttribute('transform', `matrix(${cam.kx},0,0,${cam.ky},${cam.ax + ox},${cam.ay + oy})`)
    const a = this.selection
    const z = Math.abs(cam.kx)
    if (this.animSel !== a) {
      this.animSel = a
      while (this.gAnim.firstChild) this.gAnim.removeChild(this.gAnim.firstChild)
      if (a) {
        const chemins = [
          ...this.segs.filter((x) => this.revealed.has(x.sg.source) && (x.sg.source === a || x.sg.feuilles.includes(a))).map((x) => ({ d: x.d, w: x.w })),
          ...this.croises.filter((c) => c.s.id === a || c.t.id === a).map((c) => ({ d: c.d, w: 2 })),
        ]
        for (const c of chemins) {
          const p = document.createElementNS(SVGNS, 'path')
          p.setAttribute('d', c.d); p.setAttribute('fill', 'none'); p.setAttribute('class', 'flux-anim')
          p.setAttribute('stroke-linecap', 'round'); p.dataset.w = String(c.w)
          this.gAnim.appendChild(p)
        }
      }
    }
    const zf = Math.max(0.7, Math.min(2.6, 0.8 / Math.sqrt(cam.ratio)))
    for (const p of this.gAnim.children) {
      const w = Number((p as SVGElement).dataset.w) * zf
      p.setAttribute('stroke-width', (Math.max(1, w * 0.5) / z).toFixed(3))
      p.setAttribute('stroke-dasharray', `${(1.5 / z).toFixed(3)} ${(9 / z).toFixed(3)}`)
      p.setAttribute('style', `--pas:${(10.5 / z).toFixed(3)}`)
    }
  }

  /** Le maelström tourne en continu : deux disques peints une fois (le large, lent ; le cœur, rapide), que seule une
   *  rotation CSS anime. Repeints seulement quand leur taille à l'écran change nettement. */
  private placerMaelstrom(c: Pt | null, z: number) {
    if (!c) { for (const cv of this.maelstrom) cv.style.display = 'none'; return }
    if (!this.maelstrom.length) {
      this.maelstrom = (['large', 'coeur'] as const).map((part) => {
        const cv = document.createElement('canvas')
        cv.className = `maelstrom maelstrom-${part}`
        cv.dataset.part = part
        this.hote.insertBefore(cv, this.svg)
        return cv
      })
    }
    const S = Math.max(60, Math.min(900, 2.6 * RAYON_GOUFFRE * z))
    for (const cv of this.maelstrom) {
      cv.style.display = ''
      const taille = Number(cv.dataset.taille ?? 0)
      if (Math.abs(taille - S) > 0.12 * S) {
        cv.dataset.taille = String(S)
        cv.width = cv.height = Math.round(S * this.dpr)
        peindreMaelstrom(cv.getContext('2d')!, S * this.dpr, cv.dataset.part as 'large' | 'coeur')
      }
      const s = Number(cv.dataset.taille)
      Object.assign(cv.style, { width: `${s}px`, height: `${s}px`, left: `${c[0] - s / 2}px`, top: `${c[1] - s / 2}px` })
    }
  }

  /** Point d'arrivée d'un flux venant de `de` : le nœud, ou pour une catégorie le bord de son territoire. */
  private arrivee(id: string, de: Pt): Pt {
    const t = this.terr.get(id)
    if (t) return embouchure(t, de)
    const n = this.byId.get(id)!
    return [n.x, n.y]
  }

  /** Territoire dont le nom est sous le point (coordonnées de la vue), sinon null. */
  nomSous(x: number, y: number): string | null {
    if (this.hote.style.transform) return null // image en cours de déplacement : cadres périmés
    const c = this.cadresNoms.find((c) => x >= c.x0 && x <= c.x1 && y >= c.y0 && y <= c.y1)
    if (c) return c.id
    const g = this.cadreGouffre // le gouffre ouvre la fiche de l'ensemble, qui détaille le résultat de chaque branche
    return g && x >= g.x0 && x <= g.x1 && y >= g.y0 && y <= g.y1 ? this.ds.root : null
  }

  detruire() {
    this.mort = true
    clearTimeout(this.minuterie)
    this.s.off('afterRender', this.dessiner)
    this.worker.terminate()
    this.hote.style.transform = ''
    while (this.hote.firstChild) this.hote.removeChild(this.hote.firstChild)
  }
}
