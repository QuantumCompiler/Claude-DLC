import { useMemo, useState } from 'react'
import { BarList, Card, CollapsibleSection, DataTable, EmptyState, Grid, Mono, PageHeader, plural, Segmented, Stack, StackedColumns, StatCard, Table, formatDay, formatTokens as tokens } from '@ink/react'
import type { Column, DataColumn, DataSort } from '@ink/react'
import { Loader } from '../Loader'
import { usePoll, useScoped } from '../lib'
import { PlanLimitsCard, UnitToggle, formatCost, usePeriod, useUnit } from '../unit'
import { asPeriod } from '../unitLogic'
import s from './Costs.module.css'
import { NestTree } from './NestTree'
import {
  PERIODS, TOKEN_KINDS, periodColumns, periodNote, periodTitle, busiestDay, busiestModel, byModel, byModelName, byProject, cost, costIn, dayKey, figureIn, foldColumns, kindTotals, kindsByModelName, mainModelIn,
  modelCount, modelName, projectName, seriesFor, splitRecent, startOf, startedAt, totalTokens, usageTokens, estMark,
} from './costsView'
import type { Session, Unit } from './costsView'
import { ProjectName } from '../ProjectName'
import { useMark, useProjectWords } from '../marked'
import m from '../marked.module.css'

type Line = { name: string; usd: number; tokens?: number }

const DEFAULT_SORT: DataSort = { key: 'started', dir: 'desc' }

const KIND_LABEL: Record<string, string> = { input: 'Input', output: 'Output', cache_read: 'Cache read', cache_write: 'Cache write' }

const COLUMNS = (head: string, withTokens: boolean): Column<Line>[] => [
  { key: 'name', header: head, cell: l => l.name.replace(/^orchestra:/, '') },
  { key: 'usd', header: 'Cost', numeric: true, cell: l => <Mono>{formatCost(l.usd, 'api')}</Mono> },
  ...(withTokens ? [{ key: 'tokens', header: 'Tokens', numeric: true, cell: (l: Line) => <Mono>{l.tokens === undefined ? '—' : tokens(l.tokens)}</Mono> }] : []),
]

function Breakdown({ title, map, counts }: { title: string; map: Record<string, number | string>; counts?: Record<string, number | string> }) {
  const rows = Object.keys(map)
    .map(name => ({ name, usd: Number(map[name]) || 0, tokens: counts && name in counts ? Number(counts[name]) || 0 : undefined }))
    .sort((a, b) => b.usd - a.usd)
  return <Table rows={rows} columns={COLUMNS(title, !!counts)} rowKey={l => l.name} />
}

type ModelLine = { name: string; total: number; kinds: Record<string, number> }

/** Usage mode: tokens by model, each of the four kinds in its own column. */
function ModelTokens({ session }: { session: Session }) {
  const rows: ModelLine[] = Object.entries(kindsByModelName(session.tokens_by_model_kind ?? {}))
    .map(([name, k]) => {
      const kinds = Object.fromEntries(TOKEN_KINDS.map(t => [t, k[t] ?? 0]))
      return { name, total: Object.values(kinds).reduce((a, b) => a + b, 0), kinds }
    })
    .sort((a, b) => b.total - a.total)
  const columns: Column<ModelLine>[] = [
    { key: 'name', header: 'By model', cell: l => l.name },
    { key: 'total', header: 'Tokens', numeric: true, cell: l => <Mono>{tokens(l.total)}</Mono> },
    ...TOKEN_KINDS.map(t => ({ key: t, header: KIND_LABEL[t], numeric: true, cell: (l: ModelLine) => <Mono>{tokens(l.kinds[t])}</Mono> })),
  ]
  return <Table rows={rows} columns={columns} rowKey={l => l.name} />
}

type KindLine = { kind: string; n: number; share: string }

