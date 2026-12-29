import { BarList, Banner, Card, EmptyState, Grid, Mono, PageHeader, RunsList, Stack, StackedColumns, StatCard, barRows, dayColumns, topSeries, type ChartSeries, type RunRow } from '@ink/react'
import { Loader } from '../Loader'
import { runHref, usePoll, useScoped, type Loaded } from '../lib'
import { UnitToggle, useUnit } from '../unit'
import { estMark } from './costsView'
import { dateOf } from './dayList'
import { useProjectWords } from '../marked'
import m from '../marked.module.css'

type Row = RunRow & { parent?: string }
export type RunsAnswer = { runs: Row[] }
type Cost ={ session: string; last?: string; total_usd?: number; estimated_calls?: number }

export type { RunRow }
export const openRun = (r: RunRow) => { location.hash = runHref(r) }

const NEEDS_ATTENTION = ['fail', 'unreviewed', 'unfinished', 'stopped']
const resultOf = (r: Row) => (r.running ? 'other' : r.result === 'pass' || r.result === 'fail' || r.result === 'stopped' ? r.result : 'other')
const RESULT_SERIES: ChartSeries[] = [
  { key: 'pass', label: 'Pass' },
  { key: 'fail', label: 'Fail' },
  { key: 'stopped', label: 'stopped (budget)' },
  { key: 'other', label: 'Other' },
]
// The shared list picks a badge tone and its "needs attention" tab from the result word, and has no word for a
// budget stop. The list gets 'unreviewed' (warn tone, in the attention tab; the reviewer never saw the work) and the
// run's title carries the label "stopped (budget)".
const STOPPED_LABEL = 'stopped (budget)'
export const forList = (r: Row): Row => (r.result === 'stopped' ? { ...r, result: 'unreviewed', title: `${r.title} · ${STOPPED_LABEL}` } : r)
const projectOf = (r: Row) => r.name || 'unknown'
const count = (n: number) => <Mono>{n}</Mono>

/**
 * The runs page. `embedded` leaves out the page header (a page that shows runs among other things). `loaded` is a
 * runs answer the caller already reads, so the page does not read it twice.
 */
export function Runs({ embedded = false, loaded }: { embedded?: boolean; loaded?: Loaded<RunsAnswer> } = {}) {
  const path = useScoped('api/runs')
  const own = usePoll<RunsAnswer>(loaded ? null : path)
  const state = loaded ?? own
  const costs = usePoll<{ sessions: Cost[] }>(useScoped('api/costs'))
  const { unit } = useUnit()
  const words = useProjectWords()
  return (
    <>
      {!embedded && <PageHeader title="Runs" actions={<UnitToggle />} />}
      <Loader state={state}>
        {d => {
          if (d.runs.length === 0) return <EmptyState title={<>No playbook runs yet. <Mono>/foundry:run</Mono> starts one.</>} />
          const projectSeries = topSeries(d.runs, projectOf)
          const listed = d.runs.map(forList).map(r => (r.name ? { ...r, name: words(r.name) } : r))
          return (
            <Stack gap={4}>
              <Grid min="150px">
                <StatCard label="Runs" value={count(d.runs.length)} />
                <StatCard label="Passed" value={count(d.runs.filter(r => !r.running && r.result === 'pass').length)} />
                <StatCard label="Needs attention" value={count(d.runs.filter(r => !r.running && NEEDS_ATTENTION.includes(r.result)).length)} />
                <StatCard label="Running" value={count(d.runs.filter(r => r.running).length)} />
              </Grid>
              <Card>
                <Grid min="280px">
                  <StackedColumns
                    title="Runs per day"
                    columns={dayColumns({ items: d.runs, when: r => dateOf(r.started), series: RESULT_SERIES, key: resultOf })}
                    series={RESULT_SERIES}
                    format={n => String(n)}
                  />
                  <div className={m.bars}><BarList title="Runs by project" rows={barRows({ items: d.runs, key: projectOf, series: projectSeries, label: name => words(name) })} format={n => String(n)} /></div>
                </Grid>
              </Card>
              {/* the shared list formats its own day totals, so an estimate is marked above it */}
              {estMark(costs.data?.sessions ?? [], unit) ? <Banner tone="info">Some day totals are estimates (est.): fast calls on a model with no fast price.</Banner> : null}
              {/* the list's day totals are dollars: in Usage mode they are left out (null = not in) */}
              <RunsList rows={listed} costs={unit === 'usage' ? null : costs.data?.sessions ?? null} onOpen={openRun}
                storageKey="orchestra-runs" previousOpen={false} empty="No playbook runs yet." />
            </Stack>
          )
        }}
      </Loader>
    </>
  )
}
