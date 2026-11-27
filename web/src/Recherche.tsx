import { useEffect, useMemo, useRef, useState } from 'react'
import type { Dataset, Kind } from './dataset'
import { KIND_LABEL, fmtM } from './dataset'
import { colorOf } from './graph'

/** Minuscules sans accents ni ligatures, pour comparer sans se soucier de la saisie. */
const norm = (s: string) =>
  s.normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/œ/gi, 'oe').replace(/æ/gi, 'ae').toLowerCase()
const mots = (s: string) => norm(s).split(/[^a-z0-9]+/).filter(Boolean)

interface Entree {
  id: string
  ministere: boolean
  kind: Kind | 'ministere'
  nom: string
  champs: { poids: number; mots: string[]; texte: string }[]
  budget: number | null
  contexte: string
  couleur: string
  taille: number
}

const TYPES: { kind: Kind | 'ministere' | 'tous'; label: string }[] = [
  { kind: 'tous', label: 'Tout' },
  { kind: 'programme', label: 'Programmes' },
  { kind: 'operateur', label: 'Opérateurs' },
  { kind: 'mission', label: 'Missions' },
  { kind: 'categorie', label: 'Catégories' },
  { kind: 'ministere', label: 'Ministères' },
]

/** Distance de Levenshtein bornée à 1 (une faute de frappe sur un mot assez long). */
function proche(a: string, b: string): boolean {
  if (Math.abs(a.length - b.length) > 1) return false
  if (a.length === b.length) {
    // deux lettres voisines inversées (« nucleiare »)
    let i = 0
    while (i < a.length && a[i] === b[i]) i++
    if (i < a.length - 1 && a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2)) return true
  }
  let i = 0, j = 0, ecarts = 0
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { i++; j++; continue }
    if (++ecarts > 1) return false
    if (a.length > b.length) i++
    else if (b.length > a.length) j++
    else { i++; j++ }
  }
  return ecarts + (a.length - i) + (b.length - j) <= 1
}

function scorer(e: Entree, jetons: string[]): number {
  let total = 0
  for (const t of jetons) {
    let meilleur = 0
    for (const c of e.champs) {
      let s = 0
      for (const m of c.mots) {
        if (m === t) s = Math.max(s, 10)
        else if (m.startsWith(t)) s = Math.max(s, 7)
        else if (t.length >= 3 && m.includes(t)) s = Math.max(s, 3)
        else if (t.length >= 5 && m.length >= 5 && proche(m, t)) s = Math.max(s, 2)
      }
      meilleur = Math.max(meilleur, s * c.poids)
    }
    if (meilleur === 0) return 0
    total += meilleur
  }
  // à pertinence égale : noms courts d'abord, puis gros budgets
  return total - e.nom.length * 0.02 + (e.budget ? Math.log10(1 + Math.abs(e.budget)) * 0.3 : 0)
}

function surligner(nom: string, jetons: string[]) {
  const n = norm(nom)
  if (n.length !== nom.length) return nom // ligature : positions décalées, on n'essaie pas
  const marque = new Array<boolean>(nom.length).fill(false)
  for (const t of jetons) {
    let i = n.indexOf(t)
    while (i !== -1) {
      for (let k = i; k < i + t.length; k++) marque[k] = true
      i = n.indexOf(t, i + 1)
    }
  }
  const out: React.ReactNode[] = []
  let k = 0
  while (k < nom.length) {
    let l = k
    while (l < nom.length && marque[l] === marque[k]) l++
    out.push(marque[k] ? <mark key={k}>{nom.slice(k, l)}</mark> : nom.slice(k, l))
    k = l
  }
  return out
}

interface Props {
  ds: Dataset
  revealed: Set<string>
  onPickNode: (id: string) => void
  onPickMinistere: (id: string) => void
}

