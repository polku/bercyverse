import { useState } from 'react'
import type { Dataset, DNode } from './dataset'
import { Gl } from './Lexique'
import { sourceUrl } from './dataset'

interface Props {
  ds: Dataset
  byId: Map<string, DNode>
  revealed: Set<string>
  focus?: string
  onJump: (id: string) => void
  onClose: () => void
}

/**
 * Liste des ministères (tutelle) : hors carte. Sert de point d'entrée ou de retour pendant l'exploration.
 * Le brouillard est respecté : seuls les organismes déjà découverts sont nommés et cliquables.
 */
export default function Ministeres({ ds, byId, revealed, focus, onJump, onClose }: Props) {
  const [sel, setSel] = useState<string | undefined>(focus)
  const m = ds.ministeres.find((x) => x.id === sel)
  const seen = (id: string) => revealed.has(id)
  const nbVus = m ? m.organismes.filter((o) => seen(o.organisme)).length : 0

  return (
    <aside className="ministeres">
      <button className="close" onClick={onClose} aria-label="Fermer">×</button>
      {!m ? (
        <>
          <h2>Ministères</h2>
          <p className="muted small">
            Ministères de <Gl id="tutelle">tutelle</Gl>, ramenés à un domaine. Cette liste est annexe à la carte : elle
            aide à retrouver un point connu. Elle ne couvre que les organismes dont un document collecté cite la tutelle.
          </p>
          <ul className="rel">
            {ds.ministeres.map((x) => {
              const n = x.organismes.filter((o) => seen(o.organisme)).length
              return (
                <li key={x.id}>
                  <a onClick={() => setSel(x.id)}>{x.name}</a>
                  <small>
                    {n} découvert{n > 1 ? 's' : ''} sur {x.organismes.length}
                  </small>
                </li>
              )
            })}
          </ul>
        </>
      ) : (
        <>
          <a className="back" onClick={() => setSel(undefined)}>← Tous les ministères</a>
          <h2>{m.name}</h2>
          <p className="muted small">
            {nbVus} organisme{nbVus > 1 ? 's' : ''} découvert{nbVus > 1 ? 's' : ''} sur {m.organismes.length}. Les
            autres restent dans le brouillard jusqu’à leur découverte sur la carte.
          </p>
          <ul className="rel">
            {m.organismes.map((o) =>
              seen(o.organisme) ? (
                <li key={o.organisme}>
                  <a onClick={() => onJump(o.organisme)}>{byId.get(o.organisme)?.name ?? o.organisme}</a>{' '}
                  <a className="src" href={sourceUrl(ds, o.doc, o.page)} target="_blank" rel="noreferrer">p.{o.page}</a>
                  <small>écrit : « {o.tutelle} »</small>
                </li>
              ) : (
                <li key={o.organisme} className="muted">
                  ??? <small>organisme non découvert</small>
                </li>
              ),
            )}
          </ul>
        </>
      )}
    </aside>
  )
}
