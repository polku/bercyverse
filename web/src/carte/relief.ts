// Relief de la carte : chaque île (mission) est une plaine, chaque organisme y élève une montagne selon l'argent
// qu'il reçoit (échelle logarithmique). Calcul par « tampons » autour de chaque nœud (rapide).
import type { Dataset, DNode } from '../dataset'

export const COTE = 0.3 // altitude du trait de côte
export const R_BERCY = 95 // rayon de l'île centrale (même valeur que pipeline/carte.py)

export interface Champ {
  res: number
  borne: number
  pas: number
  H: Float32Array // altitude
  dom: Int16Array // île dominante (indice dans iles), -1 = Bercy
  iles: string[] // identifiants des îles (enfants de la racine)
  ileDe: Map<string, string> // nœud -> île
  recu: Map<string, number> // M€ reçus (flux)
  sources: Source[] // collines et plaines, pour le rendu détaillé
  grilleSrc: Map<number, number[]> // index spatial des sources (cases de PAS_SRC)
}
export interface Source { x: number; y: number; r: number; base: number; sb: number; a: number; sa: number }
const PAS_SRC = 50
const DEFORME_MAX = 16 // déplacement maximal de la déformation (unités du graphe)

/**
 * Déformation douce du terrain (somme de sinus) : rend les côtes irrégulières, caps et baies,
 * même pour une île faite d'une seule colline. Identique pour l'image d'ensemble et le zoom détaillé.
 */
export function deformer(x: number, y: number): [number, number] {
  return [
    x + 7 * Math.sin(0.051 * y + 0.9) + 4.5 * Math.sin(0.13 * y + 0.105 * x + 2.1) + 3 * Math.sin(0.27 * x + 0.31 * y),
    y + 7 * Math.sin(0.047 * x + 2.3) + 4.5 * Math.sin(0.12 * x - 0.08 * y + 0.4) + 3 * Math.sin(0.29 * y - 0.23 * x + 1.7),
  ]
}
// clé numérique de case (une clé texte par pixel coûtait plus cher que le calcul du relief lui-même)
const cle = (i: number, j: number) => (i + 32768) * 65536 + (j + 32768)

export function ileDe(ds: Dataset): Map<string, string> {
  const par = new Map(ds.nodes.map((n) => [n.id, n.parent]))
  const out = new Map<string, string>()
  for (const n of ds.nodes) {
    let c: string | null = n.id
    while (c && par.get(c) && par.get(c) !== ds.root) c = par.get(c)!
    out.set(n.id, n.id === ds.root ? ds.root : c ?? ds.root)
  }
  return out
}

/** Rayon de l'île d'une branche ou d'un financeur de la Sécu (même formule que pipeline/carte.py `rayon_branche`). */
export const rayonBranche = (budget: number | null | undefined) => 26 + Math.sqrt(Math.max(0, budget ?? 0)) / 14

/** Nœud montré en mer, pas comme une terre (la dette sociale : le maelström). */
export const enMer = (n: DNode) => n.kind === 'dette'
/** Une île de la carte : un enfant de la racine qui n'est pas en mer. */
export const estIle = (n: DNode, root: string) => n.parent === root && !enMer(n)

/** Île posée au centre à la place de Bercy (pipeline/carte.py `disposer(centre=…)`) : sa capitale est sur la racine. */
export function ileCentrale(ds: Pick<Dataset, 'nodes' | 'root'>): DNode | undefined {
  const r = ds.nodes.find((n) => n.id === ds.root)
  return r && ds.nodes.find((n) => estIle(n, ds.root) && Math.hypot(n.x - r.x, n.y - r.y) < 1)
}

/** L'île centrale et ses presqu'îles. */
export function ilesCentrales(ds: Dataset): Set<string> {
  const c = ileCentrale(ds)
  if (!c) return new Set()
  return new Set([c.id, ...ds.nodes.filter((n) => n.isthme === c.id).map((n) => n.id)])
}

