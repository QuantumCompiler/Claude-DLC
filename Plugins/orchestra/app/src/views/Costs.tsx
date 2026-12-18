import { useId, useState } from 'react'
import type { ReactNode } from 'react'
import { BarList, Card, CollapsibleSection, EmptyState, Grid, Mono, PageHeader, Segmented, Stack, StackedColumns, StatCard, Table } from '@ink/react'
import type { Column } from '@ink/react'
import { Loader } from '../Loader'
import { usePoll, useScoped } from '../lib'
import s from './Costs.module.css'
import {
  byModel, byProject, cost, dayKey, foldColumns, groupByDay, mainModel, modelCount, modelName, perDay, projectName, seriesFor,
  sortSessions, splitRecent, startOf, startedAt, tokens, totalTokens, usd, figure,
} from './costsView'
import type { Session, SortDir, SortKey } from './costsView'

type Line = { name: string; usd: number; tokens?: number }
type Sort = { key: SortKey; dir: SortDir }

const DEFAULT_SORT: Sort = { key: 'started', dir: 'desc' }
const FIRST_DIR: Record<SortKey, SortDir> = { cost: 'desc', project: 'asc', started: 'desc', model: 'asc', tokens: 'desc' }
const COLUMN_COUNT = 6

const COLUMNS = (head: string, withTokens: boolean): Column<Line>[] => [
  { key: 'name', header: head, cell: l => l.name.replace(/^orchestra:/, '') },
  { key: 'usd', header: 'Cost', numeric: true, cell: l => <Mono>{usd(l.usd)}</Mono> },
  ...(withTokens ? [{ key: 'tokens', header: 'Tokens', numeric: true, cell: (l: Line) => <Mono>{l.tokens === undefined ? '—' : tokens(l.tokens)}</Mono> }] : []),
]

function Breakdown({ title, map, counts }: { title: string; map: Record<string, number | string>; counts?: Record<string, number | string> }) {
  const rows = Object.keys(map)
    .map(name => ({ name, usd: Number(map[name]) || 0, tokens: counts && name in counts ? Number(counts[name]) || 0 : undefined }))
    .sort((a, b) => b.usd - a.usd)
  return <Table rows={rows} columns={COLUMNS(title, !!counts)} rowKey={l => l.name} />
}

function Detail({ session }: { session: Session }) {
  const calls = Number(session.calls)
  const agents = Object.fromEntries(Object.keys(session.by_agent ?? {}).map(k => [k, session.by_agent[k].usd]))
  return (
    <div className={s.detailBody}>
      <span>Session <Mono>{session.session}</Mono>{calls ? <> · <Mono>{calls}</Mono> model calls</> : null}</span>
      {session.error ? <span>{session.error}</span> : (
        <Grid min="300px">
          <Breakdown title="By model" map={session.by_model_usd ?? {}} />
          <Breakdown title="By agent" map={agents} />
          <div className={s.kinds}>
            <Breakdown title="By token kind" map={session.by_kind_usd ?? {}} counts={session.tokens_by_kind} />
          </div>
        </Grid>
      )}
    </div>
  )
}

const HEADS: { key: SortKey; label: string; numeric?: boolean; wide?: boolean }[] = [
  { key: 'cost', label: 'Cost', numeric: true },
  { key: 'project', label: 'Project' },
  { key: 'started', label: 'Started' },
  { key: 'model', label: 'Main model', wide: true },
  { key: 'tokens', label: 'Tokens', numeric: true, wide: true },
]

function SessionRow({ session, flat, open, onToggle, id }: { session: Session; flat: boolean; open: boolean; onToggle: () => void; id: string }) {
  const project = projectName(session)
  const started = startedAt(startOf(session), flat)
  const model = mainModel(session)
  const more = modelCount(session) - 1
  const tok = totalTokens(session)
  const money = figure(session)
  return (
    <>
      <tr className={s.row}>
        <td className={s.chev}>
          <button type="button" className={s.toggle} aria-expanded={open} aria-controls={id} onClick={onToggle}
            aria-label={`Show the breakdown of ${project} ${started}`.trim()}>
            <span aria-hidden="true">{open ? '▾' : '▸'}</span>
          </button>
        </td>
        <td className={s.num}><Mono>{money === undefined ? '—' : usd(money)}</Mono></td>
        <td className={s.project} title={project}>{project}</td>
        <td>{started}</td>
        <td className={s.wide}>{model ? <><Mono>{modelName(model)}</Mono>{more > 0 ? <span className={s.faint}> +{more}</span> : null}</> : '—'}</td>
        <td className={`${s.num} ${s.wide}`}>{tok === undefined ? '—' : <Mono>{tokens(tok)}</Mono>}</td>
      </tr>
      {open && (
        <tr id={id} className={s.detail}>
          <td colSpan={COLUMN_COUNT}><Detail session={session} /></td>
        </tr>
      )}
    </>
  )
}