/** Usage mode: tokens by kind, each with its share of the session's tokens. */
function KindTokens({ session }: { session: Session }) {
  const totals = kindTotals([session])
  const all = Object.values(totals).reduce((a, b) => a + b, 0)
  const rows: KindLine[] = TOKEN_KINDS.map(k => ({ kind: k, n: totals[k], share: all ? `${Math.round((totals[k] / all) * 100)}%` : '0%' }))
  const columns: Column<KindLine>[] = [
    { key: 'kind', header: 'By token kind', cell: l => KIND_LABEL[l.kind] },
    { key: 'n', header: 'Tokens', numeric: true, cell: l => <Mono>{tokens(l.n)}</Mono> },
    { key: 'share', header: 'Share', numeric: true, cell: l => <Mono>{l.share}</Mono> },
  ]
  return <Table rows={rows} columns={columns} rowKey={l => l.kind} />
}

function Detail({ session, unit }: { session: Session; unit: Unit }) {
  const calls = Number(session.calls)
  const agents = Object.fromEntries(Object.keys(session.by_agent ?? {}).map(k => [k, session.by_agent[k].usd]))
  const counted = unit === 'usage' && !!session.tokens_by_kind
  return (
    <div className={s.detailBody}>
      <span>Session <Mono>{session.session}</Mono>{calls ? <> · <Mono>{calls}</Mono> model calls</> : null}</span>
      {estMark([session], unit) ? <span>The cost is an estimate (est.): <Mono>{session.estimated_calls}</Mono> fast call(s) on a model with no fast price.</span> : null}
      {session.error && !counted ? <span>{session.error}</span> : counted ? (
        <Grid min="300px">
          <div className={s.kinds}><ModelTokens session={session} /></div>
          <div className={s.kinds}><KindTokens session={session} /></div>
        </Grid>
      ) : (
        <Grid min="300px">
          <Breakdown title="By model" map={byModelName(session.by_model_usd ?? {})} />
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

const kindOf = (x: Session, kind: string): number => {
  const k = x.tokens_by_kind
  if (!k) return 0
  return kind === 'cache_write' ? (Number(k.cache_write_5m) || 0) + (Number(k.cache_write_1h) || 0) : Number(k[kind]) || 0
}

function SessionsTable({ sessions, sort, onSort, caption, unit }: { sessions: Session[]; sort: DataSort; onSort: (s: DataSort) => void; caption: string; unit: Unit }) {
  const mark = useMark()
  const flat = !(sort.key === DEFAULT_SORT.key && sort.dir === DEFAULT_SORT.dir)
  const days = useMemo(() => {
    const out: Record<string, Day> = {}
    for (const x of sessions) {
      const key = dayOf(x)
      const d = startOf(x)
      const day = out[key] ?? (out[key] = { label: d ? formatDay(d) : 'Unknown date', count: 0, total: 0 })
      day.count += 1
      day.total += costIn(x, unit)
    }
    return out
  }, [sessions, unit])
  const time = (x: Session) => startOf(x)?.getTime() ?? 0
  const usage = unit === 'usage'
  const columns: DataColumn<Session>[] = [
    {
      key: 'cost', header: usage ? 'Tokens' : 'Cost', numeric: true, firstDir: 'desc', sortBy: x => costIn(x, unit),
      cell: x => { const v = figureIn(x, unit); return <Mono>{v === undefined ? '—' : formatCost(v, unit) + estMark([x], unit)}</Mono> },
    },
    { key: 'project', header: 'Project', sortBy: x => projectName(x).toLowerCase(), cell: x => <span className={m.name} title={projectName(x)}><ProjectName name={projectName(x)} mark={mark(projectName(x), { path: x.project })} /></span> },
    { key: 'started', header: 'Started', firstDir: 'desc', sortBy: time, cell: x => startedAt(startOf(x), flat) },
    {
      key: 'model', header: 'Main model', narrowHide: true, sortBy: x => modelName(mainModelIn(x, unit) ?? '').toLowerCase(),
      cell: x => {
        const model = mainModelIn(x, unit)
        const more = modelCount(x, unit) - 1
        return model ? <><Mono>{modelName(model)}</Mono>{more > 0 ? <span className={s.faint}> +{more}</span> : null}</> : '—'
      },
    },
    ...(usage
      ? TOKEN_KINDS.map((t): DataColumn<Session> => ({
        key: t, header: KIND_LABEL[t], numeric: true, narrowHide: true, firstDir: 'desc', sortBy: x => kindOf(x, t),
        cell: x => <Mono>{x.tokens_by_kind ? tokens(kindOf(x, t)) : '—'}</Mono>,
      }))
      : [{
        key: 'tokens', header: 'Tokens', numeric: true, narrowHide: true, firstDir: 'desc', sortBy: (x: Session) => totalTokens(x) ?? 0,
        cell: (x: Session) => { const tok = totalTokens(x); return tok === undefined ? '—' : <Mono>{tokens(tok)}</Mono> },
      } as DataColumn<Session>]),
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
        const mark = estMark(sessions.filter(s => dayOf(s) === key), unit)
        return { key, heading: `${day.label} · ${plural(day.count, 'session')}`, aside: <Mono>{formatCost(day.total, unit) + mark}</Mono> }
      }}
      detail={x => <Detail session={x} unit={unit} />}
      detailLabel={x => `Show the breakdown of ${projectName(x)} ${startedAt(startOf(x), flat)}`.trim()}
      caption={usage ? `${caption}, tokens` : caption}
    />
  )
}

/** True when the sessions hold any money (API) or tokens (Usage) to chart. */
export function hasMoney(sessions: Session[], unit: Unit = 'api'): boolean {
  if (unit === 'usage') return sessions.some(x => (usageTokens(x) ?? 0) > 0)
  const money = sessions.reduce((sum, x) => sum + cost(x), 0)
  const hasModelMoney = sessions.some(x => !x.error && Object.values(x.by_model_usd ?? {}).some(v => Number(v) > 0))
  return money > 0 || hasModelMoney
}

/** The "Time unit" switch of the cost chart: one shared setting, so Home's chart and Costs' chart follow it together. */
function PeriodControl() {
  const { period, setPeriod } = usePeriod()
  const { saving } = useUnit()
  return (
    <Segmented label="Time unit" value={period} disabled={saving} onChange={v => setPeriod(asPeriod(v))}
      options={PERIODS.map(p => ({ value: p.value, label: p.label }))} />
  )
}

/** The cost (API) or token (Usage) columns for the chosen time unit, stacked by model (or project). With `control` it carries its own "Time unit" switch. */
export function CostPerDay({ sessions, by = 'model', control = true }: { sessions: Session[]; by?: 'model' | 'project'; control?: boolean }) {
  const { unit } = useUnit()
  const { period } = usePeriod()
  const words = useProjectWords()
  const plain = seriesFor(sessions, by, unit)
  const columns = foldColumns(periodColumns(sessions, by, period, unit), plain)
  const series = by === 'project' ? plain.map(x => ({ ...x, label: words(x.label) })) : plain
  return (
    <Stack gap={3}>
      {control ? <div className={s.stackRow}><PeriodControl /></div> : null}
      <StackedColumns title={periodTitle(period, unit)} columns={columns} series={series} format={v => formatCost(v, unit)} />
      <span className={s.note}>{periodNote(period)}{estMark(sessions, unit) ? ' Amounts include estimates (est.).' : ''}</span>
    </Stack>
  )
}

function Charts({ sessions, unit }: { sessions: Session[]; unit: Unit }) {
  const [by, setBy] = useState<'model' | 'project'>('model')
  const { period } = usePeriod()
  const words = useProjectWords()
  if (!hasMoney(sessions, unit)) return null
  const word = unit === 'usage' ? 'Tokens' : 'Cost'
  const projects = byProject(sessions, unit).map(row => ({ ...row, label: words(row.label) }))
  const models = byModel(sessions, unit)
  const fmt = (v: unknown) => formatCost(v, unit)
  return (
    <Card>
      <Grid min="280px">
        <div className={s.wideChart}>
          <div className={s.chartHead}>
            <h4 className={s.chartTitle}>{periodTitle(period, unit)}</h4>
            <div className={s.stackRow}>
              <Stack row>
                <Segmented label="Stack by" value={by} onChange={v => setBy(v as 'model' | 'project')}
                  options={[{ value: 'model', label: 'Model' }, { value: 'project', label: 'Project' }]} />
                <PeriodControl />
              </Stack>
            </div>
          </div>
          <CostPerDay sessions={sessions} by={by} control={false} />
        </div>
        <div className={m.bars}><BarList title={`${word} by project${estMark(sessions, unit)}`} rows={projects} format={fmt} /></div>
        <BarList title={`${word} by model${estMark(sessions, unit)}`} rows={models} format={fmt} />
      </Grid>
    </Card>
  )
}

/** Usage mode's stat cards: total tokens, each kind, the busiest model and day. */
function UsageStats({ sessions }: { sessions: Session[] }) {
  const total = sessions.reduce((sum, x) => sum + (usageTokens(x) ?? 0), 0)
  const kinds = kindTotals(sessions)
  const model = busiestModel(sessions, 'usage')
  const day = busiestDay(sessions, 'usage')
  const [y, m, d] = (day?.key ?? '').split('-').map(Number)
  return (
    <Grid min="150px">
      <StatCard label="Total tokens" value={<Mono>{tokens(total)}</Mono>} />
      <StatCard label="Sessions" value={<Mono>{sessions.length}</Mono>} />
      {TOKEN_KINDS.map(k => <StatCard key={k} label={`${KIND_LABEL[k]} tokens`} value={<Mono>{tokens(kinds[k])}</Mono>} />)}
      <StatCard label="Busiest model" value={model ? <Mono>{model}</Mono> : '—'} />
      <StatCard label="Busiest day" value={day ? <Mono>{tokens(day.total)}</Mono> : '—'} note={day ? formatDay(new Date(y, m - 1, d)) : undefined} />
    </Grid>
  )
}

export function Costs() {
  const state = usePoll<{ rates_read_on: string; sessions: Session[] }>(useScoped('api/costs'))
  const [sort, setSort] = useState<DataSort>(DEFAULT_SORT)
  const { unit } = useUnit()
  return (
    <>
      <PageHeader
        title="Costs"
        subtitle={state.data
          ? (unit === 'usage'
            ? <>The sessions Orchestra saw most recently, with the tokens counted from Claude Code’s own records.</>
            : <>The sessions Orchestra saw most recently, priced from Claude Code’s own records (prices read <Mono>{state.data.rates_read_on}</Mono>).</>)
          : undefined}
        actions={<UnitToggle />}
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
              {unit === 'usage' ? <><PlanLimitsCard /><UsageStats sessions={d.sessions} /></> : (
                <Grid min="150px">
                  <StatCard label="Total cost" value={<Mono>{formatCost(total, 'api') + estMark(d.sessions)}</Mono>} />
                  <StatCard label="Sessions" value={<Mono>{d.sessions.length}</Mono>} />
                  <StatCard label="Today" value={<Mono>{formatCost(todays.reduce((sum, x) => sum + cost(x), 0), 'api') + estMark(todays)}</Mono>} />
                  <StatCard label="Average per session" value={<Mono>{formatCost(total / d.sessions.length, 'api') + estMark(d.sessions)}</Mono>} />
                </Grid>
              )}
              <Charts sessions={d.sessions} unit={unit} />
              <CollapsibleSection title="Recent sessions" count={recent.length} storageKey="orchestra-costs:recent">
                {recent.length === 0 ? <EmptyState title="No sessions today." /> : <SessionsTable sessions={recent} sort={sort} onSort={setSort} caption="Recent sessions" unit={unit} />}
              </CollapsibleSection>
              <CollapsibleSection title="Previous sessions" count={previous.length} storageKey="orchestra-costs:previous" defaultOpen={false}>
                {previous.length === 0 ? <EmptyState title="No earlier sessions." /> : <SessionsTable sessions={previous} sort={sort} onSort={setSort} caption="Previous sessions" unit={unit} />}
              </CollapsibleSection>
            </Stack>
          )
        }}
      </Loader>
      <NestTree unit={unit} />
    </>
  )
}
