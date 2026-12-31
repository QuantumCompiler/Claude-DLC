import { useEffect, useMemo, useState } from 'react'
import { Badge, Banner, Button, Card, CollapsibleSection, LevelBadge, PageHeader, SearchBar, Section, Select, Stack } from '@ink/react'
import { api, apiPost, PHONE_RO } from '../../api'
import { withProject } from '../../project'
import { qwords, took, useSessionState, usePoll, when } from '../../lib'
import { go } from '../../router'
import { Inbox } from '../home/Inbox'
import { Running } from '../home/Running'
import { CHECK, DIM } from '../routines/shared'
import { RunRow } from './RunRow'
import { DELETE_WARNING, PickHead, SelectBar, type DoneMsg } from './SelectBar'
import type { ListedRun, ReviewHit, ReviewHits, ReviewsData, RunGroup } from './types'

const SORTS = [
  { value: 'newest', label: 'Newest first' },
  { value: 'oldest', label: 'Oldest first' },
  { value: 'most', label: 'Most findings' },
  { value: 'runs', label: 'Most runs' },
]

/** Runs of the same branch or PR/MR are one review: one group, newest run first. */
function groupRuns(rows: ListedRun[]): RunGroup[] {
  const groups: RunGroup[] = []
  const byKey: Record<string, RunGroup> = {}
  rows.forEach(r => {
    let g = byKey[r.group]
    if (!g) { g = byKey[r.group] = { key: r.group, runs: [] }; groups.push(g) }
    g.runs.push(r)
  })
  return groups
}

const reviewsOf = (list: ListedRun[]): number => new Set(list.map(r => r.group)).size

function found(g: RunGroup): number {
  const c = g.runs[0].counts || {}
  return (c.critical || 0) * 1e6 + (c.medium || 0) * 1e3 + (c.low || 0)
}

/** The findings that matched a search, under the row of their review: four of them, then how many more. */
function SubHits({ hits }: { hits: ReviewHit[] }) {
  return (
    <div style={{ padding: '0 var(--ink-space-4) var(--ink-space-3) calc(var(--ink-space-4) + var(--ink-space-6))' }}>
      {hits.slice(0, 4).map((f, i) => (
        <a key={i} href={f.href} style={{ display: 'flex', alignItems: 'center', gap: 'var(--ink-space-2)', padding: 'var(--ink-space-1) 0', color: 'inherit', textDecoration: 'none' }}>
          {f.level && <LevelBadge level={f.level} />}
          <span>{f.title}</span>
          {f.detail && <span style={DIM}>{f.detail.split(' · ')[0]}</span>}
        </a>
      ))}
      {hits.length > 4 && <div style={DIM}>{'+' + (hits.length - 4) + ' more findings'}</div>}
    </div>
  )
}