export default function Recherche({ ds, revealed, onPickNode, onPickMinistere }: Props) {
  const [q, setQ] = useState('')
  const [ouvert, setOuvert] = useState(false)
  const [type, setType] = useState<Kind | 'ministere' | 'tous'>('tous')
  const [seulementDecouverts, setSeulementDecouverts] = useState(false)
  const [actif, setActif] = useState(0)
  const champ = useRef<HTMLInputElement>(null)
  const boite = useRef<HTMLDivElement>(null)

  const index = useMemo<Entree[]>(() => {
    const byId = new Map(ds.nodes.map((n) => [n.id, n]))
    const ancetres = (id: string) => {
      const out: string[] = []
      for (let n = byId.get(id), g = 0; n && n.parent && g < 6; g++) {
        const p = byId.get(n.parent)
        if (!p || p.kind === 'root') break
        out.push(p.name)
        n = p
      }
      return out
    }
    const res: Entree[] = ds.nodes
      .filter((n) => n.kind !== 'root')
      .map((n) => {
        const anc = ancetres(n.id)
        const d = n.detail
        const code = n.kind === 'programme' && d.code ? [`p${d.code}`, String(d.code)] : []
        const champs = [
          { poids: 3, texte: n.name },
          { poids: 4, texte: [d.sigle ?? '', ...code].join(' ') },
          { poids: 1, texte: anc.join(' ') },
          { poids: 1, texte: [d.categorie ?? '', d.statut ?? '', ...(d.tutelles ?? []).map((t) => t.tutelle)].join(' ') },
        ].map((c) => ({ ...c, mots: mots(c.texte) }))
        return {
          id: n.id, ministere: false, kind: n.kind, nom: n.name, champs, budget: n.budget ?? null,
          contexte: anc.join(' › '), couleur: colorOf(ds, n), taille: n.size,
        }
      })
    for (const m of ds.ministeres) {
      res.push({
        id: m.id, ministere: true, kind: 'ministere', nom: m.name,
        champs: [{ poids: 3, texte: m.name, mots: mots(m.name) }], budget: null,
        contexte: `${m.organismes.length} organisme${m.organismes.length > 1 ? 's' : ''} sous tutelle`, couleur: '#8b95ad', taille: 0,
      })
    }
    return res
  }, [ds])

  const resultats = useMemo(() => {
    const jetons = mots(q)
    if (jetons.length === 0) return { liste: [] as Entree[], jetons, total: 0 }
    const tous = index
      .filter((e) => (type === 'tous' || e.kind === type) && (!seulementDecouverts || e.ministere || revealed.has(e.id)))
      .map((e) => ({ e, s: scorer(e, jetons) }))
      .filter((x) => x.s > 0)
      .sort((a, b) => b.s - a.s || (b.e.budget ?? 0) - (a.e.budget ?? 0))
    return { liste: tous.slice(0, 30).map((x) => x.e), jetons, total: tous.length }
  }, [q, type, seulementDecouverts, index, revealed])

  // raccourcis : « / » ou Ctrl+K pour chercher, Échap pour fermer
  useEffect(() => {
    const k = (ev: KeyboardEvent) => {
      const dansChamp = ['INPUT', 'TEXTAREA'].includes((ev.target as HTMLElement)?.tagName)
      if ((ev.key === '/' && !dansChamp) || (ev.key.toLowerCase() === 'k' && (ev.ctrlKey || ev.metaKey))) {
        ev.preventDefault()
        if (document.pointerLockElement) document.exitPointerLock()
        champ.current?.focus()
        setOuvert(true)
      }
    }
    const clic = (ev: MouseEvent) => {
      if (boite.current && !boite.current.contains(ev.target as Node)) setOuvert(false)
    }
    window.addEventListener('keydown', k)
    window.addEventListener('mousedown', clic)
    return () => {
      window.removeEventListener('keydown', k)
      window.removeEventListener('mousedown', clic)
    }
  }, [])

  useEffect(() => setActif(0), [q, type, seulementDecouverts])

  const choisir = (e: Entree) => {
    setOuvert(false)
    champ.current?.blur()
    if (e.ministere) onPickMinistere(e.id)
    else onPickNode(e.id)
  }

  const onKey = (ev: React.KeyboardEvent) => {
    if (ev.key === 'ArrowDown') { ev.preventDefault(); setActif((a) => Math.min(a + 1, resultats.liste.length - 1)) }
    else if (ev.key === 'ArrowUp') { ev.preventDefault(); setActif((a) => Math.max(a - 1, 0)) }
    else if (ev.key === 'Enter' && resultats.liste[actif]) choisir(resultats.liste[actif])
    else if (ev.key === 'Escape') { setOuvert(false); champ.current?.blur() }
  }

  useEffect(() => {
    boite.current?.querySelector('.res.actif')?.scrollIntoView({ block: 'nearest' })
  }, [actif])

  return (
    <div className="recherche" ref={boite}>
      <div className="recherche-champ">
        <span aria-hidden>⌕</span>
        <input
          ref={champ}
          value={q}
          placeholder="Rechercher un opérateur, un programme, une mission…  ( / )"
          onChange={(e) => { setQ(e.target.value); setOuvert(true) }}
          onFocus={() => setOuvert(true)}
          onKeyDown={onKey}
          aria-label="Rechercher"
        />
        {q && <button className="vider" onClick={() => { setQ(''); champ.current?.focus() }} aria-label="Effacer">×</button>}
      </div>
      {ouvert && q.trim() && (
        <div className="recherche-liste">
          <div className="recherche-filtres">
            {TYPES.map((t) => (
              <button key={t.kind} className={type === t.kind ? 'on' : ''} onClick={() => setType(t.kind)}>{t.label}</button>
            ))}
            <label>
              <input type="checkbox" checked={seulementDecouverts} onChange={(e) => setSeulementDecouverts(e.target.checked)} /> découverts seulement
            </label>
          </div>
          {resultats.liste.length === 0 ? (
            <p className="muted small aucun">Aucun résultat pour « {q} ».</p>
          ) : (
            <>
              <ul>
                {resultats.liste.map((e, i) => (
                  <li key={e.id} className={`res ${i === actif ? 'actif' : ''}`} onMouseEnter={() => setActif(i)} onClick={() => choisir(e)}>
                    <i style={{ background: e.couleur }} />
                    <div>
                      <div className="res-nom">{surligner(e.nom, resultats.jetons)}</div>
                      <div className="res-ctx small muted">
                        {e.ministere ? 'Ministère' : KIND_LABEL[e.kind as Kind]}
                        {e.budget !== null && ` · ${fmtM(e.budget)}`}
                        {e.contexte && ` · ${e.contexte}`}
                      </div>
                    </div>
                    {!e.ministere && !revealed.has(e.id) && <span className="aDecouvrir">à découvrir</span>}
                  </li>
                ))}
              </ul>
              <p className="muted small pied">
                {resultats.total > resultats.liste.length ? `${resultats.liste.length} premiers résultats sur ${resultats.total}. ` : `${resultats.total} résultat${resultats.total > 1 ? 's' : ''}. `}
                Choisir un résultat non découvert révèle le chemin qui y mène.
              </p>
            </>
          )}
        </div>
      )}
    </div>
  )
}
