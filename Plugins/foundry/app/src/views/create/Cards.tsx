import { useReducer } from 'react'
import { Banner, Button, Card, Markdown, Spinner, Stack } from '@ink/react'
import { postEvent } from '../../api'
import { go } from '../../router'
import { store, type Chat, type Kind } from './types'

const DIM = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' } as const

const SIDES = [['build', 'Implementations'], ['review', 'Reviews'], ['app', 'The app']] as const

/** Nothing started yet: a button for each kind the plugin's registry can make, and those still to come. */
export function StartCard({ kinds, onStart }: { kinds: Kind[]; onStart: (starter: string) => void }) {
  const later = kinds.filter(k => !k.available)
  return (
    <Card title="What do you want to make or change?">
      <Stack gap={3} align="flex-start">
        {SIDES.map(([side, name]) => (
          <Stack key={side} gap={2}>
            <span style={DIM}>{name}</span>
            <Stack row gap={2} wrap>
              {kinds.filter(k => k.available && k.side === side).map(k => <Button key={k.id} title={'Writes ' + k.writes} onClick={() => onStart(k.starter)}>{k.title}</Button>)}
            </Stack>
          </Stack>
        ))}
        <span style={DIM}>Or describe it below and the chat works out which it is.</span>
        {later.length > 0 && <span style={DIM}>{later[0].note + ': ' + later.map(k => k.title).join(', ') + '.'}</span>}
      </Stack>
    </Card>
  )
}

export function ChoicesCard({ choices, onSay }: { choices: NonNullable<Chat['choices']>; onSay: (text: string) => void }) {
  return (
    <Card title={choices.question || undefined}>
      <Stack row gap={2} wrap>
        {choices.options.map(o => <Button key={o} onClick={() => onSay(o)}>{o}</Button>)}
      </Stack>
    </Card>
  )
}

export function ChecklistCard({ checklist, onDone }: { checklist: NonNullable<Chat['checklist']>; onDone: (names: string[]) => void }) {
  const [, redraw] = useReducer((n: number) => n + 1, 0)
  const names = checklist.options.map(o => o.label)
  const n = Object.keys(store.picked).filter(k => store.picked[k]).length
  return (
    <Card title={checklist.question || undefined}>
      <Stack gap={3}>
        <Stack gap={2}>
          {checklist.options.map(o => (
            <label key={o.label} style={{ display: 'flex', gap: 'var(--ink-space-3)', alignItems: 'baseline', flexWrap: 'wrap' }}>
              <input type="checkbox" style={{ accentColor: 'var(--ink-accent)' }} checked={!!store.picked[o.label]}
                onChange={e => { store.picked[o.label] = e.target.checked; redraw() }} />
              <strong>{o.label}</strong>
              {o.detail && <span style={DIM}>{o.detail}</span>}
            </label>
          ))}
        </Stack>
        <Stack row gap={2} align="center">
          <Button onClick={() => { names.forEach(l => { store.picked[l] = true }); redraw() }}>All</Button>
          <Button onClick={() => { store.picked = {}; redraw() }}>None</Button>
          <span style={{ flex: 1 }} />
          <Button variant="primary" onClick={() => onDone(names.filter(l => store.picked[l]))}>
            {n ? 'Done (' + n + ' picked)' : 'Done'}
          </Button>
        </Stack>
      </Stack>
    </Card>
  )
}

export function ProposalCard({ proposal, primary, onSave, onTalk }: {
  proposal: NonNullable<Chat['proposal']>
  primary: boolean
  onSave: () => void
  onTalk: () => void
}) {
  return (
    <Card title="Draft: ready to save">
      <Stack gap={3}>
        <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
          {proposal.lines.map((t, i) => (
            <li key={i} style={/^\s/.test(t) ? { paddingLeft: 'var(--ink-space-4)', ...DIM } : undefined}>
              <Markdown text={t.trim()} />
            </li>
          ))}
        </ul>
        <Stack row gap={2} align="center">
          <Button variant={primary ? 'primary' : 'secondary'} onClick={onSave}>Save</Button>
          <Button onClick={onTalk}>Keep talking</Button>
          <span style={{ flex: 1 }} />
          <Button onClick={() => { postEvent({ kind: 'close' }).catch(() => {}) }}>Cancel</Button>
        </Stack>
      </Stack>
    </Card>
  )
}

export function Thinking() {
  return (
    <Stack row gap={2} align="center">
      <Spinner label="Creator is thinking" />
      <span style={DIM}>Creator is thinking</span>
    </Stack>
  )
}

/** After a save or a cancel. */
export function Ended({ chat, onAnother }: { chat: Chat; onAnother: () => void }) {
  return (
    <Stack gap={3}>
      <Banner tone={chat.saved ? 'ok' : 'warn'}>{chat.saved ? (chat.savedText || 'Saved.') : 'Cancelled. Nothing was saved.'}</Banner>
      <Stack row gap={2}>
        <Button onClick={onAnother}>Make another</Button>
        {chat.saved && chat.see && (
          <Button onClick={() => (chat.see!.reload ? location.reload() : go(chat.see!.hash || '#/'))}>{chat.see.label}</Button>
        )}
      </Stack>
    </Stack>
  )
}