/** Reviews: the search, what runs now, who waits on you, and the completed reviews to filter, sort, select and delete. */
export function ReviewsList({ onInbox }: { onInbox: (n: number) => void }) {
  const [data, setData] = useState<ReviewsData | null>(null)
  const [error, setError] = useState('')
  const [storedRepo, setStoredRepo] = useSessionState('cr-repo')
  const [sort, setSort] = useSessionState('cr-review-sort', 'newest')
  const [q, setQ] = useSessionState('cr-q-reviews')
  const [query, setQuery] = useState(q)  // the debounced one
  const [answer, setAnswer] = useState<{ query: string; hits: ReviewHits | null } | null>(null)
  const [pick, setPick] = useState<Record<string, true>>({})
  const [confirming, setConfirming] = useState(false)
  const [previousOpen, setPreviousOpen] = useState(false)
  const [msg, setMsg] = useState<DoneMsg | null>(null)

  const load = () => {
    api<ReviewsData>(withProject('api/reviews')).then(d => { setData(d); setError('') }).catch((e: Error) => setError(e.message))
  }
  usePoll(load, 3000)

  useEffect(() => {
    const id = setTimeout(() => setQuery(q), 180)
    return () => clearTimeout(id)
  }, [q])

  // The search over the reviews and their findings; an out-of-date answer is dropped.
  useEffect(() => {
    if (!qwords(query).length) { setAnswer(null); return }
    let current = true
    api<{ results: ReviewHit[] }>(withProject('api/search?scope=reviews&q=' + encodeURIComponent(query))).then(d => {
      if (!current) return
      const hits: ReviewHits = { runs: {}, findings: {} }
      d.results.forEach(r => {
        hits.runs[r.run_id] = true
        if (r.kind === 'finding') (hits.findings[r.run_id] = hits.findings[r.run_id] || []).push(r)
      })
      setAnswer({ query, hits })
    }).catch(() => { if (current) setAnswer({ query, hits: null }) })
    return () => { current = false }
  }, [query])

  const searching = qwords(query).length > 0
  const hits = searching && answer ? answer.hits : null
  const waiting = searching && !answer  // the first search answer is on its way

  // Which repository, within the picked project; a stored one that is not in it shows all.
  const repo = data && data.repos.some(x => x.id === storedRepo) ? storedRepo : 'all'

  const groups = useMemo(() => {
    if (!data) return []
    const rows = data.reviews.filter(r => (repo === 'all' || r.repo_id === repo) && (!hits || hits.runs[r.run_id]))
    const gs = groupRuns(rows)
    if (sort === 'oldest') gs.reverse()
    else if (sort === 'most') gs.sort((x, y) => found(y) - found(x))
    else if (sort === 'runs') gs.sort((x, y) => y.runs.length - x.runs.length)
    return gs
  }, [data, repo, hits, sort])

  // The reviews whose newest run started today stay in plain rows; the others go under "Previous reviews".
  const midnight = new Date().setHours(0, 0, 0, 0) / 1000
  const recent = groups.filter(g => (g.runs[0].started_at || 0) >= midnight)
  const previous = groups.filter(g => (g.runs[0].started_at || 0) < midnight)

  // The section reports its state on every mount and toggle; with no section it counts as closed.
  const hasPrevious = previous.length > 0
  useEffect(() => { if (!hasPrevious) setPreviousOpen(false) }, [hasPrevious])
  const previousShown = hasPrevious && previousOpen

  // Only what is shown can be selected: a filter or search change, or a closed section, drops the rest.
  const keys = recent.concat(previousShown ? previous : []).map(g => g.key)
  const keyList = keys.join('\n')
  useEffect(() => {
    if (Object.keys(pick).some(k => !keys.includes(k))) setConfirming(false)
    setPick(p => {
      const kept = Object.keys(p).filter(k => keys.includes(k))
      return kept.length !== Object.keys(p).length ? Object.fromEntries(kept.map(k => [k, true as const])) : p
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [keyList])

  const picked = groups.filter(g => pick[g.key] && keys.includes(g.key))
  const toggle = (key: string, on: boolean) => {
    setPick(p => {
      const next = { ...p }
      if (on) next[key] = true; else delete next[key]
      return next
    })
    setConfirming(false)
  }

  const ids = picked.flatMap(g => g.runs.map(r => r.run_id))
  const them = picked.length === 1 ? picked[0].runs[0].what.title : picked.length + ' reviews'
  const runsNote = ids.length > picked.length ? ' (' + ids.length + ' runs)' : ''
  const remove = () => {
    setMsg({ text: 'Deleting…', tone: 'info' })
    apiPost<{ deleted: string[] }>('api/review/delete-many', { ids }).then(d => {
      setPick({}); setConfirming(false)
      setMsg({
        text: 'Deleted ' + (picked.length === 1 ? them : picked.length + ' reviews') + (d.deleted.length > picked.length ? ' (' + d.deleted.length + ' runs)' : '') + '.',
        tone: 'ok',
      })
      load()
    }).catch((e: Error) => { setConfirming(false); setMsg({ text: 'Nothing deleted: ' + e.message, tone: 'bad' }) })
  }

  const chooseRepo = (v: string) => { setStoredRepo(v) }
  const nRuns = picked.reduce((n, g) => n + g.runs.length, 0)
  const elsewhere = data && hits && repo !== 'all' ? data.reviews.filter(r => r.repo_id !== repo && hits.runs[r.run_id]).length : 0

  const row = (g: RunGroup) => {
    const r = g.runs[0]
    const multi = g.runs.length > 1
    const peer = r.inputs.mode === 'peer'
    const bits = [(multi ? 'latest ' : '') + when(r.started_at)]
    if (repo === 'all') bits.unshift(r.repo)
    bits.push('routine ' + r.inputs.routine)
    if (took(r)) bits.push(took(r))
    const fs = hits ? g.runs.flatMap(x => hits.findings[x.run_id] || []) : []
    return (
      <div key={g.key}>
        <RunRow r={r} title={r.what.title} subtitle={multi && !peer ? undefined : r.what.subtitle} bits={bits}
          href={multi ? '#/reviews/runs/' + encodeURIComponent(g.key) : '#/reviews/' + r.run_id}
          lead={PHONE_RO ? undefined : <input type="checkbox" style={CHECK} aria-label={'Select ' + r.what.title} checked={!!pick[g.key]}
            onChange={e => toggle(g.key, e.target.checked)} />}
          chips={multi && (
            <span title={g.runs.length + ' runs of this ' + (peer ? 'PR/MR' : 'branch') + '; the newest one’s findings are shown'}>
              <Badge tone="info">{g.runs.length + ' runs'}</Badge>
            </span>
          )} />
        {fs.length > 0 && <SubHits hits={fs} />}
      </div>
    )
  }

  return (
    <Stack gap={5}>
      <PageHeader title="Reviews" />
      <SearchBar value={q} onChange={setQ} placeholder="Search reviews and their findings" />
      {data && <Running rows={data.running} error="" newPrimary />}
      <Inbox onCount={onInbox} />
      <Section title="Completed"
        aside={data && (
          <Stack row wrap gap={2} align="center" style={{ minWidth: 0, maxWidth: '100%' }}>
            <Select aria-label="Filter by repository" value={repo} onChange={e => chooseRepo(e.target.value)}
              options={[{ value: 'all', label: 'All repositories (' + reviewsOf(data.reviews) + ')' }].concat(data.repos.map(x => ({
                value: x.id,
                label: x.name + (x.id === data.current_repo ? ' (this one)' : '') + ' (' + reviewsOf(data.reviews.filter(r => r.repo_id === x.id)) + ')',
              })))} />
            <Select aria-label="Sort" value={sort} onChange={e => setSort(e.target.value)} options={SORTS} />
          </Stack>
        )}>
        {error && <Banner tone="bad">{'Could not read the reviews: ' + error}</Banner>}
        {msg && (msg.tone === 'info' ? <span style={DIM}>{msg.text}</span> : <Banner tone={msg.tone}>{msg.text}</Banner>)}
        {!error && data && !waiting && (
          <Card flush>
            {groups.length === 0 && (
              <p style={{ ...DIM, padding: 'var(--ink-space-4)' }}>
                {hits ? 'No review ' + (repo === 'all' ? '' : 'of this repository ') + 'matches “' + query.trim() + '”.'
                  : data.reviews.length ? 'No reviews of this repository yet.' : PHONE_RO ? 'No reviews yet.' : 'No reviews yet. Start one with New Review.'}
              </p>
            )}
            {!PHONE_RO && groups.length > 0 && (
              <PickHead label="Select every review shown" all={picked.length === keys.length} some={picked.length > 0}
                onToggle={on => { setPick(on ? Object.fromEntries(keys.map(k => [k, true as const])) : {}); setConfirming(false) }}>
                {picked.length
                  ? picked.length + ' of ' + keys.length + ' selected' + (nRuns > picked.length ? ' (' + nRuns + ' runs)' : '')
                  : keys.length + (keys.length === 1 ? ' review' : ' reviews') + ' · select some to act on them'}
              </PickHead>
            )}
            {picked.length > 0 && (
              <SelectBar confirming={confirming}
                confirmText={'Delete ' + them + runsNote + '? ' + DELETE_WARNING}
                openLabel={picked.length === 1 ? (picked[0].runs.length > 1 ? 'Open its runs' : 'Open it') : undefined}
                onOpen={() => go(picked[0].runs.length > 1 ? '#/reviews/runs/' + encodeURIComponent(picked[0].key) : '#/reviews/' + picked[0].runs[0].run_id)}
                deleteLabel={'Delete ' + them + runsNote}
                onAsk={() => setConfirming(true)} onCancel={() => setConfirming(false)} onConfirm={remove}
                onClear={() => setPick({})} />
            )}
            {recent.map(row)}
            {previous.length > 0 && (
              // Remounted when a search starts or ends, so a search with hits opens it whatever was remembered.
              <CollapsibleSection key={hits ? 'search' : 'plain'} title="Previous reviews" count={previous.length}
                storageKey={hits ? undefined : 'foundry-reviews:previous'} defaultOpen={!!hits}
                onOpenChange={setPreviousOpen}>
                {previous.map(row)}
              </CollapsibleSection>
            )}
            {elsewhere > 0 && (
              <div style={{ padding: 'var(--ink-space-3) var(--ink-space-4)' }}>
                <Button size="s" variant="quiet" onClick={() => setStoredRepo('all')}>{elsewhere + ' more in other repositories'}</Button>
              </div>
            )}
          </Card>
        )}
      </Section>
    </Stack>
  )
}
