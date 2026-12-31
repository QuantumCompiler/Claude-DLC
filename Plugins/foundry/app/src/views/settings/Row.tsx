import { useEffect, useState } from 'react'
import { Badge, Button, Segmented, Select, Stack, TextField } from '@ink/react'
import { S_KEY_LABELS, S_LABELS, S_OPTIONS } from '../../settingsMeta'
import type { SettingRow } from './types'

/** A text field that commits on blur or Enter, trimmed. */
function TextControl({ label, value, maxLength, disabled, onCommit }: {
  label: string; value: string; maxLength?: number; disabled: boolean; onCommit: (text: string) => void
}) {
  const [draft, setDraft] = useState(value)
  useEffect(() => { setDraft(value) }, [value])
  const commit = () => {
    if (draft === value) return
    const text = draft.trim()
    setDraft(text)
    onCommit(text)
  }
  return (
    <TextField label={label} value={draft} placeholder="none" maxLength={maxLength} disabled={disabled}
      onChange={e => setDraft(e.target.value)} onBlur={commit}
      onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur() }} />
  )
}

/** One setting: its label and control, then what state it is in and, when set, a way back to the default. */
export function Row({ row, value, changed, resetting, disabled, readOnly, flash, onEdit, onReset }: {
  row: SettingRow
  value: string
  changed: boolean
  resetting: boolean
  disabled: boolean
  /** The value as text, with no control: a look-only phone. */
  readOnly?: boolean
  flash: boolean
  onEdit: (text: string) => void
  onReset: () => void
}) {
  const label = S_LABELS[row.key] || row.key
  let control
  if (readOnly) {
    const said = (row.labels || {})[value] || (S_KEY_LABELS[row.key] || {})[value] || S_OPTIONS[value] || value || 'none'
    control = (
      <Stack gap={1}>
        <span style={{ fontSize: 'var(--ink-text-s)', fontWeight: 'var(--ink-weight-strong)' }}>{label}</span>
        <span style={{ overflowWrap: 'anywhere' }}>{said}</span>
      </Stack>
    )
  } else if (row.kind === 'list' || row.kind === 'text') {
    control = <TextControl label={label} value={value} maxLength={row.kind === 'text' ? 200 : undefined} disabled={disabled} onCommit={onEdit} />
  } else {
    const opts = (row.options ?? []).slice()
    if (!opts.includes(value)) opts.unshift(value)
    const list = opts.map(o => ({ value: o, label: (row.labels || {})[o] || (S_KEY_LABELS[row.key] || {})[o] || S_OPTIONS[o] || o }))
    control = opts.length <= 3
      ? (
        <Stack gap={1}>
          <span style={{ fontSize: 'var(--ink-text-s)', fontWeight: 'var(--ink-weight-strong)' }}>{label}</span>
          <div><Segmented label={label} value={value} onChange={onEdit} options={list} disabled={disabled} /></div>
        </Stack>
      )
      : <Select label={label} value={value} onChange={e => onEdit(e.target.value)} options={list} disabled={disabled} />
  }
  return (
    <div data-key={row.key} style={{
      display: 'flex', flexDirection: 'column', gap: 'var(--ink-space-2)', padding: 'var(--ink-space-2)',
      borderRadius: 'var(--ink-radius-s)', background: flash ? 'var(--ink-accent-soft)' : undefined,
      transition: 'background var(--ink-motion-base) var(--ink-ease)',
    }}>
      {control}
      <Stack row gap={2} align="center">
        {resetting ? <Badge tone="warn">back to the default on save</Badge>
          : changed ? <Badge tone="accent">changed, not saved</Badge>
          : row.set ? <Badge tone="info">set in settings.toml</Badge>
          : <Badge>default</Badge>}
        {!readOnly && row.set && !resetting && <Button size="s" variant="quiet" disabled={disabled} onClick={onReset}>Reset to default</Button>}
      </Stack>
    </div>
  )
}
