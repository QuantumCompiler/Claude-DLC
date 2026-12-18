import { useEffect, useState, type ReactNode } from 'react'
import { Badge, Banner, Button, Card, Mono, SearchBar, Select, Stack } from '@ink/react'
import { api } from '../../api'
import { qwords, useSessionState } from '../../lib'
import { go } from '../../router'
import { Starter } from '../home/Starter'
import { SideSwitch } from '../SideSwitch'
import type { StarterAnswer } from '../home/types'
import { StoreChip } from './Chip'
import { kindHeading, kindNoun, StoreAt, storeAge } from './meta'
import { DIM, RULE } from './parts'
import type { StoreItem, StoreList } from './types'

const STATES: [string, string][] = [
  ['any', 'Any state'], ['installed', 'Installed'], ['available', 'Not installed'],
  ['update', 'Has an update'], ['edited', 'Edited by you'], ['shadowed', 'Shadowed by yours'],
]

const inState = (i: StoreItem, st: string): boolean => st === 'any' || (st === 'installed' ? !!i.installed : i.state === st)

function Row({ it, first }: { it: StoreItem; first: boolean }) {
  const lead = [it.summary, it.kind === 'routine' && it.requires && it.requires.length ? it.requires.length + ' skills' : ''].filter(Boolean).join(' · ')
  return (
    <a href={'#/store/' + it.kind + '/' + encodeURIComponent(it.name)}
      style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 'var(--ink-space-3)', padding: 'var(--ink-space-3) var(--ink-space-4)', color: 'inherit', textDecoration: 'none', ...(first ? {} : RULE) }}>
      <span style={{ display: 'flex', flexDirection: 'column', gap: 'var(--ink-space-1)', minWidth: 0 }}>
        <span>
          <Mono>{it.name}</Mono>
          {it.title && it.title !== it.name && <span style={{ color: 'var(--ink-text-dim)' }}>{' ' + it.title}</span>}
        </span>
        <span style={DIM}>
          {lead}{lead && ' · '}{it.author ? 'by ' + it.author + ' · ' : ''}<Mono>{it.version || ''}</Mono>
        </span>
      </span>
      <span style={{ display: 'inline-flex', gap: 'var(--ink-space-2)', flexShrink: 0 }}>
        {it.too_new && <Badge>needs <Mono>{it.min_plugin}</Mono></Badge>}
        {it.gone && <Badge>no longer in the store</Badge>}
        <StoreChip item={it} />
      </span>
    </a>
  )
}

/** The Store: the starter banner, a search, and every review skill and routine with its state. */
export function StoreListView() {
  const [starter, setStarter] = useState<StarterAnswer | null>(null)
  const [d, setD] = useState<StoreList | null>(null)
  const [error, setError] = useState('')
  const [q, setQ] = useSessionState('cr-q-store')
  const [kind, setKind] = useSessionState('cr-store-kind', 'skill')
  const [state, setState] = useSessionState('cr-store-state', 'any')
  const [side, setSide] = useSessionState('cr-store-side', 'review')

  useEffect(() => {
    let current = true
    api<StarterAnswer>('api/starter').then(x => { if (current && x.needed) setStarter(x) }).catch(() => {})
    api<StoreList>('api/store').then(x => { if (current) setD(x) }).catch((e: Error) => { if (current) setError('Could not read the store: ' + e.message) })
    return () => { current = false }
  }, [])

  let content: ReactNode
  if (error) content = <Banner tone="bad">{error}</Banner>
  else if (!d) content = <Card><span style={DIM}>Reading the store…</span></Card>
  else {
    const ups = d.items.filter(i => i.state === 'update')
    const ofKind = d.items.filter(i => i.kind === kind)
    const ws = qwords(q)
    const rows = ofKind.filter(i => {
      if (!inState(i, state)) return false
      const hay = [i.name, i.title, i.summary, i.author, (i.requires || []).join(' ')].join(' ').toLowerCase()
      return ws.every(w => hay.indexOf(w) >= 0)
    })
    const empty = ws.length ? 'Nothing in the store matches “' + q.trim() + '”' + (state !== 'any' ? ' in this state.' : '.')
      : !ofKind.length ? (d.commit ? 'No ' + kindNoun(kind) + 's in the store yet.' : 'Nothing to show.')
      : 'No ' + kindNoun(kind) + ' is in this state.'
    content = (
      <>
        {d.offline && (
          <Banner tone="bad">
            {d.commit
              ? 'Couldn’t reach the store: ' + d.error + '. Showing the list from ' + storeAge(d.fetched_at) + '; installing and updating are off until it can be reached.'
              : 'Couldn’t reach the store: ' + d.error + '.'}
          </Banner>
        )}
        {ups.length > 0 && !d.offline && (
          <Banner tone="info">
            {ups.length + ' installed item' + (ups.length === 1 ? ' has' : 's have') + ' a newer version: '}
            {ups.map((u, i) => (
              <span key={u.kind + '/' + u.name}>
                {i > 0 && ', '}
                <a href={'#/store/' + u.kind + '/' + encodeURIComponent(u.name)}><Mono>{u.kind + '/' + u.name}</Mono></a>
              </span>
            ))}
            . Open one to see what changed.
          </Banner>
        )}
        <Stack row align="center" gap={3} wrap style={{ justifyContent: 'space-between' }}>
          <h2>{kindHeading(kind)}</h2>
          <Stack row gap={2} wrap>
            <Select aria-label="Kind" value={kind} onChange={e => setKind(e.target.value)}
              options={d.kinds.map(k => ({ value: k, label: kindHeading(k) + ' (' + d.items.filter(i => i.kind === k).length + ')' }))} />
            <Select aria-label="State" value={state} onChange={e => setState(e.target.value)}
              options={STATES.map(([v, l]) => ({ value: v, label: l + ' (' + ofKind.filter(i => inState(i, v)).length + ')' }))} />
          </Stack>
        </Stack>
        <Card flush>
          {rows.length
            ? rows.map((it, i) => <Row key={it.kind + '/' + it.name} it={it} first={i === 0} />)
            : <div style={{ ...DIM, padding: 'var(--ink-space-4)' }}>{empty}</div>}
        </Card>
        {d.commit && (
          <p style={DIM}>
            From <StoreAt commit={d.commit} />, read {storeAge(d.fetched_at)}. Nothing installs without your OK: you read every file first, and each install is pinned to that commit and checked against its checksum.
          </p>
        )}
      </>
    )
  }

  if (side === 'build') {
    return (
      <Stack gap={4}>
        <h1>Store</h1>
        <SideSwitch side="build" onChange={setSide} />
        <Card>
          <Stack gap={3} align="flex-start">
            <span style={DIM}>The store holds no implementation routines or implementation skills yet. Make your own in Create; a project’s own are in its .claude/orchestra folder.</span>
            <Button onClick={() => go('#/implement/routines')}>See implementation routines & skills</Button>
          </Stack>
        </Card>
      </Stack>
    )
  }

  return (
    <Stack gap={4}>
      <h1>Store</h1>
      <SideSwitch side="review" onChange={setSide} />
      {starter && <Starter starter={starter} />}
      <SearchBar value={q} onChange={setQ} placeholder="Search review skills and routines by name, what it’s for, or author" />
      {content}
    </Stack>
  )
}