/** Rayon du disque central que les routes maritimes contournent. */
export function rayonCentral(ds: Dataset): number {
  const c = ileCentrale(ds)
  return c ? rayonBranche(c.budget) * 1.27 : R_BERCY
}

export function champ(ds: Dataset, res = 520): Champ {
  const ile = ileDe(ds)
  const centrale = ileCentrale(ds)
  const iles = ds.nodes.filter((n) => estIle(n, ds.root)).map((n) => n.id)
  const idx = new Map(iles.map((id, i) => [id, i]))
  const recu = new Map<string, number>()
  for (const e of ds.edges) if (e.kind === 'flux') recu.set(e.t, (recu.get(e.t) ?? 0) + (e.amount ?? 0))
  // imposition ou poste de la Sécu : pas de flux entrant, sa montagne est à la mesure de son montant
  for (const n of ds.nodes) if ((n.kind === 'imposition' || n.kind === 'poste') && n.budget) recu.set(n.id, n.budget)
  const maxOp = Math.max(1, ...ds.nodes.filter((n) => ['operateur', 'categorie', 'imposition', 'poste'].includes(n.kind)).map((n) => recu.get(n.id) ?? 0))
  const imp = (m: number) => Math.log10(1 + m) / Math.log10(1 + maxOp)

  const borne = Math.max(...ds.nodes.filter((n) => !enMer(n)).map((n) => Math.max(Math.abs(n.x), Math.abs(n.y)))) + 70
  const pas = (2 * borne) / (res - 1)
  const B = new Float32Array(res * res), M = new Float32Array(res * res), best = new Float32Array(res * res)
  const dom = new Int16Array(res * res).fill(-1)
  const WX = new Float32Array(res * res), WY = new Float32Array(res * res)
  for (let j = 0; j < res; j++) for (let i = 0; i < res; i++) {
    const [wx, wy] = deformer(-borne + i * pas, -borne + j * pas)
    WX[j * res + i] = wx; WY[j * res + i] = wy
  }

  const tampon = (x: number, y: number, r: number, base: number, sb: number, a: number, sa: number) => {
    const rad = Math.max(sb, sa) * 3 + DEFORME_MAX
    const i0 = Math.max(0, Math.floor((x - rad + borne) / pas)), i1 = Math.min(res - 1, Math.ceil((x + rad + borne) / pas))
    const j0 = Math.max(0, Math.floor((y - rad + borne) / pas)), j1 = Math.min(res - 1, Math.ceil((y + rad + borne) / pas))
    for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
      const k = j * res + i
      const d2 = (WX[k] - x) ** 2 + (WY[k] - y) ** 2
      const b = base * Math.exp(-d2 / (2 * sb * sb))
      B[k] += b
      if (a) M[k] += a * Math.exp(-d2 / (2 * sa * sa))
      if (b > best[k]) { best[k] = b; dom[k] = r }
    }
  }
  const sources: Source[] = []
  const ajouter = (x: number, y: number, r: number, base: number, sb: number, a: number, sa: number) => {
    sources.push({ x, y, r, base, sb, a, sa })
    tampon(x, y, r, base, sb, a, sa)
  }
  const src = (n: DNode) => {
    const r = n.id === ds.root ? -1 : idx.get(ile.get(n.id)!) ?? -1
    switch (n.kind) {
      case 'root':
        if (centrale) break // une île occupe le centre : pas de Bercy
        ajouter(n.x, n.y, -1, 0.5, R_BERCY / 1.05, 0, 1)
        for (const [t, i] of [[0.4, 0], [1.5, 1], [2.3, 2], [3.4, 0], [4.4, 1], [5.5, 2]] as const)
          ajouter(n.x + Math.cos(t) * R_BERCY * 0.62, n.y + Math.sin(t) * R_BERCY * 0.62, -1, 0.22 + 0.06 * i, R_BERCY * 0.32, 0, 1)
        break
      case 'ensemble':
        ajouter(n.x, n.y, r, 0.55, 46, 0.9, 26)
        break
      case 'mission':
        ajouter(n.x, n.y, r, 0.3, 26, 0.08, 10)
        break
      case 'ressource':
      case 'branche': // carte de la Sécu : une île par branche ou financeur, à la mesure de son montant (même rayon que pipeline/carte.py)
        ajouter(n.x, n.y, r, 0.4, rayonBranche(n.budget), 0.6, 18)
        break
      case 'programme':
        ajouter(n.x, n.y, r, 0.26, 18, 0, 1)
        break
      default: {
        const k = imp(recu.get(n.id) ?? 0)
        ajouter(n.x, n.y, r, 0.24, 16, 0.8 * k ** 2.2, 4 + 7 * k)
      }
    }
  }
  for (const n of ds.nodes) if (!enMer(n)) src(n)
  // isthmes : une chaîne de petites collines basses entre la capitale d'une presqu'île et celle de son île ; leur somme
  // dépasse à peine le trait de côte, d'où une bande de terre étroite (≈ 8 unités) au travers du bras de mer
  for (const p of ds.nodes) {
    const q = p.isthme ? ds.nodes.find((n) => n.id === p.isthme) : undefined
    if (!q) continue
    const L = Math.hypot(p.x - q.x, p.y - q.y), nb = Math.ceil(L / 5)
    for (let i = 0; i <= nb; i++) {
      const t = i / nb
      ajouter(q.x + (p.x - q.x) * t, q.y + (p.y - q.y) * t, idx.get(t < 0.5 ? q.id : p.id) ?? -1, 0.1, 5, 0, 1)
    }
  }
  const H = new Float32Array(res * res)
  for (let k = 0; k < res * res; k++) H[k] = Math.min(B[k], COTE + 0.08) + (B[k] > COTE ? M[k] : M[k] * (B[k] / COTE) ** 4)
  const grilleSrc = new Map<number, number[]>()
  sources.forEach((q, k) => {
    const rad = Math.max(q.sb, q.sa) * 3
    for (let i = Math.floor((q.x - rad) / PAS_SRC); i <= Math.floor((q.x + rad) / PAS_SRC); i++)
      for (let j = Math.floor((q.y - rad) / PAS_SRC); j <= Math.floor((q.y + rad) / PAS_SRC); j++) {
        const l = grilleSrc.get(cle(i, j)) ?? []
        l.push(k)
        grilleSrc.set(cle(i, j), l)
      }
  })
  return { res, borne, pas, H, dom, iles, ileDe: ile, recu, sources, grilleSrc }
}

