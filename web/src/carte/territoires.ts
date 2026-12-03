// Territoires des catégories d'opérateurs : une région de l'île autour des membres de chaque catégorie, à la manière
// d'un département sur une carte. Région = zone où un champ (bosse gaussienne sur chaque membre, creux sur chaque
// autre nœud) dépasse un seuil : elle épouse les membres et contourne les nœuds étrangers, sans enveloppe convexe.
// Calcul unique au chargement (positions fixes).
import type { DNode } from '../dataset'
import type { Pt } from './reseau'

const SIG_IN = 14 // portée d'un membre (unités du graphe) : deux membres à moins de ~30 se rejoignent
const SIG_OUT = 7 // portée du creux autour d'un nœud étranger
const POIDS_OUT = 3
const SEUIL = 0.55
const PAS = 2 // maille de la grille

export interface Territoire {
  id: string
  /** Nom à écrire, découpé en lignes. */
  lignes: string[]
  /** Contour lissé, en coordonnées du graphe. */
  path: Path2D
  /** Point le plus éloigné du bord : on y écrit le nom (et on y place le nœud de la catégorie). */
  centre: Pt
  /** Largeur de la région (unités du graphe). */
  largeur: number
}

/** « ARS - Agences régionales de santé » -> « ARS » ; sinon le nom, en lignes d'environ 22 caractères. */
const lignesNom = (nom: string): string[] => {
  const m = nom.match(/^(\S{1,14}) - /)
  const t = m ? m[1] : nom
  const out: string[] = []
  for (const mot of t.split(/\s+/)) {
    const l = out.length ? out[out.length - 1] : ''
    if (l && (l + ' ' + mot).length <= 22) out[out.length - 1] = l + ' ' + mot
    else out.push(mot)
  }
  return out
}

/** Contours d'iso-valeur (marching squares), chaînés en anneaux fermés. */
function contours(v: Float32Array, nx: number, ny: number, x0: number, y0: number): Pt[][] {
  const val = (i: number, j: number) => v[j * nx + i]
  // identifiant d'arête : horizontale (i,j)-(i+1,j) = 2k, verticale (i,j)-(i,j+1) = 2k+1, k = j*nx+i
  const H = (i: number, j: number) => 2 * (j * nx + i)
  const V = (i: number, j: number) => 2 * (j * nx + i) + 1
  const point = (id: number): Pt => {
    const k = id >> 1, i = k % nx, j = (k - i) / nx
    if (id & 1) {
      const a = val(i, j), b = val(i, j + 1), f = (SEUIL - a) / (b - a)
      return [x0 + i * PAS, y0 + (j + f) * PAS]
    }
    const a = val(i, j), b = val(i + 1, j), f = (SEUIL - a) / (b - a)
    return [x0 + (i + f) * PAS, y0 + j * PAS]
  }
  const adj = new Map<number, number[]>()
  const lien = (a: number, b: number) => {
    adj.set(a, [...(adj.get(a) ?? []), b])
    adj.set(b, [...(adj.get(b) ?? []), a])
  }
  for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
    const tl = val(i, j) > SEUIL, tr = val(i + 1, j) > SEUIL, br = val(i + 1, j + 1) > SEUIL, bl = val(i, j + 1) > SEUIL
    const haut = H(i, j), droite = V(i + 1, j), bas = H(i, j + 1), gauche = V(i, j)
    if (tl === br && tr === bl && tl !== tr) {
      // point-selle : on tranche avec la valeur au centre de la maille
      const centre = (val(i, j) + val(i + 1, j) + val(i + 1, j + 1) + val(i, j + 1)) / 4 > SEUIL
      if (centre === tl) { lien(haut, droite); lien(bas, gauche) } else { lien(gauche, haut); lien(droite, bas) }
      continue
    }
    const x: number[] = []
    if (tl !== tr) x.push(haut)
    if (tr !== br) x.push(droite)
    if (br !== bl) x.push(bas)
    if (bl !== tl) x.push(gauche)
    if (x.length === 2) lien(x[0], x[1])
  }
  const vus = new Set<number>()
  const anneaux: Pt[][] = []
  for (const depart of adj.keys()) {
    if (vus.has(depart)) continue
    const anneau: Pt[] = []
    let prec = -1, cur = depart
    while (!vus.has(cur)) {
      vus.add(cur)
      anneau.push(point(cur))
      const suiv = (adj.get(cur) ?? []).find((n) => n !== prec && !vus.has(n))
      if (suiv === undefined) break
      prec = cur; cur = suiv
    }
    if (anneau.length >= 4) anneaux.push(anneau)
  }
  return anneaux
}

