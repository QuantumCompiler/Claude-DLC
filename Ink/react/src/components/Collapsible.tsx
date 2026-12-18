import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import s from './Collapsible.module.css'

const PREFIX = 'ink:section:'

/** The remembered state of a section; null when nothing is kept or the storage fails. */
function remembered(key: string | undefined): boolean | null {
  if (!key) return null
  try {
    const v = window.localStorage.getItem(PREFIX + key)
    return v === 'open' ? true : v === 'closed' ? false : null
  } catch {
    return null
  }
}

function remember(key: string | undefined, open: boolean) {
  if (!key) return
  try {
    window.localStorage.setItem(PREFIX + key, open ? 'open' : 'closed')
  } catch {
    // a failing storage only means the choice is not kept
  }
}

/**
 * A `Section` whose title is a button that opens and closes it. With `storageKey` the choice is remembered per page
 * (`localStorage`, `ink:section:<storageKey>`, read once on mount). A closed section does not render its children.
 * `onOpenChange` is called once after mount with the starting state and after every change.
 */
export function CollapsibleSection({ title, aside, count, defaultOpen = true, storageKey, onOpenChange, children }: {
  title: ReactNode; aside?: ReactNode; count?: number; defaultOpen?: boolean; storageKey?: string
  onOpenChange?: (open: boolean) => void; children: ReactNode
}) {
  const [open, setOpen] = useState(() => remembered(storageKey) ?? defaultOpen)
  const id = useId()
  const onOpenChangeRef = useRef(onOpenChange)
  onOpenChangeRef.current = onOpenChange
  useEffect(() => {
    onOpenChangeRef.current?.(open)
  }, [open])
  const toggle = () => {
    remember(storageKey, !open)
    setOpen(!open)
  }
  return (
    <section className={s.section}>
      <div className={s.head}>
        <h2 className={s.heading}>
          <button type="button" className={s.toggle} aria-expanded={open} aria-controls={id} onClick={toggle}>
            <span className={s.chevron} aria-hidden="true">{open ? '▾' : '▸'}</span>
            <span>{title}</span>
            {count !== undefined && <span className={s.count}>{count}</span>}
          </button>
        </h2>
        {aside}
      </div>
      <div id={id} className={s.body}>{open ? children : null}</div>
    </section>
  )
}
