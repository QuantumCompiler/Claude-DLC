import { withProject } from '../../project'
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { Badge, Banner, Card, LevelBadge, SearchBar } from '@ink/react'
import { api, PHONE_RO, postEvent } from '../../api'
import { matches, qwords, STATUS, useSessionState } from '../../lib'
import { go } from '../../router'
import { S_GROUPS, S_KEY_LABELS, S_KEY_OPTIONS, S_LABELS, S_OPTIONS } from '../../settingsMeta'
import type { SearchAnswer, SearchResult } from './types'

interface Page { title: string; href: string; words: string; chat?: string }

const PAGES: Page[] = [
  { title: 'Home', href: '#/', words: 'home start running latest overview' },
  { title: 'Reviews', href: '#/reviews', words: 'reviews archive history past running findings reports' },
  { title: 'New Review', href: '#/reviews/new', words: 'new review start run self peer pr mr branch repository repo folder local copy' },
  { title: 'Automation', href: '#/reviews/automation', words: 'automation automatic auto review policy policies post approve schedule background daily limit' },
  { title: 'New automatic review policy', href: '#/reviews/automation', words: 'new automatic review policy set up auto automation' },
  { title: 'Review routines & skills', href: '#/reviews/routines', words: 'review routines skills review skills' },
  { title: 'New review routine', href: '#/reviews/routines/new', words: 'create new review routine' },
  { title: 'New review skill', href: '#/create', words: 'create new skill review skill', chat: 'a new review skill' },
  { title: 'New implementation', href: '#/implement/new', words: 'build start new issue ticket change' },
  { title: 'Implementation runs', href: '#/implement', words: 'builds ports runs engine' },
  { title: 'Implementation routines & skills', href: '#/implement/routines', words: 'implementation routines implementation skills rules files' },
  { title: 'New implementation routine', href: '#/create', words: 'create new implementation routine', chat: 'a new implementation routine' },
  { title: 'Create', href: '#/create', words: 'create chat make' },
  { title: 'Store', href: '#/store', words: 'store install share shared download update community marketplace' },
  { title: 'Settings', href: '#/settings', words: 'settings preferences defaults options config' },
]

interface SettingItem { kind: 'setting'; title: string; detail: string; href: string; hay: string }

function settingItems(): SettingItem[] {
  const out: SettingItem[] = []
  for (const g of S_GROUPS) {
    for (const k of g.keys) {
      const opts = (S_KEY_OPTIONS[k] || []).map(o => (S_KEY_LABELS[k] && S_KEY_LABELS[k][o]) || S_OPTIONS[o] || o).join(' ')
      out.push({
        kind: 'setting', title: S_LABELS[k] || k, detail: g.title + ' · ' + g.note, href: '#/settings/' + k,
        hay: [S_LABELS[k], k, g.title, g.note, opts].join(' '),
      })
    }
  }
  out.push({ kind: 'setting', title: 'Default review routine', detail: 'Review routines & skills · what a bare /foundry:run self and New Review start with', href: '#/reviews/routines', hay: 'default routine defaults' })
  return out
}

const KIND_LABELS: Record<string, string> = { page: 'Pages', setting: 'Settings', review: 'Reviews', finding: 'Findings', routine: 'Review routines', skill: 'Review skills' }
const KIND_ORDER = ['page', 'review', 'finding', 'routine', 'skill', 'setting']

/** The pages that only make things: in look-only mode on the phone they are not offered. */
const MAKING = ['#/create', '#/reviews/new', '#/reviews/routines/new']
const offered = (r: { title: string; href: string; chat?: string }) =>
  !(PHONE_RO && (MAKING.includes(r.href) || r.chat || r.title === 'New automatic review policy'))

interface Found { items: SearchResult[]; more: number }

function limit(kind: string): number {
  return kind === 'finding' || kind === 'review' ? 8 : 6
}

