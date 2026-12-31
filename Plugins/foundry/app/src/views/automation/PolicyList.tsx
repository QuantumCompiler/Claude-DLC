import { Badge, Banner, Button, Card, EmptyState, Mono, Panel, Stack } from '@ink/react'
import { PHONE_RO } from '../../api'
import { Note } from './controls'
import { summaryBits } from './meta'
import type { AutoState, Policy } from './types'

type Listed = AutoState['policies'][number]
export type Confirming = null | 'on' | 'delete'

const check = { accentColor: 'var(--ink-accent)' } as const
const rule = { borderTop: 'var(--ink-border) solid var(--ink-line)' } as const

/** What can be done to the selected policies: switch them on or off, or delete them. Switching on one that
 *  posts as you, and deleting, ask first. */
function PoliciesBar({ picked, confirming, setConfirming, clear, edit, act }: {
  picked: Listed[]
  confirming: Confirming
  setConfirming: (c: Confirming) => void
  clear: () => void
  edit: (p: Listed) => void
  act: (payload: object, text: string) => void
}) {
  const names = picked.map(p => p.name)
  const them = picked.length === 1 ? (picked[0].title || picked[0].name) : picked.length + ' policies'
  const posting = picked.filter(p => p.mode === 'post' && !p.on)

  if (confirming) {
    return (
      <Panel>
        <Stack row wrap gap={3} align="center">
          <span style={{ marginRight: 'auto' }}>
            {confirming === 'delete'
              ? 'Delete ' + them + '? ' + (picked.length === 1 ? 'Its' : 'Their') + ' log stays.'
              : 'Switch on ' + them + '? ' + posting.map(p => p.title || p.name).join(', ')
                + (posting.length === 1 ? ' posts' : ' post') + ' reviews as you, without asking each time.'}
          </span>
          <Button size="s" onClick={() => setConfirming(null)}>Cancel</Button>
          {confirming === 'delete'
            ? <Button size="s" variant="danger" onClick={() => act({ do: 'delete-many', names }, 'Deleted ' + them + '.')}>Yes, delete</Button>
            : <Button size="s" variant="primary" onClick={() => act({ do: 'switch-on', names }, 'Switched on ' + them + '.')}>Yes, switch on</Button>}
        </Stack>
      </Panel>
    )
  }
  return (
    <Panel>
      <Stack row wrap gap={2} align="center">
        <Button size="s" onClick={() => {
          if (posting.length) setConfirming('on')
          else act({ do: 'switch-on', names }, 'Switched on ' + them + '.')
        }}>Switch on</Button>
        <Button size="s" onClick={() => act({ do: 'switch-off', names }, 'Switched off ' + them + '.')}>Switch off</Button>
        {picked.length === 1 && !picked[0].problems.length && <Button size="s" onClick={() => edit(picked[0])}>Edit</Button>}
        <span style={{ marginRight: 'auto' }} />
        <Button size="s" variant="quiet" onClick={clear}>Clear selection</Button>
        <Button size="s" variant="danger" onClick={() => setConfirming('delete')}>{'Delete ' + them}</Button>
      </Stack>
    </Panel>
  )
}

/** The policies, each with what it does, its state and a way to switch it; select some to act on several. */
export function PolicyList({ d, msg, okMsg, pick, setPick, confirming, setConfirming, onNew, onOpen, onToggle, act }: {
  d: AutoState
  msg: string | null
  okMsg: string | null
  pick: Record<string, boolean>
  setPick: (p: Record<string, boolean>) => void
  confirming: Confirming
  setConfirming: (c: Confirming) => void
  onNew: () => void
  onOpen: (p: Policy) => void
  onToggle: (p: Policy) => void
  act: (payload: object, text: string) => void
}) {
  const names = d.policies.map(p => p.name)
  const picked = d.policies.filter(p => pick[p.name])
  const on = d.policies.filter(p => p.on).length
  const some = picked.length > 0 && picked.length < names.length

  return (
    <Card title="Policies" aside={
      <Stack row gap={3} align="center" wrap>
        <Note>{'Today ' + d.started_today + ' of ' + d.daily_limit + ' started' + (d.running ? ' · one running now' : '')}</Note>
        {!PHONE_RO && <Button variant={confirming === 'on' ? 'secondary' : 'primary'} size="s" onClick={onNew}>New policy</Button>}
      </Stack>
    }>
      <Stack gap={3}>
        {msg && <Banner tone="bad">{msg}</Banner>}
        {okMsg && <Banner tone="ok">{okMsg}</Banner>}
        {!d.policies.length && <EmptyState title="No policies yet. Without one, nothing is reviewed or posted automatically." />}
        {!PHONE_RO && names.length > 0 && (
          <Stack row gap={3} align="center">
            <input type="checkbox" aria-label="Select every policy" style={check}
              checked={picked.length > 0 && picked.length === names.length}
              ref={el => { if (el) el.indeterminate = some }}
              onChange={e => { setPick(e.target.checked ? Object.fromEntries(names.map(n => [n, true])) : {}); setConfirming(null) }} />
            <Note>{picked.length ? picked.length + ' of ' + names.length + ' selected'
              : names.length + (names.length === 1 ? ' policy' : ' policies') + ', ' + on + ' on · select some to act on them'}</Note>
          </Stack>
        )}
        {picked.length > 0 && (
          <PoliciesBar picked={picked} confirming={confirming} setConfirming={setConfirming}
            clear={() => { setPick({}); setConfirming(null) }}
            edit={p => { setPick({}); onOpen(p) }} act={act} />
        )}
        {d.policies.map(p => (
          <Stack key={p.name} row gap={3} align="center" style={{ ...rule, paddingTop: 'var(--ink-space-3)' }}>
            {!PHONE_RO && <input type="checkbox" aria-label={'Select ' + (p.title || p.name)} style={check} checked={!!pick[p.name]}
              onChange={e => {
                const next = { ...pick }
                if (e.target.checked) next[p.name] = true
                else delete next[p.name]
                setPick(next)
                setConfirming(null)
              }} />}
            <div style={{ flex: 1, minWidth: 0 }}>
              {PHONE_RO ? <strong>{p.title || p.name}{p.title && <> <Mono>{p.name}</Mono></>}</strong> : (
                <a href="#/reviews/automation" style={{ fontWeight: 'var(--ink-weight-strong)' }}
                  onClick={e => { e.preventDefault(); if (!p.problems.length) onOpen(p) }}>
                  {p.title || p.name}
                  {p.title && <> <Mono>{p.name}</Mono></>}
                </a>
              )}
              <div style={{ fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }}>
                {p.problems.length ? 'Can’t be used: ' + p.problems.join('; ') : summaryBits(p).map((b, i) => (
                  <span key={i}>
                    {i > 0 && ' · '}
                    {b.map((s, j) => (typeof s === 'string' ? <span key={j}>{s}</span> : <Mono key={j}>{s.mono}</Mono>))}
                  </span>
                ))}
              </div>
            </div>
            {!p.problems.length && (
              <Stack row gap={2} align="center" wrap>
                <Badge tone={p.mode === 'post' ? 'warn' : 'neutral'}>{p.mode === 'post' ? 'posts as you' : 'draft'}</Badge>
                <Badge tone={p.on ? 'ok' : 'neutral'}>{p.on ? 'On' : 'Off'}</Badge>
                {!PHONE_RO && <Button size="s" onClick={() => onToggle(p)}>{p.on ? 'Switch off' : 'Switch on'}</Button>}
              </Stack>
            )}
          </Stack>
        ))}
      </Stack>
    </Card>
  )
}
