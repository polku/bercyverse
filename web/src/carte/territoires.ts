// Territoires des catégories d'opérateurs : une région de l'île autour des membres de chaque catégorie, à la manière
// d'un département sur une carte. Chaque nœud a sa « commune » (les points plus proches de lui que de tout autre, dans
// un rayon maximal) ; un territoire est la réunion des communes de ses membres, aux bords adoucis. Un nœud étranger
// n'y retire que sa propre commune. Le placement des îles (pipeline, carte.py) regroupe les membres pour qu'il soit
// d'un seul tenant.
// Calcul unique au chargement (positions fixes).
import type { DNode } from '../dataset'
import type { Pt } from './reseau'

const RAYON = 19 // portée maximale d'une commune (unités du graphe) : deux membres à moins de ~38 se touchent
const SEUIL = 0.5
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
  /** Points du contour : une rivière qui finance la catégorie s'arrête au plus proche (elle se jette dans le territoire). */
  bord: Pt[]
}

/** Point du bord du territoire le plus proche de `de` (embouchure d'une rivière venant de là). */
export const embouchure = (t: Territoire, de: Pt): Pt =>
  t.bord.reduce((m, b) => ((b[0] - de[0]) ** 2 + (b[1] - de[1]) ** 2 < (m[0] - de[0]) ** 2 + (m[1] - de[1]) ** 2 ? b : m), t.bord[0])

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
  for (const n of nodes) if (n.parent && ['categorie', 'groupe'].includes(byId.get(n.parent)?.kind ?? ''))
    membres.set(n.parent, [...(membres.get(n.parent) ?? []), n])
  const out = new Map<string, Territoire>()
  // tous les nœuds qui découpent l'espace (les catégories n'en font pas partie : leur nœud est déplacé au cœur
  // de leur propre territoire)
  const sites = nodes.filter((n) => n.kind !== 'categorie' && n.kind !== 'groupe' && n.kind !== 'root')
  for (const [id, ms] of membres) {
    const xs = ms.map((n) => n.x), ys = ms.map((n) => n.y)
    const m = RAYON + 2 * PAS
    const x0 = Math.min(...xs) - m, y0 = Math.min(...ys) - m, x1 = Math.max(...xs) + m, y1 = Math.max(...ys) + m
    const nx = Math.ceil((x1 - x0) / PAS) + 1, ny = Math.ceil((y1 - y0) / PAS) + 1
    const dedans = new Set(ms.map((n) => n.id))
    const proches = sites.filter((n) => n.x > x0 - RAYON && n.x < x1 + RAYON && n.y > y0 - RAYON && n.y < y1 + RAYON)
    // commune de chaque nœud : les points plus proches de lui que de tout autre, à moins de RAYON
    const ind = new Float32Array(nx * ny)
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
      const x = x0 + i * PAS, y = y0 + j * PAS
      let best = RAYON * RAYON, membre = false
      for (const n of proches) {
        const d = (n.x - x) ** 2 + (n.y - y) ** 2
        if (d < best) { best = d; membre = dedans.has(n.id) }
      }
      ind[j * nx + i] = membre ? 1 : 0
    }
    // léger flou pour des bords arrondis, puis bord de grille à zéro (contours fermés)
    let v = ind
    for (let passe = 0; passe < 2; passe++) {
      const w = new Float32Array(nx * ny)
      for (let j = 1; j < ny - 1; j++) for (let i = 1; i < nx - 1; i++) {
        let s = 0
        for (let b = -1; b <= 1; b++) for (let a = -1; a <= 1; a++) s += v[(j + b) * nx + i + a]
        w[j * nx + i] = s / 9
      }
      v = w
    }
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
    out.set(id, { id, lignes: lignesNom(byId.get(id)!.name), path: lisser(anneaux), centre, largeur: Math.max(...bx) - Math.min(...bx), bord })
  }
  return out
}