const hex = (c: string): number[] => [parseInt(c.slice(1, 3), 16), parseInt(c.slice(3, 5), 16), parseInt(c.slice(5, 7), 16)]
const mix = (a: number[], b: number[], t: number) => a.map((v, i) => v + (b[i] - v) * t)
const BRUME = [40, 46, 64]
const L = [-0.55, -0.55, 0.63]

/** Couleur d'un point : mer selon la profondeur, terre selon l'île, l'altitude et l'ombrage, brouillard sinon. */
function couleur(h: number, r: number, vu: number, dx: number, dy: number, cols: number[][], or: number[]): number[] {
  if (h < COTE) {
    const rgb = mix([7, 11, 22], [22, 40, 70], Math.pow(h / COTE, 2.2))
    return h > COTE * 0.86 ? mix(rgb, [52, 82, 112], 0.35) : rgb
  }
  if (vu <= 0) return BRUME
  const base = r < 0 ? or : cols[r]
  const t = Math.min(1, (h - COTE) / 0.85)
  let rgb = mix(mix(base, [27, 34, 51], 0.68), mix(base, [27, 34, 51], 0.25), Math.min(1, t * 1.4))
  if (t > 0.8) rgb = mix(rgb, [238, 234, 222], Math.min(0.75, (t - 0.8) / 0.2))
  const nx = -dx * 55, ny = -dy * 55, nn = Math.hypot(nx, ny, 1)
  const sh = (nx * L[0] + ny * L[1] + L[2]) / nn
  rgb = rgb.map((v) => Math.min(235, v * Math.max(0.4, Math.min(1.12, 0.3 + sh * 0.95))))
  return vu < 1 ? mix(BRUME, rgb, vu) : rgb
}

