import { useEffect, useRef, useState } from 'react'
import { Button, Segmented, Stack, TextField } from '@ink/react'
import { CHECK } from '../routines/shared'
import { DIM, LABEL, type Save } from './shared'
import type { Finding, Review, Triage, TriageChange } from './types'

const ROW = { display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 'var(--ink-space-3)' } as const
const NAME = { ...DIM, minWidth: 'var(--ink-space-8)' } as const

/** The signature under Claude's comment: Settings' one by default, this comment's own, or none. */
function SignatureRow({ r, t, locked, patch }: { r: Review; t: Triage; locked: boolean; patch: (c: TriageChange) => void }) {
  const fallback = r.signature_default || ''
  const on = t.sign !== false
  const own = typeof t.signature === 'string'
  const shown = own ? (t.signature as string) : fallback
  const [val, setVal] = useState(shown)
  const dirty = useRef(false)
  useEffect(() => { setVal(shown); dirty.current = false }, [shown])
  const commit = () => {
    if (!dirty.current) return
    dirty.current = false
    const v = val.trim()
    patch({ signature: v === fallback ? null : v })
  }
  return (
    <div style={ROW}>
      <span style={NAME}>Generated signature</span>
      <input type="checkbox" style={CHECK} checked={on} disabled={locked} aria-label="Sign this comment"
        onChange={e => patch({ sign: e.target.checked })} />
      <TextField value={val} maxLength={200} placeholder="No signature" aria-label="Signature for this comment" disabled={locked || !on}
        onChange={e => { dirty.current = true; setVal(e.target.value) }} onBlur={commit}
        onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur() }} />
      <span style={DIM}>
        {!on ? 'off for this comment'
          : own ? <Button variant="quiet" size="s" disabled={locked} onClick={() => patch({ signature: null })}>Use the one in Settings</Button>
          : <a href="#/settings/signature">from Settings</a>}
      </span>
    </div>
  )
}

/** How the comment is made: Generated (a length, how human it sounds) or Typed. */
export function CommentSettings({ r, x, t, locked, save, setMsg }: {
  r: Review
  x: Finding
  t: Triage
  locked: boolean
  save: Save
  setMsg: (msg: string) => void
}) {
  const patch = (c: TriageChange) => { save(x.id, c).catch((e: Error) => setMsg(e.message)) }
  const [human, setHuman] = useState(t.human)
  const range = useRef<HTMLInputElement>(null)
  // The call is saved when the slider is let go, not at every step.
  useEffect(() => {
    const n = range.current
    if (!n) return
    const done = () => patch({ human: parseInt(n.value, 10) })
    n.addEventListener('change', done)
    return () => n.removeEventListener('change', done)
  })
  return (
    <Stack gap={2} style={locked ? { opacity: 0.6 } : undefined}>
      <div style={LABEL}>Comment for the author</div>
      <div style={ROW}>
        <Segmented label="How the comment is made" disabled={locked} value={t.write}
          options={[{ value: 'generated', label: 'Generated' }, { value: 'typed', label: 'Typed' }]}
          onChange={v => { if (v !== t.write) patch({ write: v as Triage['write'] }) }} />
        <span style={DIM}>{locked ? 'Claude writes it.' : t.write === 'typed' ? 'You write the comment below.' : 'Claude writes it when you generate the report; the box below guides it.'}</span>
      </div>
      {t.write === 'generated' && !locked && (
        <>
          <div style={ROW}>
            <span style={NAME}>Length</span>
            <Segmented label="Length of the comment" value={t.length}
              options={[{ value: 'concise', label: 'Concise' }, { value: 'standard', label: 'Standard' }, { value: 'verbose', label: 'Verbose' }]}
              onChange={v => patch({ length: v as Triage['length'] })} />
          </div>
          <div style={ROW}>
            <span style={NAME}>Sounds human</span>
            <span style={ROW}>
              <span style={DIM}>machine-like</span>
              <input ref={range} type="range" min={0} max={100} step={1} value={human} style={{ accentColor: 'var(--ink-accent)' }}
                aria-label="How human the comment sounds, 0 to 100" onChange={e => setHuman(parseInt(e.target.value, 10))} />
              <span style={DIM}>human</span>
            </span>
            <span>{human}</span>
          </div>
        </>
      )}
      {(t.write === 'generated' || locked) && <SignatureRow r={r} t={t} locked={locked} patch={patch} />}
    </Stack>
  )
}
