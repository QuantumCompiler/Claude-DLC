import { useEffect, useRef, useState } from 'react'
import { Badge, Button, Panel, Segmented, Stack, TextArea, type Tone } from '@ink/react'
import { PHONE_RO } from '../../api'
import { AttachField } from '../../components/AttachField'
import { CommentSettings } from './CommentSettings'
import { DIM, ERR, LABEL, SPACER, VERDICT_LABELS, type Save } from './shared'
import type { Finding, Review, Triage, TriageChange, Verdict } from './types'

const VERDICT_TONE: Record<Verdict, Tone> = { valid: 'ok', invalid: 'bad', unsure: 'warn' }

/** What the title line shows of your call: its verdict and whether it is in the review, or what Auto decided. */
export function Marks({ t }: { t: Triage }) {
  if (t.auto) {
    const dc = t.decided
    return (
      <span title={dc ? (dc.why || '') : 'Decided when you generate the report.'}>
        <Badge tone={dc ? (dc.add ? 'ok' : 'neutral') : 'info'}>{dc ? (dc.add ? 'Claude added it' : 'Claude left it out') : 'Claude decides'}</Badge>
      </span>
    )
  }
  return (
    <>
      {t.verdict && <Badge tone={VERDICT_TONE[t.verdict]}>{VERDICT_LABELS[t.verdict]}</Badge>}
      {t.added && <Badge tone="ok">in the review</Badge>}
    </>
  )
}

/** Your call on one finding: valid or not, a note for the author, and whether it goes in the review. */
export function TriagePanel({ r, x, t, locked, save }: { r: Review; x: Finding; t: Triage; locked: boolean; save: Save }) {
  const typed = t.write === 'typed'
  const [text, setText] = useState(t.note || '')
  const [noteState, setNoteState] = useState('')
  const [msg, setMsg] = useState('')

  const apply = (change: TriageChange) => {
    setMsg('')
    save(x.id, change).catch((e: Error) => setMsg(e.message))
  }

  // The note is saved 700 ms after typing stops, and when the box loses focus.
  const latest = useRef({ text, saved: t.note || '' })
  latest.current = { text, saved: t.note || '' }
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const saveNote = () => {
    clearTimeout(timer.current)
    if (latest.current.text === latest.current.saved) return
    setNoteState('Saving…')
    save(x.id, { note: latest.current.text }).then(() => setNoteState('Saved')).catch((e: Error) => setNoteState('Not saved: ' + e.message))
  }
  useEffect(() => () => clearTimeout(timer.current), [])

  const label = typed ? 'Your comment' : 'Context for Claude'
  // Look only: what you wrote is read; the title line already shows your verdict and whether it is in the review.
  if (PHONE_RO) {
    return t.note ? (
      <Panel>
        <Stack gap={2}>
          <div style={LABEL}>{label}</div>
          <div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{t.note}</div>
        </Stack>
      </Panel>
    ) : null
  }
  return (
    <Panel>
      <Stack gap={3}>
        <div style={LABEL}>Your call</div>
        <Stack row gap={3} align="center" wrap>
          <Segmented label="Do you agree with the reviewer?" value={t.verdict || ''}
            options={[{ value: 'valid', label: 'Valid' }, { value: 'invalid', label: 'Not valid' }, { value: 'unsure', label: 'Not sure' }]}
            onChange={v => {
              const next = v === t.verdict ? null : (v as Verdict)
              const change: TriageChange = { verdict: next }
              if (next === 'invalid' && t.added) change.added = false
              apply(change)
            }} />
          <span style={DIM}>{t.verdict ? 'Click again to clear.' : 'Do you agree with the reviewer?'}</span>
        </Stack>
        <CommentSettings r={r} x={x} t={t} locked={locked} save={save} setMsg={setMsg} />
        <Stack row gap={2} align="center">
          <div style={LABEL}>{label}</div>
          <span style={SPACER} />
          <span style={DIM}>{noteState}</span>
        </Stack>
        <TextArea rows={3} maxLength={4000} value={text} disabled={locked} aria-label={label}
          placeholder={typed
            ? 'Your comment, as it will be posted under the finding’s title.'
            : 'Context for Claude (optional): what the comment should include or stress, like “mention the March outage”.'}
          onChange={e => { setText(e.target.value); setNoteState(''); clearTimeout(timer.current); timer.current = setTimeout(saveNote, 700) }}
          onBlur={saveNote} />
        {!typed && (
          <AttachField items={(t.attach || []).map(a => ({ path: a.path, kind: a.kind }))} start={(r.meta && r.meta.repo && r.meta.repo.path) || ''}
            label="Attach a file or folder for Claude" locked={locked}
            onChange={items => {
              setNoteState('Saving…')
              save(x.id, { attach: items.map(a => a.path) }).then(() => setNoteState('Saved')).catch((e: Error) => setNoteState('Not saved: ' + e.message))
            }} />
        )}
        <Stack row gap={2} align="center" wrap>
          {t.added
            ? (
              <>
                <Badge tone="ok">✓ In the review</Badge>
                <Button onClick={() => apply({ added: false, verdict: null })}>Remove from the review</Button>
              </>
            )
            : (
              <Button disabled={t.verdict === 'invalid'} title={t.verdict === 'invalid' ? 'You marked this not valid.' : undefined}
                onClick={() => apply({ added: true, note: text, verdict: t.verdict || 'valid' })}>Add to the review</Button>
            )}
          {msg && <span style={ERR}>{msg}</span>}
        </Stack>
      </Stack>
    </Panel>
  )
}
