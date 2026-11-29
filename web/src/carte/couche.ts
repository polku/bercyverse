// Couche « carte » sous le graphe Sigma : relief, côtes, brouillard d'exploration, rivières (subventions pour charges
// de service public) et routes (transferts) en arbre depuis chaque programme, routes maritimes entre îles (flux entre
// missions, cumulés par paire), liaisons de Bercy vers les îles. Tout est en coordonnées du graphe dans un groupe SVG
// recalé sur la caméra à chaque rendu.
import type Sigma from 'sigma'
import type { Dataset, DNode } from '../dataset'
import { fmtM } from '../dataset'
import { champ, courbes, image, imageMasque, masqueVide, R_BERCY, rendreZone, tamponner, type Champ, type Tampon } from './relief'
import { arbre, type Nature, type Pt, type Segment } from './reseau'

const SVGNS = 'http://www.w3.org/2000/svg'
const SCSP = 'Subvention pour charges de service public'

function el(tag: string, parent: Element, attrs: Record<string, string> = {}): SVGElement {
  const e = document.createElementNS(SVGNS, tag)
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v)
  parent.appendChild(e)
  return e
}
const ptsD = (p: Pt[]) => 'M' + p.map(([x, y]) => `${x.toFixed(2)},${y.toFixed(2)}`).join('L')
/** Épaisseur à l'écran (px) d'un cours d'eau ou d'une route, selon le montant. */
const largeur = (m: number) => Math.min(7, 0.7 + Math.sqrt(m) / 14)

export class CarteCouche {
  private c: Champ
  private masque: Float32Array
  private eclaires = new Set<string>()
  private byId: Map<string, DNode>
  private monde: SVGElement
  private fond: SVGElement
  private mkImg: SVGElement
  private cote: SVGElement
  private coteB: SVGElement
  private niv: SVGElement
  private gTxt: SVGElement
  private segs: { sg: Segment; w: number; riv: boolean; bord: SVGElement; trait: SVGElement; anim: SVGElement }[] = []
  private dernierZoom = -1
  private routes: { a: DNode; b: DNode; p: SVGElement }[] = []
  private liaisons: { a: string; b: string; meur: number; n: number; p: SVGElement; txt: SVGElement }[] = []
  private croises: { s: DNode; t: DNode; meur: number; p: SVGElement }[] = []
  private amarres: { ile: DNode; p: SVGElement }[] = []
  private noms: { ile: DNode; t: SVGElement; taille: number }[] = []
  private bercy: SVGElement
  private bercySous: SVGElement
  private revealed = new Set<string>()
  private frontier = new Set<string>()
  private selection: string | null = null
  private enAttente = false
  private mort = false
  private imp: (m: number) => number
  private tampons: Tampon[] = []
  private masqueType: (id: string) => boolean = () => false
  // rendu détaillé de la zone visible (zoom fort)
  private detail!: { img: SVGElement; cote: SVGElement; coteB: SVGElement; niv: SVGElement }
  private minuterie = 0
  private derniereVue = ''
  private versionMasque = 0
  // symboles cartographiques des nœuds (dessinés ici ; les nœuds Sigma sont transparents en vue carte)
  private gSym!: SVGElement
  private symboles: { n: DNode; g: SVGElement; inconnu: SVGElement; anneau: SVGElement }[] = []
  private voisins = new Map<string, Set<string>>()

  private s: Sigma
  private ds: Dataset
  private svg: SVGSVGElement