/** Tracé lissé : courbes passant par les milieux des côtés. */
const lisser = (anneaux: Pt[][]): Path2D => {
  const p = new Path2D()
  for (const a of anneaux) {
    const n = a.length
    const mil = (k: number): Pt => [(a[k % n][0] + a[(k + 1) % n][0]) / 2, (a[k % n][1] + a[(k + 1) % n][1]) / 2]
    const m0 = mil(0)
    p.moveTo(m0[0], m0[1])
    for (let k = 1; k <= n; k++) {
      const m = mil(k)
      p.quadraticCurveTo(a[k % n][0], a[k % n][1], m[0], m[1])
    }
    p.closePath()
  }
  return p
}

export function territoires(nodes: DNode[]): Map<string, Territoire> {
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const membres = new Map<string, DNode[]>()
  for (const n of nodes) if (n.parent && byId.get(n.parent)?.kind === 'categorie')
    membres.set(n.parent, [...(membres.get(n.parent) ?? []), n])
  const out = new Map<string, Territoire>()
  for (const [id, ms] of membres) {
    const m = 3 * SIG_IN
    const xs = ms.map((n) => n.x), ys = ms.map((n) => n.y)
    const x0 = Math.min(...xs) - m, y0 = Math.min(...ys) - m, x1 = Math.max(...xs) + m, y1 = Math.max(...ys) + m
    const nx = Math.ceil((x1 - x0) / PAS) + 1, ny = Math.ceil((y1 - y0) / PAS) + 1
    const v = new Float32Array(nx * ny)
    const bosse = (cx: number, cy: number, sig: number, poids: number) => {
      const r = 3 * sig
      const i0 = Math.max(0, Math.floor((cx - r - x0) / PAS)), i1 = Math.min(nx - 1, Math.ceil((cx + r - x0) / PAS))
      const j0 = Math.max(0, Math.floor((cy - r - y0) / PAS)), j1 = Math.min(ny - 1, Math.ceil((cy + r - y0) / PAS))
      for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
        const dx = x0 + i * PAS - cx, dy = y0 + j * PAS - cy
        v[j * nx + i] += poids * Math.exp(-(dx * dx + dy * dy) / (sig * sig))
      }
    }
    for (const n of ms) bosse(n.x, n.y, SIG_IN, 1)
    const dedans = new Set(ms.map((n) => n.id))
    for (const n of nodes) {
      if (dedans.has(n.id) || n.id === id || n.kind === 'root') continue
      if (n.x < x0 - 3 * SIG_OUT || n.x > x1 + 3 * SIG_OUT || n.y < y0 - 3 * SIG_OUT || n.y > y1 + 3 * SIG_OUT) continue
      bosse(n.x, n.y, SIG_OUT, -POIDS_OUT)
    }
    // bord de grille sous le seuil : contours fermés
    for (let i = 0; i < nx; i++) { v[i] = 0; v[(ny - 1) * nx + i] = 0 }
    for (let j = 0; j < ny; j++) { v[j * nx] = 0; v[j * nx + nx - 1] = 0 }
    const anneaux = contours(v, nx, ny, x0, y0)
    if (!anneaux.length) continue
    // centre : point intérieur le plus éloigné du contour
    const bord = anneaux.flat()
    let centre: Pt = [xs.reduce((a, b) => a + b, 0) / xs.length, ys.reduce((a, b) => a + b, 0) / ys.length], meilleur = -1
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
      if (v[j * nx + i] <= SEUIL) continue
      const x = x0 + i * PAS, y = y0 + j * PAS
      let d = Infinity
      for (const b of bord) d = Math.min(d, (b[0] - x) ** 2 + (b[1] - y) ** 2)
      if (d > meilleur) { meilleur = d; centre = [x, y] }
    }
    const bx = bord.map((b) => b[0])
    out.set(id, { id, lignes: lignesNom(byId.get(id)!.name), path: lisser(anneaux), centre, largeur: Math.max(...bx) - Math.min(...bx) })
  }
  return out
}