/** Ce qu'il faut du champ pour peindre l'image d'ensemble (transmis au worker). */
export interface ChampImage { res: number; borne: number; pas: number; H: Float32Array; dom: Int16Array }

/**
 * Image ombrée de toute la carte : mer, terres teintées par île et par altitude, brouillard gris hors des zones
 * explorées ; côtes et courbes de niveau sont dessinées dans l'image (bien plus léger que des chemins SVG).
 * Sans DOM : fonctionne dans un worker (OffscreenCanvas).
 */
export function peindreEnsemble(c: ChampImage, couleurs: string[], masque: Float32Array): OffscreenCanvas {
  const { res, pas, borne } = c
  const cv = new OffscreenCanvas(res, res)
  const ctx = cv.getContext('2d')!
  const img = ctx.createImageData(res, res)
  const cols = couleurs.map(hex)
  const or = hex('#e0b84c')
  for (let j = 0; j < res; j++) for (let i = 0; i < res; i++) {
    const k = j * res + i
    const i0 = Math.max(0, i - 1), i1 = Math.min(res - 1, i + 1), j0 = Math.max(0, j - 1), j1 = Math.min(res - 1, j + 1)
    const dx = (c.H[j * res + i1] - c.H[j * res + i0]) / (2 * pas), dy = (c.H[j1 * res + i] - c.H[j0 * res + i]) / (2 * pas)
    const rgb = couleur(c.H[k], c.dom[k], masque[k], dx, dy, cols, or)
    img.data[k * 4] = rgb[0]; img.data[k * 4 + 1] = rgb[1]; img.data[k * 4 + 2] = rgb[2]; img.data[k * 4 + 3] = 255
  }
  ctx.putImageData(img, 0, 0)
  const big = new OffscreenCanvas(res * 2, res * 2)
  const g = big.getContext('2d')!
  g.imageSmoothingEnabled = true
  g.drawImage(cv, 0, 0, res * 2, res * 2)
  const k = 2 / pas
  g.setTransform(k, 0, 0, k, borne * k, borne * k)
  const traits = courbes(c, masque)
  g.lineJoin = 'round'
  g.strokeStyle = 'rgba(255,255,255,0.12)'; g.lineWidth = 0.7 / k; g.stroke(new Path2D(traits.niveaux))
  g.strokeStyle = 'rgba(216,230,242,0.6)'; g.lineWidth = 1.3 / k; g.stroke(new Path2D(traits.cote))
  g.setLineDash([5 / k, 5 / k]); g.strokeStyle = '#56627f'; g.lineWidth = 1.2 / k; g.stroke(new Path2D(traits.coteBrouillard))
  return big
}