function Result({ r, selected, innerRef, onOpen }: {
  r: SearchResult
  selected: boolean
  innerRef: (el: HTMLAnchorElement | null) => void
  onOpen: () => void
}) {
  return (
    <a href={r.href} ref={innerRef} aria-selected={selected} onClick={e => { if (r.chat) { e.preventDefault(); onOpen() } }}
      style={{
        display: 'block', color: 'inherit', textDecoration: 'none', padding: 'var(--ink-space-2) var(--ink-space-3)',
        borderRadius: 'var(--ink-radius-s)', background: selected ? 'var(--ink-surface-hover)' : undefined,
      }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--ink-space-2)' }}>
        {r.kind === 'finding' && r.level && <LevelBadge level={r.level} />}
        <span style={{ fontWeight: 'var(--ink-weight-strong)' }}>{r.title}</span>
        {r.kind === 'review' && r.status && r.status !== 'done' && <Badge>{STATUS[r.status] || r.status}</Badge>}
      </div>
      {r.detail && <div style={{ color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' }}>{r.detail}</div>}
      {r.snippet && <div style={{ color: 'var(--ink-text-faint)', fontSize: 'var(--ink-text-s)' }}>{r.snippet}</div>}
    </a>
  )
}

/** Home's search: pages and settings matched here, the rest asked of the server. Tells Home when it is searching,
 *  so the sections below are hidden. */
export function Search({ onSearching }: { onSearching: (searching: boolean) => void }) {
  const [q, setQ] = useSessionState('cr-q-home')
  const [query, setQuery] = useState(q)  // the debounced one
  const [found, setFound] = useState<Found | null>(null)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(0)
  const refs = useRef<(HTMLAnchorElement | null)[]>([])

  useEffect(() => {
    const id = setTimeout(() => setQuery(q), 180)
    return () => clearTimeout(id)
  }, [q])

  useEffect(() => {
    const ws = qwords(query)
    onSearching(ws.length > 0)
    setSelected(0)
    if (ws.length === 0) { setFound(null); setError(''); return }
    let current = true  // an out-of-date answer is ignored
    const local: SearchResult[] = []
    for (const p of PAGES) if (matches(ws, p.title + ' ' + p.words)) local.push({ kind: 'page', title: p.title, href: p.href, chat: p.chat })
    for (const s of settingItems()) if (matches(ws, s.hay)) local.push({ kind: 'setting', title: s.title, href: s.href, detail: s.detail })
    api<SearchAnswer>(withProject('api/search?q=' + encodeURIComponent(query))).then(d => {
      if (!current) return
      setError('')
      setFound({ items: local.concat(d.results || []).filter(offered), more: d.more || 0 })
    }).catch((e: Error) => {
      if (!current) return
      setFound(null)
      setError('Search failed: ' + e.message)
    })
    return () => { current = false }
  }, [query, onSearching])

  // The groups in order, each cut to what it shows; `shown` is what the arrow keys walk.
  const groups = useMemo(() => {
    if (!found) return []
    return KIND_ORDER.map(kind => {
      const all = found.items.filter(r => r.kind === kind)
      return { kind, all, shown: all.slice(0, limit(kind)) }
    }).filter(g => g.all.length > 0)
  }, [found])
  const shown = useMemo(() => groups.flatMap(g => g.shown), [groups])

  useEffect(() => { refs.current[selected]?.scrollIntoView({ block: 'nearest' }) }, [selected])

  const open = (r: SearchResult) => {
    if (r.chat) {
      postEvent({ kind: 'new_chat', args: r.chat }).catch(() => {})
      go('#/create')
    } else go(r.href)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Escape' && q) { e.preventDefault(); setQ(''); return }
    if (shown.length === 0) return
    if (e.key === 'ArrowDown') { e.preventDefault(); setSelected(Math.min(shown.length - 1, selected + 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setSelected(Math.max(0, selected - 1)) }
    else if (e.key === 'Enter') { e.preventDefault(); const r = shown[selected]; if (r) open(r) }
  }

  let index = 0
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--ink-space-3)' }}>
      <SearchBar value={q} onChange={setQ} autoFocus={!window.matchMedia('(pointer: coarse)').matches} placeholder="Search reviews, findings, routines, skills and settings" onKeyDown={onKeyDown} />
      {error && <Banner tone="bad">{error}</Banner>}
      {found && shown.length === 0 && <p style={{ color: 'var(--ink-text-dim)' }}>Nothing matches.</p>}
      {found && shown.length > 0 && (
        <Card>
          {groups.map(g => (
            <div key={g.kind}>
              <div style={{ color: 'var(--ink-text-faint)', fontSize: 'var(--ink-text-xs)', fontWeight: 'var(--ink-weight-strong)', padding: 'var(--ink-space-2) var(--ink-space-3)' }}>
                {KIND_LABELS[g.kind] + ' (' + g.all.length + ')'}
              </div>
              {g.shown.map(r => {
                const i = index++
                return <Result key={i} r={r} selected={i === selected} innerRef={el => { refs.current[i] = el }} onOpen={() => open(r)} />
              })}
              {g.all.length > 8 && (g.kind === 'finding' || g.kind === 'review') && (
                <a href="#/reviews" onClick={() => sessionStorage.setItem('cr-q-reviews', q)}
                  style={{ display: 'block', padding: 'var(--ink-space-2) var(--ink-space-3)' }}>
                  {'Show all ' + g.all.length + ' in Reviews'}
                </a>
              )}
            </div>
          ))}
          {found.more > 0 && (
            <p style={{ color: 'var(--ink-text-dim)', padding: 'var(--ink-space-2) var(--ink-space-3)' }}>
              {found.more + ' more; add a word to narrow it down.'}
            </p>
          )}
        </Card>
      )}
    </div>
  )
}
