import { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { GLOSSAIRE, PAR_ID } from './glossary'

/** Ouvre le lexique, éventuellement sur un terme. */
export const LexiqueContext = createContext<(id?: string) => void>(() => {})

/** Terme du lexique : souligné en pointillés, infobulle au survol, clic = ouvre le lexique sur ce terme. */
export function Gl({ id, children }: { id: string; children: ReactNode }) {
  const open = useContext(LexiqueContext)
  const e = PAR_ID[id]
  if (!e) return <>{children}</>
  return (
    <abbr className="gl" title={e.court} onClick={() => open(id)}>
      {children}
    </abbr>
  )
}

export default function Lexique({ focus, onClose }: { focus?: string; onClose: () => void }) {
  const [q, setQ] = useState('')
  const refs = useRef<Record<string, HTMLElement | null>>({})
  const liste = useMemo(() => {
    const n = q.trim().toLowerCase()
    if (!n) return GLOSSAIRE
    return GLOSSAIRE.filter((e) => `${e.terme} ${e.court} ${e.detail ?? ''}`.toLowerCase().includes(n))
  }, [q])
  const [actif, setActif] = useState(focus)

  useEffect(() => {
    setActif(focus)
    if (focus) refs.current[focus]?.scrollIntoView({ block: 'start' })
  }, [focus])
  useEffect(() => {
    const k = (ev: KeyboardEvent) => ev.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose])

  return (
    <div className="lexique-fond" onClick={onClose}>
      <section className="lexique" onClick={(e) => e.stopPropagation()} aria-label="Lexique">
        <button className="close" onClick={onClose} aria-label="Fermer">×</button>
        <h2>Lexique</h2>
        <p className="muted small">
          Vocabulaire budgétaire. Ces définitions expliquent les mots ; les chiffres, eux, sont toujours sourcés
          dans les fiches.
        </p>
        <input
          type="search"
          placeholder="Chercher un terme…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          autoFocus={!focus}
        />
        <dl>
          {liste.map((e) => (
            <div key={e.id} ref={(el) => { refs.current[e.id] = el }} className={e.id === actif ? 'entree actif' : 'entree'}>
              <dt>{e.terme}</dt>
              <dd>
                {e.court}
                {e.detail && <span className="detail"> {e.detail}</span>}
                {e.voir && (
                  <small className="voir">
                    Voir aussi :{' '}
                    {e.voir.map((v, i) => (
                      <span key={v}>
                        {i > 0 && ', '}
                        <a onClick={() => { setQ(''); setActif(v); setTimeout(() => refs.current[v]?.scrollIntoView({ block: 'start' }), 0) }}>
                          {PAR_ID[v]?.terme.split(' — ')[0] ?? v}
                        </a>
                      </span>
                    ))}
                  </small>
                )}
              </dd>
            </div>
          ))}
          {liste.length === 0 && <p className="muted">Aucun terme ne correspond.</p>}
        </dl>
      </section>
    </div>
  )
}
