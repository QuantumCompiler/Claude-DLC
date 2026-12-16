import type { ReactNode } from 'react'
import { Button, Panel, Stack } from '@ink/react'

/** The header of a selectable list: a checkbox for every row shown, and how many are selected. */
export function PickHead({ label, all, some, onToggle, children }: {
  label: string
  all: boolean
  some: boolean
  onToggle: (on: boolean) => void
  children: ReactNode
}) {
  return (
    <Stack row gap={3} align="center" style={{ padding: 'var(--ink-space-3) var(--ink-space-4)' }}>
      <input type="checkbox" style={{ accentColor: 'var(--ink-accent)' }} aria-label={label} checked={all}
        ref={el => { if (el) el.indeterminate = some && !all }} onChange={e => onToggle(e.target.checked)} />
      <span style={{ fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }}>{children}</span>
    </Stack>
  )
}

/** What can be done to the selected rows: open one, clear the selection, or delete them after a yes. */
export function SelectBar({ confirming, confirmText, openLabel, onOpen, deleteLabel, onAsk, onCancel, onConfirm, onClear }: {
  confirming: boolean
  confirmText: string
  openLabel?: string
  onOpen?: () => void
  deleteLabel: string
  onAsk: () => void
  onCancel: () => void
  onConfirm: () => void
  onClear: () => void
}) {
  if (confirming) {
    return (
      <Panel>
        <Stack row wrap gap={3} align="center">
          <span style={{ marginRight: 'auto' }}>{confirmText}</span>
          <Button size="s" onClick={onCancel}>Cancel</Button>
          <Button size="s" variant="danger" onClick={onConfirm}>Yes, delete</Button>
        </Stack>
      </Panel>
    )
  }
  return (
    <Panel>
      <Stack row wrap gap={2} align="center">
        {openLabel && onOpen && <Button size="s" onClick={onOpen}>{openLabel}</Button>}
        <span style={{ marginRight: 'auto' }} />
        <Button size="s" variant="quiet" onClick={onClear}>Clear selection</Button>
        <Button size="s" variant="danger" onClick={onAsk}>{deleteLabel}</Button>
      </Stack>
    </Panel>
  )
}

export const DELETE_WARNING = 'Their findings, reports and any kept clone are removed for good; posted comments stay on the PR/MR.'

/** The answer of a delete: a status line of the page, "Deleting…", then what was deleted or why nothing was. */
export interface DoneMsg { text: string; tone: 'info' | 'ok' | 'bad' }
