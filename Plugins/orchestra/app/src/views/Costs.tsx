import { useMemo, useState } from 'react'
import { BarList, Card, CollapsibleSection, DataTable, EmptyState, Grid, Mono, PageHeader, plural, Segmented, Stack, StackedColumns, StatCard, Table, formatDay, formatTokens as tokens, formatUsd as usd } from '@ink/react'
import type { Column, DataColumn, DataSort } from '@ink/react'
import { Loader } from '../Loader'
import { usePoll, useScoped } from '../lib'
import s from './Costs.module.css'
import {
  byModel, byProject, cost, dayKey, foldColumns, mainModel, modelCount, modelName, perDay, projectName, seriesFor,
  splitRecent, startOf, startedAt, totalTokens, figure,
} from './costsView'
import type { Session } from './costsView'

type Line = { name: string; usd: number; tokens?: number }

const DEFAULT_SORT: DataSort = { key: 'started', dir: 'desc' }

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

type Day = { label: string; count: number; total: number }

const dayOf = (x: Session): string => {
  const d = startOf(x)
  return d ? dayKey(d) : 'unknown'
}

function SessionsTable({ sessions, sort, onSort, caption }: { sessions: Session[]; sort: DataSort; onSort: (s: DataSort) => void; caption: string }) {
  const flat = !(sort.key === DEFAULT_SORT.key && sort.dir === DEFAULT_SORT.dir)
  const days = useMemo(() => {
    const out: Record<string, Day> = {}
    for (const x of sessions) {
      const key = dayOf(x)
      const d = startOf(x)
      const day = out[key] ?? (out[key] = { label: d ? formatDay(d) : 'Unknown date', count: 0, total: 0 })
      day.count += 1
      day.total += cost(x)
    }
    return out
  }, [sessions])
  const time = (x: Session) => startOf(x)?.getTime() ?? 0
  const columns: DataColumn<Session>[] = [
    {
      key: 'cost', header: 'Cost', numeric: true, firstDir: 'desc', sortBy: cost,
      cell: x => { const money = figure(x); return <Mono>{money === undefined ? '—' : usd(money)}</Mono> },
    },
    { key: 'project', header: 'Project', ellipsis: true, sortBy: x => projectName(x).toLowerCase(), cell: x => <span title={projectName(x)}>{projectName(x)}</span> },
    { key: 'started', header: 'Started', firstDir: 'desc', sortBy: time, cell: x => startedAt(startOf(x), flat) },
    {
      key: 'model', header: 'Main model', narrowHide: true, sortBy: x => modelName(mainModel(x) ?? '').toLowerCase(),
      cell: x => {
        const model = mainModel(x)
        const more = modelCount(x) - 1
        return model ? <><Mono>{modelName(model)}</Mono>{more > 0 ? <span className={s.faint}> +{more}</span> : null}</> : '—'
      },
    },
    {
      key: 'tokens', header: 'Tokens', numeric: true, narrowHide: true, firstDir: 'desc', sortBy: totalTokens,
      cell: x => { const tok = totalTokens(x); return tok === undefined ? '—' : <Mono>{tokens(tok)}</Mono> },
    },
  ]
  return (
    <DataTable
      rows={sessions}
      columns={columns}
      rowKey={x => x.session}
      defaultSort={DEFAULT_SORT}
      sort={sort}
      onSortChange={onSort}
      groupBy={x => {
        const key = dayOf(x)
        const day = days[key]
        return { key, heading: `${day.label} · ${plural(day.count, 'session')}`, aside: <Mono>{usd(day.total)}</Mono> }
      }}
      detail={x => <Detail session={x} />}
      detailLabel={x => `Show the breakdown of ${projectName(x)} ${startedAt(startOf(x), flat)}`.trim()}
      caption={caption}
    />
  )
}

/** True when the sessions hold any money to chart. */
export function hasMoney(sessions: Session[]): boolean {
  const money = sessions.reduce((sum, x) => sum + cost(x), 0)
  const hasModelMoney = sessions.some(x => !x.error && Object.values(x.by_model_usd ?? {}).some(v => Number(v) > 0))
  return money > 0 || hasModelMoney
}

/** The "Cost per day" columns of the last 14 days, stacked by model (or project). */
export function CostPerDay({ sessions, by = 'model' }: { sessions: Session[]; by?: 'model' | 'project' }) {
  const series = seriesFor(sessions, by)
  const columns = foldColumns(perDay(sessions, by), series)
  return <StackedColumns title="Cost per day" columns={columns} series={series} format={usd} />
}

function Charts({ sessions }: { sessions: Session[] }) {
  const [by, setBy] = useState<'model' | 'project'>('model')
  if (!hasMoney(sessions)) return null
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
          <CostPerDay sessions={sessions} by={by} />
        </div>
        <BarList title="Cost by project" rows={projects} format={usd} />
        <BarList title="Cost by model" rows={models} format={usd} />
      </Grid>
    </Card>
  )
}

export function Costs() {
  const state = usePoll<{ rates_read_on: string; sessions: Session[] }>(useScoped('api/costs'))
  const [sort, setSort] = useState<DataSort>(DEFAULT_SORT)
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
                {recent.length === 0 ? <EmptyState title="No sessions today." /> : <SessionsTable sessions={recent} sort={sort} onSort={setSort} caption="Recent sessions" />}
              </CollapsibleSection>
              <CollapsibleSection title="Previous sessions" count={previous.length} storageKey="orchestra-costs:previous" defaultOpen={false}>
                {previous.length === 0 ? <EmptyState title="No earlier sessions." /> : <SessionsTable sessions={previous} sort={sort} onSort={setSort} caption="Previous sessions" />}
              </CollapsibleSection>
            </Stack>
          )
        }}
      </Loader>
    </>
  )
}
