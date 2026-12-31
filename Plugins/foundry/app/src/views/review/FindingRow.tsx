import { useEffect, useRef, useState } from 'react'
import { Icon, Mono, Segmented, Stack } from '@ink/react'
import { PHONE_RO } from '../../api'
import { callOf, DIM, flash, skillNames, type Save } from './shared'
import { ContextSection, EvidenceSection, FixSection } from './Sections'
import { Marks, TriagePanel } from './Triage'
import type { Finding, Review, Triage, TriageMap } from './types'

type Side = 'add' | 'ignore' | 'auto'

const TIPS: Record<Side, [string, string]> = {
  add: ['Add to the review, as valid.', 'In the review. Click to clear it.'],
  ignore: ['Ignore: not valid, kept out of the review.', 'Ignored (not valid). Click to clear it.'],
  auto: ['Auto: Claude decides at Generate report whether it goes in, and its spot, fix and comment.', 'Left to Claude. Click to clear it.'],
}
const LABELS: Record<Side, string> = { add: 'Add', ignore: 'Ignore', auto: 'Auto' }

const sideOf = (t: Triage): Side | null => (t.auto ? 'auto' : t.added ? 'add' : t.verdict === 'invalid' ? 'ignore' : null)

/** Add | Ignore | Auto, at the end of the title line: one side at a time, without opening the finding. Add puts it in
 *  the review as valid (as Add to the review does); Ignore marks it not valid and keeps it out; Auto leaves it
 *  to Claude, which decides at Generate report whether it goes in, and its spot, fix and comment. Clicking
 *  the side that is on clears it: not judged, not added. */
function AddToggle({ x, t, save }: { x: Finding; t: Triage; save: Save }) {
  const [busy, setBusy] = useState(false)
  const now = sideOf(t)
  const pick = (which: Side) => {
    const change = now === which ? (which === 'auto' ? { auto: false } : { added: false, verdict: null })
      : which === 'add' ? { added: true, verdict: 'valid' as const }
      : which === 'ignore' ? { added: false, verdict: 'invalid' as const } : { auto: true }
    setBusy(true)
    save(x.id, change).catch((e: Error) => alert(e.message)).finally(() => setBusy(false))
  }
  return (
    // Inside the summary: a click here must not open or close the finding.
    <span onClick={e => { e.preventDefault(); e.stopPropagation() }}>
      <Segmented label="Add, ignore or leave to Claude" value={now || ''} disabled={busy}
        options={(['add', 'ignore', 'auto'] as Side[]).map(k => ({ value: k, label: <span title={TIPS[k][now === k ? 1 : 0]}>{LABELS[k]}</span> }))}
        onChange={v => pick(v as Side)} />
    </span>
  )
}

const LEVEL_DOT = { critical: 'var(--ink-level-critical)', medium: 'var(--ink-level-medium)', low: 'var(--ink-level-low)' } as const

/** One finding: its title line and, opened, its evidence, context, fix and your call. */
export function FindingRow({ r, x, tri, save, auto }: { r: Review; x: Finding; tri: TriageMap; save: Save; auto: boolean }) {
  const t = callOf(tri, x.id)
  const locked = !t.custom
  const [open, setOpen] = useState(auto)
  const ref = useRef<HTMLDetailsElement>(null)
  // Opened from a link to this finding: scrolled to and marked.
  useEffect(() => {
    if (!auto) return
    const id = setTimeout(() => flash(ref.current), 30)
    return () => clearTimeout(id)
  }, [auto])
  const where = x.file + ':' + (x.start_line === x.end_line ? x.start_line : x.start_line + '-' + x.end_line)
  return (
    <details ref={ref} open={open} data-id={x.id || ''} onToggle={e => setOpen(e.currentTarget.open)}
      style={{ borderTop: 'var(--ink-border) solid var(--ink-line)', padding: 'var(--ink-space-3) 0', opacity: !t.added && t.verdict === 'invalid' ? 0.6 : undefined }}>
      <summary style={{ display: 'flex', alignItems: 'flex-start', gap: 'var(--ink-space-3)', cursor: 'pointer' }}>
        <span style={{ color: 'var(--ink-text-dim)', transform: open ? 'rotate(90deg)' : undefined, display: 'inline-flex' }}><Icon name="chevron" size={14} /></span>
        <span aria-hidden style={{ width: 'var(--ink-space-2)', height: 'var(--ink-space-2)', borderRadius: 'var(--ink-radius-pill)', background: LEVEL_DOT[x.level], marginTop: 'var(--ink-space-2)', flexShrink: 0 }} />
        <div style={{ flex: 1, minWidth: 0 }}>
          <Stack row gap={2} align="center" wrap>
            <strong>{x.title}</strong>
            <Marks t={t} />
            <span style={{ flex: 1 }} />
            {!PHONE_RO && <AddToggle x={x} t={t} save={save} />}
          </Stack>
          <div style={DIM}><Mono>{where}</Mono>{' · ' + skillNames(x) + (x.in_diff === false ? ' · outside the changed lines' : '')}</div>
        </div>
      </summary>
      <div style={{ paddingTop: 'var(--ink-space-3)' }}>
        <Stack gap={3}>
          {x.blurb && <p style={{ margin: 0 }}>{x.blurb}</p>}
          {!PHONE_RO && locked && (
            <div style={DIM}>
              {t.auto
                ? 'Auto: Claude decides when you generate the report whether this goes in, and its spot, whether the fix goes, and its comment.'
                : 'Claude picks the spot, whether the fix goes, and writes the comment when you generate the report. Your verdict and Add are still yours. '}
              {!t.auto && (
                <a href="#" onClick={e => { e.preventDefault(); save(x.id, { custom: true }).catch((err: Error) => alert(err.message)) }}>Decide them yourself</a>
              )}
            </div>
          )}
          <EvidenceSection r={r} x={x} t={t} locked={locked} save={save} />
          <ContextSection x={x} />
          {x.fix && <FixSection r={r} x={x} t={t} locked={locked} save={save} />}
          <TriagePanel r={r} x={x} t={t} locked={locked} save={save} />
        </Stack>
      </div>
    </details>
  )
}
