import { Fragment, type CSSProperties, type ReactNode } from 'react'
import { Banner } from '@ink/react'

export const DIM: CSSProperties = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }
export const RULE: CSSProperties = { borderTop: 'var(--ink-border) solid var(--ink-line)' }

/** Items with " · " between them; the empty ones are left out. */
export function Dots({ items }: { items: ReactNode[] }) {
  const shown = items.filter(Boolean)
  return <>{shown.map((x, i) => <Fragment key={i}>{i > 0 && ' · '}{x}</Fragment>)}</>
}

/** Labelled rows: a dim label, then its value. */
export function Rows({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'max-content 1fr', columnGap: 'var(--ink-space-4)', rowGap: 'var(--ink-space-2)' }}>
      {rows.map(([k, v]) => (
        <Fragment key={k}>
          <div style={DIM}>{k}</div>
          <div style={{ overflowWrap: 'anywhere' }}>{v}</div>
        </Fragment>
      ))}
    </div>
  )
}

/** A checkbox with its label beside it. */
export function Check({ checked, onChange, children }: { checked: boolean; onChange: (on: boolean) => void; children: ReactNode }) {
  return (
    <label style={{ display: 'flex', alignItems: 'flex-start', gap: 'var(--ink-space-2)' }}>
      <input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} style={{ accentColor: 'var(--ink-accent)' }} />
      <span>{children}</span>
    </label>
  )
}

/** The status line under the buttons: working, a refusal, or done. */
export interface Msg { text: string; tone: 'work' | 'bad' | 'ok' }

export function Status({ msg }: { msg: Msg | null }) {
  if (!msg) return null
  if (msg.tone === 'work') return <span style={DIM} role="status">{msg.text}</span>
  return <Banner tone={msg.tone}>{msg.text}</Banner>
}