/** Courbes de niveau (marching squares) : côte explorée, côte dans le brouillard, niveaux intérieurs. */
export function courbes(c: ChampImage, masque: Float32Array) {
  const { res, borne, pas, H } = c
  const out = { cote: '', coteBrouillard: '', niveaux: '' }
  const niveaux = [COTE, ...Array.from({ length: 7 }, (_, k) => COTE + 0.08 + 0.1 * (k + 1))]
  const X = (i: number) => -borne + i * pas
  const f = (p: number[]) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`
  for (const l of niveaux) {
    const d: string[] = [], db: string[] = []
    for (let j = 0; j < res - 1; j++) for (let i = 0; i < res - 1; i++) {
      const tl = H[j * res + i], tr = H[j * res + i + 1], br = H[(j + 1) * res + i + 1], bl = H[(j + 1) * res + i]
      const cas = (tl > l ? 8 : 0) | (tr > l ? 4 : 0) | (br > l ? 2 : 0) | (bl > l ? 1 : 0)
      if (cas === 0 || cas === 15) continue
      const x = X(i), y = X(j)
      const T = [x + ((l - tl) / (tr - tl)) * pas, y], R = [x + pas, y + ((l - tr) / (br - tr)) * pas]
      const B = [x + ((l - bl) / (br - bl)) * pas, y + pas], Lf = [x, y + ((l - tl) / (bl - tl)) * pas]
      const segs: number[][][] = []
      switch (cas) {
        case 1: case 14: segs.push([Lf, B]); break
        case 2: case 13: segs.push([B, R]); break
        case 3: case 12: segs.push([Lf, R]); break
        case 4: case 11: segs.push([T, R]); break
        case 5: segs.push([Lf, T], [B, R]); break
        case 6: case 9: segs.push([T, B]); break
        case 7: case 8: segs.push([Lf, T]); break
        case 10: segs.push([T, R], [Lf, B]); break
      }
      const vu = masque[j * res + i] > 0.5
      const s = segs.map(([a, b]) => `M${f(a)}L${f(b)}`).join('')
      if (l === COTE) (vu ? d : db).push(s)
      else if (vu) d.push(s)
    }
    if (l === COTE) { out.cote = d.join(''); out.coteBrouillard = db.join('') } else out.niveaux += d.join('')
  }
  return out
}

export const masqueVide = (c: Champ) => new Float32Array(c.res * c.res)

/** Dévoile un disque autour d'un point (bord adouci). */
export function tamponner(c: Champ, m: Float32Array, x: number, y: number, rayon: number) {
  const { res, borne, pas } = c
  const i0 = Math.max(0, Math.floor((x - rayon + borne) / pas)), i1 = Math.min(res - 1, Math.ceil((x + rayon + borne) / pas))
  const j0 = Math.max(0, Math.floor((y - rayon + borne) / pas)), j1 = Math.min(res - 1, Math.ceil((y + rayon + borne) / pas))
  for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
    const d = Math.hypot(-borne + i * pas - x, -borne + j * pas - y) / rayon
    if (d >= 1) continue
    const v = d < 0.7 ? 1 : 1 - (d - 0.7) / 0.3
    const k = j * res + i
    if (v > m[k]) m[k] = v
  }
}

/** Tampon d'exploration (disque dévoilé), conservé pour le rendu détaillé du brouillard. */
export interface Tampon { x: number; y: number; r: number }

/** Marching squares sur une grille quelconque (origine x0, y0, pas px, py). */
function iso(H: Float32Array, w: number, h: number, x0: number, y0: number, px: number, py: number, l: number, garde: (i: number, j: number) => boolean): string {
  const out: string[] = []
  const f = (x: number, y: number) => `${x.toFixed(2)},${y.toFixed(2)}`
  for (let j = 0; j < h - 1; j++) for (let i = 0; i < w - 1; i++) {
    const tl = H[j * w + i], tr = H[j * w + i + 1], br = H[(j + 1) * w + i + 1], bl = H[(j + 1) * w + i]
    const cas = (tl > l ? 8 : 0) | (tr > l ? 4 : 0) | (br > l ? 2 : 0) | (bl > l ? 1 : 0)
    if (cas === 0 || cas === 15 || !garde(i, j)) continue
    const x = x0 + i * px, y = y0 + j * py
    const T = f(x + ((l - tl) / (tr - tl)) * px, y), R = f(x + px, y + ((l - tr) / (br - tr)) * py)
    const B = f(x + ((l - bl) / (br - bl)) * px, y + py), Lf = f(x, y + ((l - tl) / (bl - tl)) * py)
    switch (cas) {
      case 1: case 14: out.push(`M${Lf}L${B}`); break
      case 2: case 13: out.push(`M${B}L${R}`); break
      case 3: case 12: out.push(`M${Lf}L${R}`); break
      case 4: case 11: out.push(`M${T}L${R}`); break
      case 5: out.push(`M${Lf}L${T}`, `M${B}L${R}`); break
      case 6: case 9: out.push(`M${T}L${B}`); break
      case 7: case 8: out.push(`M${Lf}L${T}`); break
      case 10: out.push(`M${T}L${R}`, `M${Lf}L${B}`); break
    }
  }
  return out.join('')
}

/** Données transmises une fois au worker du rendu détaillé. */
export interface DonneesZone { sources: Source[]; grilleSrc: Map<number, number[]>; couleurs: string[] }

/**
 * Rendu détaillé d'une zone (coordonnées du graphe), calculé directement à partir des sources : net à tout zoom.
 * Calcul pur (sans DOM) : renvoie les pixels et les courbes (côte explorée, côte dans le brouillard, niveaux).
 */
export function calculerZone(dz: DonneesZone, tampons: Tampon[], x0: number, y0: number, x1: number, y1: number, w: number, h: number) {
  const px = (x1 - x0) / (w - 1), py = (y1 - y0) / (h - 1)
  const H = new Float32Array(w * h), D = new Int16Array(w * h), V = new Float32Array(w * h)
  const gT = new Map<number, Tampon[]>()
  for (const t of tampons) for (let i = Math.floor((t.x - t.r) / PAS_SRC); i <= Math.floor((t.x + t.r) / PAS_SRC); i++)
    for (let j = Math.floor((t.y - t.r) / PAS_SRC); j <= Math.floor((t.y + t.r) / PAS_SRC); j++) {
      const l = gT.get(cle(i, j)) ?? []
      l.push(t)
      gT.set(cle(i, j), l)
    }
  for (let j = 0; j < h; j++) {
    const y = y0 + j * py
    for (let i = 0; i < w; i++) {
      const x = x0 + i * px
      const [wx, wy] = deformer(x, y)
      const k = cle(Math.floor(wx / PAS_SRC), Math.floor(wy / PAS_SRC))
      let B = 0, M = 0, best = 0, dom = -1
      for (const q of dz.grilleSrc.get(k) ?? []) {
        const s = dz.sources[q]
        const d2 = (wx - s.x) ** 2 + (wy - s.y) ** 2
        const b = s.base * Math.exp(-d2 / (2 * s.sb * s.sb))
        B += b
        if (s.a) M += s.a * Math.exp(-d2 / (2 * s.sa * s.sa))
        if (b > best) { best = b; dom = s.r }
      }
      const o = j * w + i
      H[o] = Math.min(B, COTE + 0.08) + (B > COTE ? M : M * (B / COTE) ** 4)
      D[o] = dom
      let v = 0
      for (const t of gT.get(cle(Math.floor(x / PAS_SRC), Math.floor(y / PAS_SRC))) ?? []) {
        const d = Math.hypot(x - t.x, y - t.y) / t.r
        if (d < 1) v = Math.max(v, d < 0.7 ? 1 : 1 - (d - 0.7) / 0.3)
      }
      V[o] = v
    }
  }
  const pixels = new Uint8ClampedArray(w * h * 4)
  const cols = dz.couleurs.map(hex), or = hex('#e0b84c')
  for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
    const o = j * w + i
    const i0 = Math.max(0, i - 1), i1 = Math.min(w - 1, i + 1), j0 = Math.max(0, j - 1), j1 = Math.min(h - 1, j + 1)
    const dx = (H[j * w + i1] - H[j * w + i0]) / ((i1 - i0) * px), dy = (H[j1 * w + i] - H[j0 * w + i]) / ((j1 - j0) * py)
    const rgb = couleur(H[o], D[o], V[o], dx, dy, cols, or)
    pixels[o * 4] = rgb[0]; pixels[o * 4 + 1] = rgb[1]; pixels[o * 4 + 2] = rgb[2]; pixels[o * 4 + 3] = 255
  }
  const vu = (i: number, j: number) => V[j * w + i] > 0.5
  const cache = (i: number, j: number) => V[j * w + i] <= 0.5
  const niveaux = Array.from({ length: 7 }, (_, k) => COTE + 0.08 + 0.1 * (k + 1))
  return {
    pixels,
    cote: iso(H, w, h, x0, y0, px, py, COTE, vu),
    coteBrouillard: iso(H, w, h, x0, y0, px, py, COTE, cache),
    niveaux: niveaux.map((l) => iso(H, w, h, x0, y0, px, py, l, vu)).join(''),
  }
}
