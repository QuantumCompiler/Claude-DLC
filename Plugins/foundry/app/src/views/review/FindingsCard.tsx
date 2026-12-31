import { useEffect, useState } from 'react'
import { Card, Stack } from '@ink/react'
import { apiPost, PHONE_RO } from '../../api'
import { LEVELS } from '../../lib'
import { FindingRow } from './FindingRow'
import { DroppedFold } from './PlanCard'
import { DIM, flash, hidden, type Save } from './shared'
import type { Review, TriageMap } from './types'

/** A level's count, as a button that shows or hides that level's findings. */
function LevelChip({ level, label, n, off, onClick }: { level: 'critical' | 'medium' | 'low'; label: string; n: number; off: boolean; onClick: () => void }) {
  return (
    <button type="button" aria-pressed={!off} title={off ? 'Show ' + label : 'Hide ' + label} onClick={onClick}
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 'var(--ink-space-2)', cursor: 'pointer', font: 'inherit',
        fontSize: 'var(--ink-text-s)', padding: 'var(--ink-space-1) var(--ink-space-3)', borderRadius: 'var(--ink-radius-pill)',
        border: 'var(--ink-border) solid var(--ink-level-' + level + ')', background: 'var(--ink-level-' + level + '-soft)',
        color: 'var(--ink-level-' + level + ')', opacity: off ? 0.5 : undefined,
      }}>
      <span aria-hidden style={{ width: 'var(--ink-space-2)', height: 'var(--ink-space-2)', borderRadius: 'var(--ink-radius-pill)', background: 'var(--ink-level-' + level + ')' }} />
      {n + ' ' + label}
    </button>
  )
}

/** The findings, with the level filters, the tally, every finding's controls and the dropped fold. `onChange` is told
 *  each time a call is saved; `findingId` is the finding a link opened; `onShown` is told once it has been drawn. */
export function FindingsCard({ r, findingId, onChange, onShown }: { r: Review; findingId?: string; onChange?: () => void; onShown?: () => void }) {
  const [tri, setTri] = useState<TriageMap>(r.triage || {})
  const [, setTick] = useState(0)
  useEffect(() => { if (findingId && onShown) onShown() }, [])  // eslint-disable-line react-hooks/exhaustive-deps

  const save: Save = (id, change) =>
    apiPost<{ triage: TriageMap }>('api/triage', { id: r.run_id, finding: id, ...change }).then(d => {
      r.triage = d.triage
      setTri(d.triage)
      if (onChange) onChange()
      return d.triage[id]
    })

  const ids = r.findings.map(x => x.id)
  const added = ids.filter(id => tri[id] && tri[id].added).length
  const judged = ids.filter(id => tri[id] && tri[id].verdict).length
  const shown = r.findings.filter(x => !hidden[x.level])

  const filters = (
    <Stack row gap={2} wrap role="group" aria-label="Show levels">
      {LEVELS.map(([level, label]) => (
        <LevelChip key={level} level={level} label={label} n={(r.counts || {})[level] || 0} off={!!hidden[level]}
          onClick={() => { hidden[level] = !hidden[level]; setTick(n => n + 1) }} />
      ))}
    </Stack>
  )
  return (
    <Card title="Findings" aside={filters}>
      <Stack gap={3}>
        {ids.length > 0 && (
          <div style={DIM}>
            {judged + ' of ' + ids.length + ' judged · ' + added + ' added to the report. '}
            {!PHONE_RO && <a href="#" onClick={e => { e.preventDefault(); const n = document.getElementById('finish-card'); if (n) { n.scrollIntoView({ behavior: 'smooth', block: 'start' }); flash(n) } }}>Generate report ↓</a>}
          </div>
        )}
        {!shown.length && <span style={DIM}>{r.findings.length ? 'Every level is hidden.' : r.unread?.length ? 'No findings in the files read.' : 'No findings. Nice.'}</span>}
        <div>
          {shown.map(x => <FindingRow key={x.id} r={r} x={x} tri={tri} save={save} auto={!!findingId && x.id === findingId} />)}
        </div>
        {r.rejected && r.rejected.length > 0 && <DroppedFold rejected={r.rejected} />}
      </Stack>
    </Card>
  )
}
