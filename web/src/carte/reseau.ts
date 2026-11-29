// Réseau hydrographique / routier : les flux d'un programme vers ses opérateurs forment un arbre (delta),
// un tronc qui se divise en bras, au lieu d'un éventail de lignes qui se chevauchent.
export type Nature = 'scsp' | 'transfert' // subvention pour charges de service public (rivière) / transfert (route)

export type Pt = [number, number]
export interface Segment {
  pts: Pt[]
  meur: number
  feuilles: string[] // opérateurs desservis en aval
  source: string // programme
  nature: Nature
  feuille: boolean
}
interface Cible { id: string; x: number; y: number; meur: number }

const norm = (x: number, y: number): Pt => { const l = Math.hypot(x, y) || 1; return [x / l, y / l] }

function trace(a: Pt, b: Pt, dir: Pt, nature: Nature, graine: number): Pt[] {
  const len = Math.hypot(b[0] - a[0], b[1] - a[1])
  if (nature === 'transfert') {
    // route : presque droite, un léger coude
    const px = -(b[1] - a[1]) / (len || 1), py = (b[0] - a[0]) / (len || 1)
    const k = ((graine % 5) - 2) * 0.04 * len
    return [a, [(a[0] + b[0]) / 2 + px * k, (a[1] + b[1]) / 2 + py * k], b]
  }
  // rivière : courbe tangente au bras amont, avec de petits méandres
  const c: Pt = [a[0] + dir[0] * len * 0.4, a[1] + dir[1] * len * 0.4]
  const [px, py] = norm(-(b[1] - a[1]), b[0] - a[0])
  const pts: Pt[] = []
  const n = Math.max(6, Math.round(len / 3))
  for (let k = 0; k <= n; k++) {
    const u = k / n
    const x = (1 - u) ** 2 * a[0] + 2 * (1 - u) * u * c[0] + u * u * b[0]
    const y = (1 - u) ** 2 * a[1] + 2 * (1 - u) * u * c[1] + u * u * b[1]
    const m = Math.sin(u * Math.PI * (2 + (graine % 3))) * Math.sin(u * Math.PI) * Math.min(2.2, len * 0.05)
    pts.push([x + px * m, y + py * m])
  }
  return pts
}

export function arbre(source: string, src: Pt, cibles: Cible[], nature: Nature, centreIle: Pt): Segment[] {
  const out: Segment[] = []
  let graine = 0
  const construire = (from: Pt, dir: Pt, groupe: Cible[]) => {
    const somme = groupe.reduce((s, c) => s + c.meur, 0)
    if (groupe.length === 1) {
      const c = groupe[0]
      out.push({ pts: trace(from, [c.x, c.y], dir, nature, graine++), meur: c.meur, feuilles: [c.id], source, nature, feuille: true })
      return
    }
    const cx = groupe.reduce((s, c) => s + c.x, 0) / groupe.length
    const cy = groupe.reduce((s, c) => s + c.y, 0) / groupe.length
    const d = Math.hypot(cx - from[0], cy - from[1])
    if (d < 10) { // trop près pour une nouvelle bifurcation : on distribue directement
      for (const c of groupe) construire(from, dir, [c])
      return
    }
    const b: Pt = [from[0] + (cx - from[0]) * 0.5, from[1] + (cy - from[1]) * 0.5]
    out.push({ pts: trace(from, b, dir, nature, graine++), meur: somme, feuilles: groupe.map((c) => c.id), source, nature, feuille: false })
    const nd = norm(b[0] - from[0], b[1] - from[1])
    // partage en deux bras par l'angle autour de la bifurcation
    const tri = [...groupe].sort((u, v) => Math.atan2(u.y - b[1], u.x - b[0]) - Math.atan2(v.y - b[1], v.x - b[0]))
    // coupe là où l'écart angulaire est le plus grand (les voisins restent ensemble)
    let coupe = 0, ecart = -1
    for (let i = 0; i < tri.length; i++) {
      const a1 = Math.atan2(tri[i].y - b[1], tri[i].x - b[0])
      const a2 = Math.atan2(tri[(i + 1) % tri.length].y - b[1], tri[(i + 1) % tri.length].x - b[0]) + (i + 1 === tri.length ? 2 * Math.PI : 0)
      if (a2 - a1 > ecart) { ecart = a2 - a1; coupe = i + 1 }
    }
    const rot = [...tri.slice(coupe), ...tri.slice(0, coupe)]
    const moitie = Math.ceil(rot.length / 2)
    construire(b, nd, rot.slice(0, moitie))
    construire(b, nd, rot.slice(moitie))
  }
  // direction initiale : du centre de l'île vers l'extérieur
  construire(src, norm(src[0] - centreIle[0], src[1] - centreIle[1]), cibles)
  return out
}
