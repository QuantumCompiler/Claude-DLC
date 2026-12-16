import { useState, type CSSProperties, type ReactNode } from 'react'
import { Banner, Button, Stack } from '@ink/react'
import { go } from '../../router'
import type { SaveAnswer } from './types'

export const DIM: CSSProperties = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }
export const RULE: CSSProperties = { borderTop: 'var(--ink-border) solid var(--ink-line)' }
export const CHECK: CSSProperties = { accentColor: 'var(--ink-accent)' }

/** Shows the view again from the start, as the old page's show() did. */
export function show(): void { go(location.hash) }

/** The one-time message the last action left for this page (read once, then gone). */
export function useFlash(): string {
  const [flash] = useState(() => {
    const f = sessionStorage.getItem('cr-flash')
    if (f) sessionStorage.removeItem('cr-flash')
    return f || ''
  })
  return flash
}

/** The link back to the list, and the flash banner. */
export function Back() {
  const flash = useFlash()
  return (
    <Stack gap={2}>
      <div><a href="#/reviews/routines">← Routines &amp; Skills</a></div>
      {flash && <Banner tone="ok">{flash}</Banner>}
    </Stack>
  )
}

/** A name keeps to letters, digits and dashes as it is typed. */
export const cleanName = (v: string): string => v.replace(/[^A-Za-z0-9-]/g, '-')

/** After a save: a rename says so and opens the new name; otherwise the page shows again, saved. */
export function afterSave(kind: 'skill' | 'routine', name: string, d: SaveAnswer): void {
  if (d.renamed || (d.name && d.name !== name)) {
    sessionStorage.setItem('cr-flash', 'Renamed ' + name + ' to ' + d.name
      + (d.routines_updated && d.routines_updated.length ? '; ' + d.routines_updated.join(', ') + (d.routines_updated.length === 1 ? ' runs' : ' run') + ' it under the new name' : '')
      + (d.settings_updated && d.settings_updated.indexOf('routine') >= 0 ? '; it is still the default routine' : '') + '.')
    go('#/reviews/routines/' + kind + '/' + encodeURIComponent(d.name || name))
  } else {
    sessionStorage.setItem('cr-flash', 'Saved ' + name + '.')
    show()
  }
}

/** Save and Cancel under an editor. Saving says it is checking; a refusal is shown under the buttons. */
export function EditorFoot({ onSave, onCancel }: { onSave: () => Promise<void>; onCancel: () => void }) {
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<ReactNode>('')
  const [bad, setBad] = useState(false)
  const save = () => {
    setBusy(true); setBad(false); setMsg('Checking…')
    onSave().catch((e: Error) => { setBusy(false); setBad(true); setMsg('Not saved: ' + e.message) })
  }
  return (
    <Stack gap={2}>
      <Stack row gap={2} align="center" wrap>
        <Button variant="primary" disabled={busy} busy={busy} onClick={save}>Save</Button>
        <Button onClick={onCancel}>Cancel</Button>
      </Stack>
      {msg && (bad ? <Banner tone="bad">{msg}</Banner> : <span style={DIM}>{msg}</span>)}
    </Stack>
  )
}