  constructor(s: Sigma, ds: Dataset, svg: SVGSVGElement) {
    this.s = s
    this.ds = ds
    this.svg = svg
    this.c = champ(ds)
    this.masque = masqueVide(this.c)
    this.byId = new Map(ds.nodes.map((n) => [n.id, n]))
    const maxRecu = Math.max(1, ...this.c.recu.values())
    this.imp = (m: number) => Math.log10(1 + m) / Math.log10(1 + maxRecu)
    while (svg.firstChild) svg.removeChild(svg.firstChild)
    const { borne } = this.c
    const cadre = { x: String(-borne), y: String(-borne), width: String(2 * borne), height: String(2 * borne) }
    this.monde = el('g', svg)
    this.fond = el('image', this.monde, { ...cadre, preserveAspectRatio: 'none' })
    this.niv = el('path', this.monde, { fill: 'none', stroke: '#ffffff', 'stroke-opacity': '0.1', 'stroke-width': '0.6', 'vector-effect': 'non-scaling-stroke' })
    this.cote = el('path', this.monde, { fill: 'none', stroke: '#d8e6f2', 'stroke-opacity': '0.5', 'stroke-width': '1.2', 'vector-effect': 'non-scaling-stroke' })
    this.coteB = el('path', this.monde, { fill: 'none', stroke: '#56627f', 'stroke-width': '1.1', 'stroke-dasharray': '5 5', 'vector-effect': 'non-scaling-stroke' })
    const ns = { fill: 'none', 'vector-effect': 'non-scaling-stroke' }
    this.detail = {
      img: el('image', this.monde, { preserveAspectRatio: 'none', visibility: 'hidden' }),
      niv: el('path', this.monde, { ...ns, stroke: '#ffffff', 'stroke-opacity': '0.1', 'stroke-width': '0.6' }),
      cote: el('path', this.monde, { ...ns, stroke: '#d8e6f2', 'stroke-opacity': '0.55', 'stroke-width': '1.2' }),
      coteB: el('path', this.monde, { ...ns, stroke: '#56627f', 'stroke-width': '1.1', 'stroke-dasharray': '5 5' }),
    }
    const gMer = el('g', this.monde)
    const defs = el('defs', svg)
    const mk = el('mask', defs, { id: 'carte-brume', maskUnits: 'userSpaceOnUse', ...cadre })
    this.mkImg = el('image', mk, { ...cadre, preserveAspectRatio: 'none' })
    const gTerre = el('g', this.monde, { mask: 'url(#carte-brume)' })
    const gRoutes = el('g', gTerre), gRiv = el('g', gTerre), gAnim = el('g', gTerre)
    this.gSym = el('g', svg)
    this.gTxt = el('g', svg)

    const ile = this.c.ileDe
    const flux = ds.edges.filter((e) => e.kind === 'flux' && this.byId.has(e.s) && this.byId.has(e.t))
    const nature = (n?: string[]): Nature => (n && n.includes('Transferts') && !n.includes(SCSP) ? 'transfert' : 'scsp')

    // routes terrestres : mission -> programmes
    for (const n of ds.nodes) if (n.kind === 'programme' && n.parent && this.byId.get(n.parent)?.kind === 'mission') {
      const a = this.byId.get(n.parent)!
      this.routes.push({ a, b: n, p: el('path', gRoutes, { d: `M${a.x},${a.y}L${n.x},${n.y}`, fill: 'none', stroke: '#e6d6ac', 'stroke-opacity': '0.55', 'stroke-width': '1.3', 'stroke-linecap': 'round', 'vector-effect': 'non-scaling-stroke' }) })
    }
    // réseau en arbre : un par (programme, nature), pour les flux qui restent dans l'île
    for (const p of ds.nodes.filter((n) => n.kind === 'programme')) {
      const centre = this.byId.get(ile.get(p.id)!)!
      for (const nat of ['scsp', 'transfert'] as const) {
        const cibles = flux.filter((e) => e.s === p.id && ile.get(e.t) === ile.get(p.id) && nature(e.natures) === nat)
          .map((e) => { const t = this.byId.get(e.t)!; return { id: t.id, x: t.x, y: t.y, meur: e.amount ?? 0 } })
        if (!cibles.length) continue
        for (const sg of arbre(p.id, [p.x, p.y], cibles, nat, [centre.x, centre.y])) {
          const d = ptsD(sg.pts), w = largeur(sg.meur), riv = nat === 'scsp'
          this.segs.push({
            sg, w, riv,
            bord: el('path', riv ? gRiv : gRoutes, { d, fill: 'none', stroke: riv ? '#0c1c30' : '#2a2216', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'vector-effect': 'non-scaling-stroke' }),
            trait: el('path', riv ? gRiv : gRoutes, { d, fill: 'none', stroke: riv ? '#6fb4dc' : '#e9d9ae', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'vector-effect': 'non-scaling-stroke' }),
            anim: el('path', gAnim, { d, fill: 'none', class: 'flux-anim', 'stroke-linecap': 'round', 'vector-effect': 'non-scaling-stroke' }),
          })
        }
      }
    }
    // routes maritimes : flux entre îles, cumulés par paire d'îles (d'une capitale à l'autre)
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
      this.croises.push({ s: S, t: T, meur: e.amount ?? 0, p: el('path', gMer, { d: this.arc([S.x, S.y], [T.x, T.y], 0.12), fill: 'none', class: 'flux-anim', 'vector-effect': 'non-scaling-stroke', 'stroke-width': '2' }) })
    }
    for (const l of paires.values()) {
      const A = this.byId.get(l.a)!, B = this.byId.get(l.b)!
      this.liaisons.push({ ...l, p: el('path', gMer, { d: this.arc([A.x, A.y], [B.x, B.y], 0.15), fill: 'none', stroke: '#e0c27a', 'stroke-dasharray': '7 5', 'stroke-linecap': 'round', 'vector-effect': 'non-scaling-stroke', 'stroke-width': String(Math.min(7, 0.8 + Math.sqrt(l.meur) / 14)) }), txt: el('text', this.gTxt, { class: 'carte-liaison', 'text-anchor': 'middle' }) })
    }
    // liaisons de Bercy vers chaque île
    const racine = this.byId.get(ds.root)!
    for (const n of ds.nodes) if (n.parent === ds.root) {
      const a = Math.atan2(n.y - racine.y, n.x - racine.x)
      this.amarres.push({ ile: n, p: el('path', gMer, { d: `M${racine.x + Math.cos(a) * R_BERCY * 1.1},${racine.y + Math.sin(a) * R_BERCY * 1.1}L${n.x},${n.y}`, fill: 'none', stroke: '#cdbf9a', 'stroke-opacity': '0.35', 'stroke-dasharray': '2 5', 'vector-effect': 'non-scaling-stroke' }) })
      this.noms.push({ ile: n, t: el('text', this.gTxt, { class: 'carte-ile', 'text-anchor': 'middle' }), taille: [...ile.values()].filter((x) => x === n.id).length })
    }
    this.bercy = el('text', this.gTxt, { class: 'carte-bercy', 'text-anchor': 'middle' })
    this.bercySous = el('text', this.gTxt, { class: 'carte-bercy-sous', 'text-anchor': 'middle' })
    for (const n of ds.nodes) this.voisins.set(n.id, new Set())
    for (const e of ds.edges) { this.voisins.get(e.s)?.add(e.t); this.voisins.get(e.t)?.add(e.s) }
    for (const n of ds.nodes) {
      if (n.kind === 'root') continue
      const g = el('g', this.gSym, { visibility: 'hidden' })
      const encre = '#1b160f', papier = '#f1e8cf'
      switch (n.kind) {
        case 'mission': // capitale : cercle pointé
          el('circle', g, { r: '7', fill: papier, stroke: encre, 'stroke-width': '1.6' })
          el('circle', g, { r: '3', fill: encre })
          break
        case 'ensemble':
          el('circle', g, { r: '10', fill: papier, stroke: encre, 'stroke-width': '1.8' })
          el('circle', g, { r: '6.5', fill: 'none', stroke: encre, 'stroke-width': '1.2' })
          el('circle', g, { r: '2.6', fill: encre })
          break
        case 'programme': // bourg : carré cerclé
          el('circle', g, { r: '5.2', fill: papier, stroke: encre, 'stroke-width': '1.3' })
          el('rect', g, { x: '-2.2', y: '-2.2', width: '4.4', height: '4.4', fill: encre })
          break
        default: { // hameau : point cerclé, taille selon l'argent reçu
          const r = 2 + 3.2 * this.imp(this.c.recu.get(n.id) ?? 0)
          el('circle', g, { r: String(r), fill: n.kind === 'categorie' ? '#d9cba4' : papier, stroke: encre, 'stroke-width': '1.1' })
          if (n.kind === 'categorie') el('circle', g, { r: String(r * 0.45), fill: encre })
        }
      }
      const anneau = el('circle', g, { r: '11', fill: 'none', stroke: '#ffd77a', 'stroke-width': '2', visibility: 'hidden' })
      const inconnu = el('g', this.gSym, { visibility: 'hidden' })
      el('circle', inconnu, { r: '7', fill: '#1d2333cc', stroke: '#c9bfa3', 'stroke-width': '1.3', 'stroke-dasharray': '2.5 2' })
      const q = el('text', inconnu, { 'text-anchor': 'middle', y: '4', class: 'carte-inconnu' })
      q.textContent = '?'
      this.symboles.push({ n, g, inconnu, anneau })
    }
    this.dessiner = this.dessiner.bind(this)
    s.on('afterRender', this.dessiner)
  }

  private arc(a: Pt, b: Pt, k: number): string {
    const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2, dx = b[0] - a[0], dy = b[1] - a[1]
    return `M${a[0]},${a[1]}Q${mx - dy * k},${my + dx * k} ${b[0]},${b[1]}`
  }

  /** Dévoile le terrain autour d'un nœud découvert ; un programme éclaire aussi le cours de ses grands fleuves. */
  private eclairer(id: string) {
    const n = this.byId.get(id)
    if (!n || this.eclaires.has(id)) return
    this.eclaires.add(id)
    const t = (x: number, y: number, r: number) => { tamponner(this.c, this.masque, x, y, r); this.tampons.push({ x, y, r }) }
    switch (n.kind) {
      case 'root': t(n.x, n.y, R_BERCY * 1.5); break
      case 'ensemble': t(n.x, n.y, 75); break
      case 'mission': t(n.x, n.y, 34); break
      case 'programme': {
        t(n.x, n.y, 24)
        const total = this.c.recu.size ? this.segs.filter((x) => x.sg.source === id).reduce((m, x) => Math.max(m, x.sg.meur), 0) : 0
        for (const x of this.segs) if (x.sg.source === id && x.sg.meur >= 0.15 * total) for (const p of x.sg.pts) t(p[0], p[1], 7 + 9 * this.imp(x.sg.meur))
        break
      }
      default: {
        t(n.x, n.y, 12 + 22 * this.imp(this.c.recu.get(id) ?? 0))
        for (const x of this.segs) if (x.sg.feuille && x.sg.feuilles[0] === id) for (const p of x.sg.pts) t(p[0], p[1], 9)
      }
    }
  }

  /** À appeler quand l'exploration change. Recalcule images et courbes au prochain rendu. */
  maj(revealed: Set<string>, frontier: Set<string>, selection: string | null, masqueType?: (id: string) => boolean) {
    if (masqueType) this.masqueType = masqueType
    this.revealed = revealed
    this.frontier = frontier
    this.selection = selection
    // réinitialisation (« Recommencer ») : on repart d'un masque vide
    if ([...this.eclaires].some((id) => !revealed.has(id))) { this.masque = masqueVide(this.c); this.eclaires.clear(); this.tampons = [] }
    let change = false
    for (const id of revealed) if (!this.eclaires.has(id)) { this.eclairer(id); change = true }
    if (change) this.versionMasque++
    if (change || !this.fond.getAttribute('href')) {
      if (!this.enAttente) {
        this.enAttente = true
        requestAnimationFrame(() => {
          this.enAttente = false
          if (this.mort) return
          this.fond.setAttribute('href', image(this.c, this.couleurs(), this.masque))
          this.mkImg.setAttribute('href', imageMasque(this.c, this.masque))
          const k = courbes(this.c, this.masque)
          this.cote.setAttribute('d', k.cote); this.coteB.setAttribute('d', k.coteBrouillard); this.niv.setAttribute('d', k.niveaux)
          this.s.refresh()
        })
      }
    }
    if (!this.mort) this.s.refresh()
  }

  /** Au zoom fort, recalcule relief, côte et courbes pour la zone visible (après l'arrêt de la caméra). */
  private planifierDetail() {
    const cam = this.s.getCamera().getState()
    const d = this.detail
    if (cam.ratio > 0.4) { d.img.setAttribute('visibility', 'hidden'); for (const p of [d.cote, d.coteB, d.niv]) p.setAttribute('d', ''); this.derniereVue = ''; return }
    const vue = `${cam.x.toFixed(4)},${cam.y.toFixed(4)},${cam.ratio.toFixed(4)},${this.versionMasque}`
    if (vue === this.derniereVue) return
    this.derniereVue = vue
    clearTimeout(this.minuterie)
    this.minuterie = window.setTimeout(() => this.rendreDetail(), 160)
  }

  private rendreDetail() {
    if (this.mort) return
    const { width: W, height: H } = this.s.getDimensions()
    const a = this.s.viewportToGraph({ x: -W * 0.2, y: -H * 0.2 }), b = this.s.viewportToGraph({ x: W * 1.2, y: H * 1.2 })
    const x0 = Math.min(a.x, b.x), x1 = Math.max(a.x, b.x), y0 = Math.min(a.y, b.y), y1 = Math.max(a.y, b.y)
    const f = Math.min(1, 1100 / (W * 1.4))
    const w = Math.round(W * 1.4 * f), h = Math.round(H * 1.4 * f)
    const z = rendreZone(this.c, this.couleurs(), this.tampons, x0, y0, x1, y1, w, h)
    const d = this.detail
    d.img.setAttribute('href', z.image)
    for (const [k, v] of Object.entries({ x: x0, y: y0, width: x1 - x0, height: y1 - y0 })) d.img.setAttribute(k, String(v))
    d.img.setAttribute('visibility', 'visible')
    d.cote.setAttribute('d', z.cote); d.coteB.setAttribute('d', z.coteBrouillard); d.niv.setAttribute('d', z.niveaux)
  }

  private couleurs(): string[] {
    const tc = new Map(this.ds.territories.map((t) => [t.id, t.color]))
    return this.c.iles.map((id) => tc.get(this.byId.get(id)!.territory) ?? '#8b95ad')
  }

  dessiner() {
    const s = this.s
    const proj = (x: number, y: number): Pt => { const v = s.graphToViewport({ x, y }); return [v.x, v.y] }
    const [ax, ay] = proj(0, 0), [bx, by] = proj(100, 100)
    this.monde.setAttribute('transform', `matrix(${(bx - ax) / 100},0,0,${(by - ay) / 100},${ax},${ay})`)
    const r = s.getCamera().ratio
    const vu = (id: string) => this.revealed.has(id)
    this.planifierDetail()
    if (Math.abs(r - this.dernierZoom) > 1e-4) {
      // les cours d'eau s'élargissent un peu en zoomant, sans devenir énormes
      this.dernierZoom = r
      const z = Math.max(0.7, Math.min(2.6, 0.8 / Math.sqrt(r)))
      for (const x of this.segs) {
        const w = x.w * z * (x.riv ? 1 : 0.8)
        x.trait.setAttribute('stroke-width', w.toFixed(2))
        x.bord.setAttribute('stroke-width', (w + (x.riv ? 1.4 : 1.8)).toFixed(2))
        x.anim.setAttribute('stroke-width', Math.max(1, w * 0.5).toFixed(2))
      }
    }
    // symboles des nœuds
    const k = Math.max(0.65, Math.min(1.7, 0.75 / Math.sqrt(r)))
    const lies = this.selection ? this.voisins.get(this.selection) : null
    for (const sy of this.symboles) {
      const id = sy.n.id
      const cache = this.masqueType(id)
      const connu = vu(id) && !cache, rumeur = !vu(id) && this.frontier.has(id) && !cache
      sy.g.setAttribute('visibility', connu ? 'visible' : 'hidden')
      sy.inconnu.setAttribute('visibility', rumeur ? 'visible' : 'hidden')
      if (!connu && !rumeur) continue
      const [x, y] = proj(sy.n.x, sy.n.y)
      const tr = `translate(${x.toFixed(1)},${y.toFixed(1)}) scale(${k.toFixed(2)})`
      if (connu) {
        sy.g.setAttribute('transform', tr)
        sy.g.setAttribute('opacity', this.selection && id !== this.selection && !lies?.has(id) ? '0.35' : '1')
        sy.anneau.setAttribute('visibility', id === this.selection ? 'visible' : 'hidden')
      } else sy.inconnu.setAttribute('transform', tr)
    }
    const a = this.selection
    const seuil = 1500 * r * r // M€ : de loin, seuls les gros flux
    for (const ro of this.routes) ro.p.setAttribute('visibility', vu(ro.a.id) && (vu(ro.b.id) || this.frontier.has(ro.b.id)) ? 'visible' : 'hidden')
    for (const x of this.segs) {
      const lie = a !== null && (x.sg.source === a || x.sg.feuilles.includes(a))
      const vis = vu(x.sg.source) && (x.sg.meur >= seuil || lie)
      const op = !vis ? 0 : a && !lie ? 0.22 : x.sg.feuilles.some(vu) ? 1 : 0.75
      x.bord.setAttribute('opacity', String(op)); x.trait.setAttribute('opacity', String(op))
      x.anim.setAttribute('opacity', vis && lie ? '1' : '0')
    }
    const ileVue = (id: string) => vu(id)
    for (const l of this.liaisons) {
      const on = ileVue(l.a) && ileVue(l.b)
      const conc = a !== null && (this.c.ileDe.get(a) === l.a || this.c.ileDe.get(a) === l.b)
      l.p.setAttribute('opacity', String(!on ? 0 : a && !conc ? 0.1 : conc ? 0.9 : r > 0.6 ? 0.35 : 0.6))
      if (on && r < 0.5 && (!a || conc)) {
        const A = this.byId.get(l.a)!, B = this.byId.get(l.b)!
        const [x, y] = proj((A.x + B.x) / 2 - (B.y - A.y) * 0.075, (A.y + B.y) / 2 + (B.x - A.x) * 0.075)
        l.txt.setAttribute('x', String(x)); l.txt.setAttribute('y', String(y - 4)); l.txt.textContent = `${fmtM(l.meur)} · ${l.n} flux`
      } else l.txt.textContent = ''
    }
    for (const c of this.croises) c.p.setAttribute('opacity', a !== null && (c.s.id === a || c.t.id === a) ? '1' : '0')
    for (const m of this.amarres) m.p.setAttribute('visibility', !vu(m.ile.id) && this.frontier.has(m.ile.id) ? 'visible' : 'hidden')
    for (const nm of this.noms) {
      if (!vu(nm.ile.id) || (nm.taille < 15 && r > 0.45) || (nm.taille < 6 && r > 0.25)) { nm.t.textContent = ''; continue }
      const [x, y] = proj(nm.ile.x, nm.ile.y)
      const fs = Math.max(11, Math.min(22, 13 / Math.sqrt(r)))
      nm.t.setAttribute('x', String(x)); nm.t.setAttribute('y', String(y - fs * 1.1))
      nm.t.setAttribute('font-size', String(fs))
      nm.t.setAttribute('opacity', String(Math.max(0, Math.min(1, (r - 0.05) / 0.15))))
      nm.t.textContent = nm.ile.name
    }
    const racine = this.byId.get(this.ds.root)!
    const fs = Math.max(22, Math.min(60, 30 / Math.sqrt(r)))
    const [bx2, by2] = proj(racine.x, racine.y + R_BERCY * 0.55)
    this.bercy.setAttribute('x', String(bx2)); this.bercy.setAttribute('y', String(by2)); this.bercy.setAttribute('font-size', String(fs))
    this.bercy.textContent = 'BERCY'
    const [sx2, sy2] = proj(racine.x, racine.y - R_BERCY * 0.55)
    this.bercySous.setAttribute('x', String(sx2)); this.bercySous.setAttribute('y', String(sy2 + 14))
    this.bercySous.textContent = racine.name
  }

  detruire() {
    this.mort = true
    clearTimeout(this.minuterie)
    this.s.off('afterRender', this.dessiner)
    while (this.svg.firstChild) this.svg.removeChild(this.svg.firstChild)
  }
}
