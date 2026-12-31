import { useEffect, useState } from 'react'
import { Badge, Banner, Button, Card, EmptyState, Mono, Select, Stack } from '@ink/react'
import { api, apiPost, PHONE_RO, postEvent } from '../../api'
import { go } from '../../router'
import { BulkBar, type BulkBody } from './BulkBar'
import { CHECK, DIM, RULE } from './shared'
import type { RoutinesAnswer, SearchHit } from './types'

interface View { source: string; routine: string; sort: string }
interface Msg { tone: 'info' | 'ok' | 'bad'; text: string }
interface BulkAnswer {
  deleted: string[]; taken_out_of: string[]
  added: string[]; had: string[]; routine: string
  taken_out: string[]
}

function readView(): View {
  let v: Partial<View> = {}
  try { v = JSON.parse(sessionStorage.getItem('cr-skill-view') || '{}') } catch { /* start from the defaults */ }
  return { source: v.source || 'all', routine: v.routine || '', sort: v.sort || 'name' }
}

/** The review skills: filter, sort, select several and act on them. */
export function SkillsCard({ data, hits, q, setData }: {
  data: RoutinesAnswer
  hits: Record<string, SearchHit> | null
  q: string
  setData: (d: RoutinesAnswer) => void
}) {
  const [view, setView] = useState<View>(readView)
  const [pick, setPick] = useState<Record<string, boolean>>({})
  const [msg, setMsg] = useState<Msg | null>(null)
  const change = (patch: Partial<View>) => {
    const next = { ...view, ...patch }
    sessionStorage.setItem('cr-skill-view', JSON.stringify(next))
    setView(next)
  }

  const routineFilter = view.routine && view.routine !== '-' && !data.routines.some(r => r.name === view.routine) ? '' : view.routine
  const usedBy = (n: string) => data.routines.filter(r => r.skills === 'all' || r.skills.indexOf(n) >= 0).map(r => r.name)
  const count = (src: string) => data.skills.filter(k => src === 'all' || k.source === src).length

  const found = data.skills.filter(k => !hits || hits['skill:' + k.name])
  const shown = found.filter(k => {
    if (view.source !== 'all' && k.source !== view.source) return false
    const by = usedBy(k.name)
    if (routineFilter === '-') return !by.length
    return !routineFilter || by.indexOf(routineFilter) >= 0
  })
  const used: Record<string, number> = {}
  shown.forEach(k => { used[k.name] = usedBy(k.name).length })
  shown.sort((x, y) => {
    const byName = x.name.toLowerCase() < y.name.toLowerCase() ? -1 : x.name.toLowerCase() > y.name.toLowerCase() ? 1 : 0
    if (view.sort === 'name-desc') return -byName
    if (view.sort === 'most') return used[y.name] - used[x.name] || byName
    if (view.sort === 'least') return used[x.name] - used[y.name] || byName
    if (view.sort === 'yours') return (x.local === y.local ? 0 : x.local ? -1 : 1) || byName
    return byName
  })

  // Only what's shown can be selected: a filter change drops the rest, so an action never reaches a skill you can't see.
  const names = shown.map(k => k.name)
  const key = names.join('\n')
  useEffect(() => {
    setPick(p => {
      const next: Record<string, boolean> = {}
      names.forEach(n => { if (p[n]) next[n] = true })
      return Object.keys(next).length === Object.keys(p).length ? p : next
    })
  }, [key])  // eslint-disable-line react-hooks/exhaustive-deps
  const picked = names.filter(n => pick[n])

  const bulk = (body: BulkBody) => {
    setMsg({ tone: 'info', text: 'Working…' })
    apiPost<BulkAnswer>('api/manage/bulk', body).then(d => {
      const text = body.do === 'delete'
        ? 'Deleted ' + d.deleted.join(', ') + (d.taken_out_of.length ? '; taken out of ' + d.taken_out_of.join(', ') : '') + '.'
        : body.do === 'add'
          ? (d.added.length ? 'Added ' + d.added.join(', ') + ' to ' + d.routine : 'Nothing to add') + (d.had.length ? '; it already had ' + d.had.join(', ') : '') + '.'
          : (d.taken_out.length ? 'Took ' + d.taken_out.join(', ') + ' out of ' + d.routine : body.routine + ' didn’t run any of them') + '.'
      if (body.do === 'delete') setPick({})
      return api<RoutinesAnswer>('api/routines').then(x => { setData(x); setMsg({ tone: 'ok', text }) })
    }).catch((e: Error) => setMsg({ tone: 'bad', text: e.message }))
  }

  const newSkill = () => {
    postEvent({ kind: 'new_chat', args: 'a new review skill' }).catch(() => {})
    go('#/create')
  }

  const filtered = view.source !== 'all' || routineFilter
  return (
    <Card title="Review skills" aside={
      <Stack row gap={2} align="center" wrap style={{ justifyContent: 'flex-end' }}>
        <Select aria-label="Filter by where it comes from" value={view.source} onChange={e => change({ source: e.target.value })}
          options={[{ value: 'all', label: 'All skills (' + count('all') + ')' }, { value: 'local', label: 'Yours (' + count('local') + ')' },
            { value: 'project', label: 'The project’s (' + count('project') + ')' }, { value: 'store', label: 'From the store (' + count('store') + ')' }]} />
        <Select aria-label="Filter by routine" value={routineFilter} onChange={e => change({ routine: e.target.value })}
          options={[{ value: '', label: 'In any routine or none' }, { value: '-', label: 'In no routine' }]
            .concat(data.routines.map(r => ({ value: r.name, label: 'In ' + r.name })))} />
        <Select aria-label="Sort" value={view.sort} onChange={e => change({ sort: e.target.value })}
          options={[{ value: 'name', label: 'Name, A to Z' }, { value: 'name-desc', label: 'Name, Z to A' },
            { value: 'most', label: 'In the most routines' }, { value: 'least', label: 'In the fewest routines' }, { value: 'yours', label: 'Yours first' }]} />
        {!PHONE_RO && <Button onClick={newSkill}>New skill</Button>}
      </Stack>
    }>
      <Stack gap={3}>
        {!PHONE_RO && names.length > 0 && (
          <Stack row gap={3} align="center">
            <input type="checkbox" style={CHECK} aria-label="Select every skill shown"
              checked={picked.length > 0 && picked.length === names.length}
              ref={el => { if (el) el.indeterminate = picked.length > 0 && picked.length < names.length }}
              onChange={e => setPick(e.target.checked ? Object.fromEntries(names.map(n => [n, true])) : {})} />
            <span style={DIM}>
              {picked.length
                ? picked.length + ' of ' + names.length + ' selected'
                : (shown.length === data.skills.length ? names.length + ' skills' : names.length + ' of ' + data.skills.length + ' skills') + ' · select some to act on them'}
            </span>
          </Stack>
        )}
        {picked.length > 0 && (
          <BulkBar picked={picked} routines={data.routines} usedBy={usedBy} onDo={bulk} onClear={() => setPick({})} />
        )}
        {!shown.length && (
          <EmptyState title={hits
            ? 'No review skill matches “' + q.trim() + '”' + (filtered ? ' with these filters.' : '.')
            : data.skills.length ? 'No review skill matches these filters.' : PHONE_RO ? 'No review skill yet.' : 'No review skill yet. Install some from the Store, or make one with New skill.'} />
        )}
        {shown.map(k => {
          const hit = hits && hits['skill:' + k.name]
          return (
            <Stack key={k.name} row gap={3} align="center"
              style={{ ...RULE, paddingTop: 'var(--ink-space-3)', background: pick[k.name] ? 'var(--ink-surface-hover)' : undefined }}>
              {!PHONE_RO && <input type="checkbox" style={CHECK} aria-label={'Select ' + k.name} checked={!!pick[k.name]}
                onChange={e => {
                  const next = { ...pick }
                  if (e.target.checked) next[k.name] = true; else delete next[k.name]
                  setPick(next)
                }} />}
              <a href={'#/reviews/routines/skill/' + encodeURIComponent(k.name)} style={{ flex: 1, minWidth: 0, color: 'inherit', textDecoration: 'none' }}>
                <div style={{ fontWeight: 'var(--ink-weight-strong)' }}><Mono>{k.name}</Mono></div>
                <div style={DIM}>{k.applies}</div>
                {hit && hit.snippet && <div style={{ ...DIM, color: 'var(--ink-text-faint)' }}>{hit.snippet}</div>}
              </a>
              <Stack row gap={2} align="center">
                <Badge>{k.source === 'project' ? 'project' : k.local ? 'yours' : 'store'}</Badge>
                <Badge tone={used[k.name] ? 'neutral' : 'warn'}>
                  {used[k.name] ? 'in ' + used[k.name] + ' routine' + (used[k.name] === 1 ? '' : 's') : 'in no routine'}
                </Badge>
              </Stack>
            </Stack>
          )
        })}
        {msg && <Banner tone={msg.tone === 'bad' ? 'bad' : msg.tone === 'ok' ? 'ok' : 'info'}>{msg.text}</Banner>}
      </Stack>
    </Card>
  )
}
