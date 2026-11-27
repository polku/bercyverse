import Graph from 'graphology'
import type { Dataset, DNode } from './dataset'

export const ROOT_COLOR = '#e0b84c'

export function edgeSize(amountMeur: number): number {
  return 0.6 + Math.log10(Math.max(amountMeur, 1)) * 0.75
}

/** Coordonnées stables et partageables, ex. « X+042 · Y−017 ». */
export function coordLabel(x: number, y: number): string {
  const f = (n: number, axis: string) =>
    `${axis}${n < 0 ? '−' : '+'}${String(Math.abs(Math.round(n))).padStart(3, '0')}`
  return `${f(x, 'X')} · ${f(y, 'Y')}`
}

export function colorOf(ds: Dataset, n: DNode): string {
  if (n.kind === 'root') return ROOT_COLOR
  return ds.territories.find((t) => t.id === n.territory)?.color ?? '#8b95ad'
}

export function buildGraph(ds: Dataset): Graph {
  const g = new Graph({ multi: false, type: 'directed' })
  const colors = new Map(ds.territories.map((t) => [t.id, t.color]))
  for (const n of ds.nodes) {
    g.addNode(n.id, {
      x: n.x,
      y: n.y,
      size: n.size,
      color: n.kind === 'root' ? ROOT_COLOR : (colors.get(n.territory) ?? '#8b95ad'),
      label: n.name,
      shape: n.kind === 'programme' ? 'diamond' : n.kind === 'operateur' || n.kind === 'categorie' ? 'square' : 'circle',
    })
  }
  // Une arête de flux remplace l'arête hiérarchique entre la même paire (graphe simple).
  const flux = new Set(ds.edges.filter((e) => e.kind === 'flux').map((e) => `${e.s}>${e.t}`))
  for (const e of ds.edges) {
    if (!g.hasNode(e.s) || !g.hasNode(e.t)) continue
    if (e.kind === 'flux') {
      g.addEdgeWithKey(`f:${e.s}>${e.t}`, e.s, e.t, {
        size: edgeSize(e.amount ?? 0),
        color: '#c9a24b66',
        kind: 'flux',
        path: 'curved',
      })

    } else if (!flux.has(`${e.s}>${e.t}`)) {
      g.addEdgeWithKey(`h:${e.t}`, e.s, e.t, { size: 1.2, color: `${g.getNodeAttribute(e.t, 'color') as string}66`, kind: 'hier', path: 'straight' })
    }
  }
  return g
}

/** Plus court chemin (non orienté) racine -> cible, pour partager une ramification. */
export function pathFromRoot(g: Graph, root: string, target: string): string[] {
  if (!g.hasNode(target)) return []
  const prev = new Map<string, string | null>([[root, null]])
  const queue = [root]
  while (queue.length) {
    const cur = queue.shift()!
    if (cur === target) break
    for (const n of g.neighbors(cur)) {
      if (!prev.has(n)) {
        prev.set(n, cur)
        queue.push(n)
      }
    }
  }
  if (!prev.has(target)) return [target]
  const path: string[] = []
  for (let c: string | null = target; c; c = prev.get(c) ?? null) path.unshift(c)
  return path
}

/** Position 3D stable : x/z viennent du plan 2D, la hauteur du niveau hiérarchique. */
export function pos3d(n: DNode): { x: number; y: number; z: number } {
  let h = 2166136261
  for (let i = 0; i < n.id.length; i++) h = Math.imul(h ^ n.id.charCodeAt(i), 16777619)
  const jitter = ((h >>> 0) % 1000) / 1000 - 0.5
  return { x: n.x * 1.5, y: 90 - n.depth * 34 + jitter * 16, z: n.y * 1.5 }
}
