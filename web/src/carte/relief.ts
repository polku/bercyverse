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
}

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

export function champ(ds: Dataset, res = 520): Champ {
  const ile = ileDe(ds)
  const iles = ds.nodes.filter((n) => n.parent === ds.root).map((n) => n.id)
  const idx = new Map(iles.map((id, i) => [id, i]))
  const recu = new Map<string, number>()
  for (const e of ds.edges) if (e.kind === 'flux') recu.set(e.t, (recu.get(e.t) ?? 0) + (e.amount ?? 0))
  const maxOp = Math.max(1, ...ds.nodes.filter((n) => n.kind === 'operateur' || n.kind === 'categorie').map((n) => recu.get(n.id) ?? 0))
  const imp = (m: number) => Math.log10(1 + m) / Math.log10(1 + maxOp)

  const borne = Math.max(...ds.nodes.map((n) => Math.max(Math.abs(n.x), Math.abs(n.y)))) + 70
  const pas = (2 * borne) / (res - 1)
  const B = new Float32Array(res * res), M = new Float32Array(res * res), best = new Float32Array(res * res)
  const dom = new Int16Array(res * res).fill(-1)

  const tampon = (x: number, y: number, r: number, base: number, sb: number, a: number, sa: number) => {
    const rad = Math.max(sb, sa) * 3
    const i0 = Math.max(0, Math.floor((x - rad + borne) / pas)), i1 = Math.min(res - 1, Math.ceil((x + rad + borne) / pas))
    const j0 = Math.max(0, Math.floor((y - rad + borne) / pas)), j1 = Math.min(res - 1, Math.ceil((y + rad + borne) / pas))
    for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
      const d2 = (-borne + i * pas - x) ** 2 + (-borne + j * pas - y) ** 2
      const b = base * Math.exp(-d2 / (2 * sb * sb))
      const k = j * res + i
      B[k] += b
      if (a) M[k] += a * Math.exp(-d2 / (2 * sa * sa))
      if (b > best[k]) { best[k] = b; dom[k] = r }
    }
  }
  const src = (n: DNode) => {
    const r = n.id === ds.root ? -1 : idx.get(ile.get(n.id)!) ?? -1
    switch (n.kind) {
      case 'root':
        tampon(n.x, n.y, -1, 0.5, R_BERCY / 1.05, 0, 1)
        for (const [t, i] of [[0.4, 0], [1.5, 1], [2.3, 2], [3.4, 0], [4.4, 1], [5.5, 2]] as const)
          tampon(n.x + Math.cos(t) * R_BERCY * 0.62, n.y + Math.sin(t) * R_BERCY * 0.62, -1, 0.22 + 0.06 * i, R_BERCY * 0.32, 0, 1)
        break
      case 'ensemble':
        tampon(n.x, n.y, r, 0.55, 46, 0.9, 26)
        break
      case 'mission':
        tampon(n.x, n.y, r, 0.3, 26, 0.08, 10)
        break
      case 'programme':
        tampon(n.x, n.y, r, 0.26, 18, 0, 1)
        break
      default: {
        const k = imp(recu.get(n.id) ?? 0)
        tampon(n.x, n.y, r, 0.24, 16, 0.8 * k ** 2.2, 4 + 7 * k)
      }
    }
  }
  for (const n of ds.nodes) src(n)
  const H = new Float32Array(res * res)
  for (let k = 0; k < res * res; k++) H[k] = Math.min(B[k], COTE + 0.08) + (B[k] > COTE ? M[k] : M[k] * (B[k] / COTE) ** 4)
  return { res, borne, pas, H, dom, iles, ileDe: ile, recu }
}

const hex = (c: string): number[] => [parseInt(c.slice(1, 3), 16), parseInt(c.slice(3, 5), 16), parseInt(c.slice(5, 7), 16)]
const mix = (a: number[], b: number[], t: number) => a.map((v, i) => v + (b[i] - v) * t)
const BRUME = [40, 46, 64]

/** Image ombrée : mer, terres teintées par île et par altitude, brouillard gris sans relief hors des zones explorées. */
export function image(c: Champ, couleurs: string[], masque: Float32Array): string {
  const { res, pas } = c
  const cv = document.createElement('canvas')
  cv.width = cv.height = res
  const ctx = cv.getContext('2d')!
  const img = ctx.createImageData(res, res)
  const cols = couleurs.map(hex)
  const or = hex('#e0b84c')
  const L = [-0.55, -0.55, 0.63]
  for (let j = 0; j < res; j++) for (let i = 0; i < res; i++) {
    const k = j * res + i
    const h = c.H[k]
    let rgb: number[]
    if (h < COTE) {
      rgb = mix([7, 11, 22], [22, 40, 70], Math.pow(h / COTE, 2.2))
      if (h > COTE * 0.86) rgb = mix(rgb, [52, 82, 112], 0.35)
    } else {
      const vu = masque[k]
      if (vu <= 0) rgb = BRUME
      else {
        const r = c.dom[k]
        const base = r < 0 ? or : cols[r]
        const t = Math.min(1, (h - COTE) / 0.85)
        rgb = mix(mix(base, [27, 34, 51], 0.68), mix(base, [27, 34, 51], 0.25), Math.min(1, t * 1.4))
        if (t > 0.8) rgb = mix(rgb, [238, 234, 222], Math.min(0.75, (t - 0.8) / 0.2))
        const i0 = Math.max(0, i - 1), i1 = Math.min(res - 1, i + 1), j0 = Math.max(0, j - 1), j1 = Math.min(res - 1, j + 1)
        const dx = (c.H[j * res + i1] - c.H[j * res + i0]) / (2 * pas), dy = (c.H[j1 * res + i] - c.H[j0 * res + i]) / (2 * pas)
        const nx = -dx * 55, ny = -dy * 55, nn = Math.hypot(nx, ny, 1)
        const sh = (nx * L[0] + ny * L[1] + L[2]) / nn
        rgb = rgb.map((v) => Math.min(235, v * Math.max(0.4, Math.min(1.12, 0.3 + sh * 0.95))))
        if (vu < 1) rgb = mix(BRUME, rgb, vu)
      }
    }
    img.data[k * 4] = rgb[0]; img.data[k * 4 + 1] = rgb[1]; img.data[k * 4 + 2] = rgb[2]; img.data[k * 4 + 3] = 255
  }
  ctx.putImageData(img, 0, 0)
  return cv.toDataURL()
}

/** Masque en niveaux de gris (blanc = exploré), pour estomper rivières et routes dans le brouillard. */
export function imageMasque(c: Champ, m: Float32Array): string {
  const cv = document.createElement('canvas')
  cv.width = cv.height = c.res
  const ctx = cv.getContext('2d')!
  const img = ctx.createImageData(c.res, c.res)
  for (let k = 0; k < m.length; k++) {
    const v = Math.round(255 * Math.min(1, m[k]))
    img.data[k * 4] = img.data[k * 4 + 1] = img.data[k * 4 + 2] = v
    img.data[k * 4 + 3] = 255
  }
  ctx.putImageData(img, 0, 0)
  return cv.toDataURL()
}

/** Courbes de niveau (marching squares) : côte explorée, côte dans le brouillard, niveaux intérieurs. */
export function courbes(c: Champ, masque: Float32Array) {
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
