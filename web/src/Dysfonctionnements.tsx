import { useMemo, useState } from 'react'
import { CONTROLE_LABEL, sourceUrl } from './dataset'
import type { Controle, Dataset, DNode } from './dataset'

interface Props {
  ds: Dataset
  byId: Map<string, DNode>
  revealed: Set<string>
  surligne: boolean
  onSurligne: (v: boolean) => void
  onJump: (id: string) => void
  onClose: () => void
}

const KINDS: Controle['kind'][] = ['dysfonctionnement', 'redondance', 'recommandation', 'alerte', 'constat']

/**
 * Constats des organes de contrôle (Cour des comptes, Sénat) : extraits mot pour mot, avec leur page.
 * Ce n'est pas un état de santé de l'administration : seuls les organismes ayant fait l'objet d'un rapport
 * figurent ici. Un organisme absent n'est pas « sans problème ».
 */
export default function Dysfonctionnements({ ds, byId, revealed, surligne, onSurligne, onJump, onClose }: Props) {
  const [onglet, setOnglet] = useState<'constats' | 'redondances'>('constats')
  const [kinds, setKinds] = useState<Set<Controle['kind']>>(new Set(KINDS))
  const [ministere, setMinistere] = useState('')
  const [q, setQ] = useState('')

  const ministeresDe = useMemo(() => {
    const m = new Map<string, Set<string>>()
    for (const mi of ds.ministeres) for (const o of mi.organismes) (m.get(o.organisme) ?? m.set(o.organisme, new Set()).get(o.organisme)!).add(mi.id)
    return m
  }, [ds])

  const lignes = useMemo(() => {
    const l: { n: DNode; c: Controle }[] = []
    for (const n of ds.nodes) for (const c of n.detail.controles ?? []) l.push({ n, c })
    return l
  }, [ds])
  const nbOrganismes = new Set(lignes.map((x) => x.n.id)).size

  const qn = q.trim().toLowerCase()
  const visibles = lignes.filter(
    ({ n, c }) =>
      kinds.has(c.kind) &&
      (!ministere || ministeresDe.get(n.id)?.has(ministere)) &&
      (!qn || n.name.toLowerCase().includes(qn) || c.summary.toLowerCase().includes(qn) || c.excerpt.toLowerCase().includes(qn)),
  )
  const parKind = (k: Controle['kind']) => lignes.filter((x) => x.c.kind === k).length
  const bascule = (k: Controle['kind']) =>
    setKinds((p) => {
      const n = new Set(p)
      if (n.has(k)) n.delete(k)
      else n.add(k)
      return n
    })
  const nom = (id: string) => byId.get(id)?.name ?? id
  const lien = (id: string) => (
    <a onClick={() => onJump(id)}>
      {nom(id)}
      {!revealed.has(id) && <small className="aDecouvrir"> à découvrir</small>}
    </a>
  )
  const reds = ds.redondances ?? []

  return (
    <aside className="ministeres dysf">
      <button className="close" onClick={onClose} aria-label="Fermer">×</button>
      <h2>Contrôles et constats</h2>
      <p className="muted small">
        {lignes.length} constats de la Cour des comptes et du Sénat sur {nbOrganismes} organismes, recopiés mot pour mot
        avec leur page. Cette liste n’est pas un état de santé de l’administration : elle ne couvre que les organismes
        ayant fait l’objet d’un rapport. Un organisme absent n’est pas « sans problème ».
      </p>
      <label className="surligne">
        <input type="checkbox" checked={surligne} onChange={(e) => onSurligne(e.target.checked)} /> Surligner ces organismes sur la carte
      </label>
      <div className="onglets">
        <button className={onglet === 'constats' ? 'actif' : ''} onClick={() => setOnglet('constats')}>Constats ({lignes.length})</button>
        <button className={onglet === 'redondances' ? 'actif' : ''} onClick={() => setOnglet('redondances')}>Paires qui se recoupent ({reds.length})</button>
      </div>

      {onglet === 'constats' ? (
        <>
          <div className="chips">
            {KINDS.map((k) => (
              <button key={k} className={kinds.has(k) ? 'actif' : ''} onClick={() => bascule(k)}
                title={k === 'redondance' ? 'Constats de redondance, comptés par organisme visé. Les paires d’organismes nommées ensemble par un rapport sont dans l’onglet « Paires qui se recoupent ».' : undefined}>
                {CONTROLE_LABEL[k]} {parKind(k)}
              </button>
            ))}
          </div>
          <select value={ministere} onChange={(e) => setMinistere(e.target.value)}>
            <option value="">Tous les ministères de tutelle</option>
            {ds.ministeres.map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>
          <input className="filtre" placeholder="Filtrer par mot ou organisme…" value={q} onChange={(e) => setQ(e.target.value)} />
          <p className="muted small">{visibles.length} constat{visibles.length > 1 ? 's' : ''} affiché{visibles.length > 1 ? 's' : ''}</p>
          <ul className="rel constats">
            {visibles.map(({ n, c }, i) => (
              <li key={i}>
                <span className={`kind k-${c.kind}`}>{CONTROLE_LABEL[c.kind]}</span> {lien(n.id)}
                <div>{c.summary}</div>
                <blockquote>« {c.excerpt} »</blockquote>
                <a className="src" href={sourceUrl(ds, c.doc, c.page)} target="_blank" rel="noreferrer">
                  {ds.documents[String(c.doc)]?.title ?? 'source'} · p.{c.page}
                </a>
                {ds.documents[String(c.doc)]?.date && <small className="muted"> {ds.documents[String(c.doc)].date}</small>}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <>
          <p className="muted small">
            Passages où un rapport indique que deux organismes se recoupent (même mission, doublon, chevauchement). Seuls
            les cas explicitement écrits dans un rapport sont listés : l’absence d’un cas ne prouve rien.
          </p>
          {reds.length === 0 && <p className="muted">Aucun cas trouvé dans les documents collectés.</p>}
          <ul className="rel constats">
            {reds.map((r, i) => (
              <li key={i}>
                <span className="kind k-redondance">Redondance</span>{' '}
                {r.organismes.map((id, j) => (
                  <span key={id}>{j > 0 && ' ↔ '}{lien(id)}</span>
                ))}
                <div>{r.summary}</div>
                <blockquote>« {r.excerpt} »</blockquote>
                <a className="src" href={sourceUrl(ds, r.doc, r.page)} target="_blank" rel="noreferrer">
                  {ds.documents[String(r.doc)]?.title ?? 'source'} · p.{r.page}
                </a>
              </li>
            ))}
          </ul>
        </>
      )}
    </aside>
  )
}
