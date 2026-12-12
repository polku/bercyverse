// Ce qui se place en mer, entre les îles : la devise de la carte et le maelström de la dette sociale. Calcul partagé par
// l'interface (qui pose le nœud « Dette sociale » au centre du maelström) et la couche carte (qui le dessine).
import type { DNode } from '../dataset'
import { enMer, estIle, ileCentrale, R_BERCY } from './relief'
import type { Pt } from './reseau'

/** Devises des terres inexplorées, à la manière du « Hic sunt dracones » des vieilles cartes. */
export const DEVISES: Record<string, string> = { etat: 'Hic sunt comitia Theodulica', secu: 'Hic sunt tributa' } // par racine de carte
export const RAYON_GOUFFRE = 44 // unités de la carte

/** Devise : en mer, à l'intérieur de l'archipel (donc toujours dans le cadrage), au point le plus éloigné des terres ;
 *  l'écart horizontal compte trois fois moins que le vertical, le texte étant bien plus large que haut. */
export function lieuDevise(nodes: DNode[], root: string): Pt | null {
  if (!DEVISES[root]) return null
  const terres = nodes.filter((n) => !enMer(n))
  const centrale = !!ileCentrale({ nodes, root })
  const xs = terres.map((n) => n.x), ys = terres.map((n) => n.y)
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const mx = (x1 - x0) * 0.1, my = (y1 - y0) * 0.1
  // Bercy est une grande île autour de la racine : l'écart s'y mesure depuis sa côte (avec son nom, écrit dessous)
  const ecart = (p: Pt) => Math.min(...terres.map((n) => n.kind === 'root' && !centrale
    ? Math.max(Math.hypot(n.x - p[0], n.y - p[1]) - R_BERCY * 1.4, 0)
    : Math.max(Math.abs(n.x - p[0]) / 3, Math.abs(n.y - p[1]))))
  let best: Pt = [(x0 + x1) / 2, y0 + my], score = -1
  for (let i = 0; i <= 24; i++) for (let j = 0; j <= 24; j++) {
    const p: Pt = [x0 + mx + ((x1 - x0 - 2 * mx) * i) / 24, y0 + my + ((y1 - y0 - 2 * my) * j) / 24]
    const s = ecart(p)
    if (s > score) { score = s; best = p }
  }
  return best
}

/** Maelström : la mer la plus dégagée entre les îles, à peine retenue vers le centre de l'archipel, loin de la devise. */
export function lieuGouffre(nodes: DNode[], root: string): Pt {
  const racine = nodes.find((n) => n.id === root)!
  const iles = nodes.filter((n) => estIle(n, root)), terres = nodes.filter((n) => n.kind !== 'root' && !enMer(n))
  const xs = iles.map((n) => n.x), ys = iles.map((n) => n.y)
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const terre = (p: Pt) => Math.min(...terres.map((n) => Math.hypot(n.x - p[0], n.y - p[1])))
  const dev = lieuDevise(nodes, root)
  let best: Pt = [racine.x, racine.y], score = -Infinity
  for (let i = 0; i <= 30; i++) for (let j = 0; j <= 30; j++) {
    const p: Pt = [x0 + ((x1 - x0) * i) / 30, y0 + ((y1 - y0) * j) / 30]
    if (dev && Math.abs(p[0] - dev[0]) < 160 && Math.abs(p[1] - dev[1]) < 70) continue
    const s = terre(p) - 0.25 * Math.hypot(p[0] - racine.x, p[1] - racine.y)
    if (s > score) { score = s; best = p }
  }
  return best
}