function SessionsTable({ sessions, sort, onSort }: { sessions: Session[]; sort: Sort; onSort: (key: SortKey) => void }) {
  const base = useId()
  const [opened, setOpened] = useState<Record<string, boolean>>({})
  const flat = !(sort.key === DEFAULT_SORT.key && sort.dir === DEFAULT_SORT.dir)
  const sorted = sortSessions(sessions, sort.key, sort.dir)
  const toggle = (id: string) => setOpened(o => ({ ...o, [id]: !o[id] }))
  const row = (x: Session, inDay: boolean) => {
    const id = `${base}-${x.session}`
    return <SessionRow key={x.session} session={x} flat={!inDay} open={!!opened[id]} onToggle={() => toggle(id)} id={id} />
  }
  return (
    <div className={s.wrap}>
      <table className={s.table}>
        <thead>
          <tr>
            <th scope="col" className={s.chev}><span className={s.sr}>Breakdown</span></th>
            {HEADS.map(h => (
              <th key={h.key} scope="col" className={[h.numeric ? s.num : '', h.wide ? s.wide : ''].join(' ').trim() || undefined}
                aria-sort={sort.key === h.key ? (sort.dir === 'asc' ? 'ascending' : 'descending') : undefined}>
                <button type="button" className={s.sort} onClick={() => onSort(h.key)}>
                  {h.label}<span className={s.mark} aria-hidden="true">{sort.key === h.key ? (sort.dir === 'asc' ? '▲' : '▼') : ''}</span>
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {flat
            ? sorted.map(x => row(x, false))
            : groupByDay(sorted).map(g => (
              <GroupRows key={g.key} heading={g.heading} count={g.sessions.length} total={g.total}>
                {g.sessions.map(x => row(x, true))}
              </GroupRows>
            ))}
        </tbody>
      </table>
    </div>
  )
}

function GroupRows({ heading, count, total, children }: { heading: string; count: number; total: number; children: ReactNode }) {
  return (
    <>
      <tr className={s.day}>
        <th scope="colgroup" colSpan={COLUMN_COUNT}>
          <span className={s.dayHead}>
            <span>{heading} · {count} {count === 1 ? 'session' : 'sessions'}</span>
            <Mono>{usd(total)}</Mono>
          </span>
        </th>
      </tr>
      {children}
    </>
  )
}

function Charts({ sessions }: { sessions: Session[] }) {
  const [by, setBy] = useState<'model' | 'project'>('model')
  const money = sessions.reduce((sum, x) => sum + cost(x), 0)
  const hasModelMoney = sessions.some(x => !x.error && Object.values(x.by_model_usd ?? {}).some(v => Number(v) > 0))
  if (money <= 0 && !hasModelMoney) return null
  const series = seriesFor(sessions, by)
  const columns = foldColumns(perDay(sessions, by), series)
  const projects = byProject(sessions)
  const models = byModel(sessions)
  return (
    <Card>
      <Grid min="280px">
        <div className={s.wideChart}>
          <div className={s.chartHead}>
            <h4 className={s.chartTitle}>Cost per day</h4>
            <div className={s.stackRow}>
              <Stack row>
                <Segmented label="Stack by" value={by} onChange={v => setBy(v as 'model' | 'project')}
                  options={[{ value: 'model', label: 'Model' }, { value: 'project', label: 'Project' }]} />
              </Stack>
            </div>
          </div>
          <StackedColumns title="Cost per day" columns={columns} series={series} format={usd} />
        </div>
        <BarList title="Cost by project" rows={projects} format={usd} />
        <BarList title="Cost by model" rows={models} format={usd} />
      </Grid>
    </Card>
  )
}

export function Costs() {
  const state = usePoll<{ rates_read_on: string; sessions: Session[] }>(useScoped('api/costs'))
  const [sort, setSort] = useState<Sort>(DEFAULT_SORT)
  const onSort = (key: SortKey) => setSort(p => p.key === key ? { key, dir: p.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: FIRST_DIR[key] })
  return (
    <>
      <PageHeader
        title="Costs"
        subtitle={state.data ? <>The sessions Orchestra saw most recently, priced from Claude Code’s own records (prices read <Mono>{state.data.rates_read_on}</Mono>).</> : undefined}
      />
      <Loader state={state}>
        {d => {
          if (d.sessions.length === 0) return <EmptyState title="No sessions recorded yet." />
          const total = d.sessions.reduce((sum, x) => sum + cost(x), 0)
          const today = dayKey(new Date())
          const todays = d.sessions.filter(x => { const t = startOf(x); return t && dayKey(t) === today })
          const { recent, previous } = splitRecent(d.sessions)
          return (
            <Stack gap={4}>
              <Grid min="150px">
                <StatCard label="Total cost" value={<Mono>{usd(total)}</Mono>} />
                <StatCard label="Sessions" value={<Mono>{d.sessions.length}</Mono>} />
                <StatCard label="Today" value={<Mono>{usd(todays.reduce((sum, x) => sum + cost(x), 0))}</Mono>} />
                <StatCard label="Average per session" value={<Mono>{usd(total / d.sessions.length)}</Mono>} />
              </Grid>
              <Charts sessions={d.sessions} />
              <CollapsibleSection title="Recent sessions" count={recent.length} storageKey="orchestra-costs:recent">
                {recent.length === 0 ? <EmptyState title="No sessions today." /> : <SessionsTable sessions={recent} sort={sort} onSort={onSort} />}
              </CollapsibleSection>
              <CollapsibleSection title="Previous sessions" count={previous.length} storageKey="orchestra-costs:previous" defaultOpen={false}>
                {previous.length === 0 ? <EmptyState title="No earlier sessions." /> : <SessionsTable sessions={previous} sort={sort} onSort={onSort} />}
              </CollapsibleSection>
            </Stack>
          )
        }}
      </Loader>
    </>
  )
}
