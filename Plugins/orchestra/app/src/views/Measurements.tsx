import { Banner, BarList, Card, CollapsibleSection, DataTable, EmptyState, Grid, Mono, PageHeader, Stack, StatCard } from '@ink/react'
import type { BarListRow, DataColumn } from '@ink/react'
import { Loader } from '../Loader'
import { usePoll } from '../lib'
import { UnitToggle, formatCost, useUnit } from '../unit'

// recorded runs hold dollars only, so they are shown in API mode alone
const formatUsd = (v: unknown) => formatCost(v, 'api')

type Side = { n: number; passed: number; min: number; max: number; mean: number }
type Task = {
  task: string
  error?: string
  off?: Side | null
  on?: Side | null
  difference?: number | null
  within_spread?: boolean | null
}
type Proposal = { key: string; old: unknown; new: unknown; evidence: string }
type Data = {
  tasks: Task[]
  tune: { proposals: Proposal[]; notes: string[] }
}

function SideLine({ name, side }: { name: string; side?: Side | null }) {
  return (
    <Stack row style={{ justifyContent: 'space-between' }}>
      <span>
        <strong>{name}</strong>{' '}
        {side ? <><Mono>{side.n}</Mono> run(s), <Mono>{side.passed}</Mono> passed, <Mono>{formatUsd(side.min)}</Mono> to <Mono>{formatUsd(side.max)}</Mono></> : 'no runs'}
      </span>
      {side && <Mono>{formatUsd(side.mean)}</Mono>}
    </Stack>
  )
}

function Difference({ task }: { task: Task }) {
  if (task.difference === null || task.difference === undefined) return null
  const tail = task.within_spread
    ? ', which is within the spread between runs, so it is not a measured difference.'
    : task.within_spread === null ? '; one run each way is not yet a finding.' : '.'
  return <span>On costs <Mono>{formatUsd(Math.abs(task.difference))}</Mono>{Number(task.difference) > 0 ? ' more' : ' less'} than off{tail}</span>
}

const signed = (n: number) => `${n > 0 ? '+' : n < 0 ? '−' : ''}${formatUsd(Math.abs(n))}`
const differenceOf = (t: Task): number | undefined => (t.error || t.difference === null || t.difference === undefined ? undefined : Number(t.difference))
const runsOf = (t: Task): number => (t.error ? 0 : (t.off?.n ?? 0) + (t.on?.n ?? 0))
const meanCell = (t: Task, side?: Side | null) => (t.error || !side ? '—' : <Mono>{formatUsd(side.mean)}</Mono>)

const TASK_COLUMNS: DataColumn<Task>[] = [
  { key: 'task', header: 'Task', ellipsis: true, sortBy: t => t.task.toLowerCase(), cell: t => <span title={t.task}>{t.task}</span> },
  { key: 'off', header: 'Off', numeric: true, sortBy: t => (t.error ? undefined : t.off?.mean), cell: t => meanCell(t, t.off) },
  { key: 'on', header: 'On', numeric: true, sortBy: t => (t.error ? undefined : t.on?.mean), cell: t => meanCell(t, t.on) },
  {
    key: 'difference', header: 'Difference', numeric: true, sortBy: differenceOf,
    cell: t => { const d = differenceOf(t); return d === undefined ? '—' : <Mono>{signed(d)}</Mono> },
  },
  { key: 'runs', header: 'Runs', numeric: true, narrowHide: true, sortBy: runsOf, cell: t => (t.error ? '—' : <Mono>{runsOf(t)}</Mono>) },
]

function TaskDetail({ task: t }: { task: Task }) {
  if (t.error) return <span>{t.error}</span>
  return (
    <Stack gap={2}>
      <SideLine name="Orchestra off" side={t.off} />
      <SideLine name="Orchestra on" side={t.on} />
      <Difference task={t} />
    </Stack>
  )
}

const PROPOSAL_COLUMNS: DataColumn<Proposal>[] = [
  { key: 'key', header: 'Setting', sortBy: p => p.key.toLowerCase(), cell: p => <Mono>{p.key}</Mono> },
  { key: 'old', header: 'From', cell: p => <Mono>{String(p.old)}</Mono> },
  { key: 'new', header: 'To', cell: p => <Mono>{String(p.new)}</Mono> },
  { key: 'evidence', header: 'Evidence', ellipsis: true, narrowHide: true, cell: p => <span title={p.evidence}>{p.evidence}</span> },
]

export function Measurements() {
  const state = usePoll<Data>('api/measurements')
  const usage = useUnit().unit === 'usage'
  return (
    <>
      <PageHeader title="Measurements" actions={<UnitToggle />} />
      <Loader state={state}>
        {d => {
          const runs = d.tasks.reduce((sum, t) => sum + (t.error ? 0 : (t.off?.n ?? 0) + (t.on?.n ?? 0)), 0)
          const bars: BarListRow[] = []
          for (const t of d.tasks) {
            if (t.error) continue
            if (t.off) bars.push({ key: `${t.task}:off`, label: `${t.task} · Orchestra off`, value: t.off.mean, color: 0 })
            if (t.on) bars.push({ key: `${t.task}:on`, label: `${t.task} · Orchestra on`, value: t.on.mean, color: 1 })
          }
          return (
            <Stack gap={4}>
              <Grid min="150px">
                <StatCard label="Tasks recorded" value={<Mono>{d.tasks.length}</Mono>} />
                <StatCard label="Runs recorded" value={<Mono>{runs}</Mono>} />
                <StatCard label="Tuning proposals" value={<Mono>{d.tune.proposals.length}</Mono>} />
              </Grid>
              {usage && <Banner tone="info">Recorded runs are compared by what they cost at API prices, and no token counts are kept for them. Switch to API to see the comparison.</Banner>}
              {!usage && bars.length > 0 && (
                <Card>
                  <BarList title="Mean cost per run" rows={bars} format={formatUsd} />
                </Card>
              )}
              {!usage && <CollapsibleSection title="Tasks" count={d.tasks.length} storageKey="orchestra-measurements:tasks">
                {d.tasks.length === 0
                  ? <EmptyState title="No recorded runs. /orchestra:conduct record <task> <pass|fail> saves one." />
                  : <DataTable
                    rows={d.tasks}
                    columns={TASK_COLUMNS}
                    rowKey={t => t.task}
                    detail={t => <TaskDetail task={t} />}
                    detailLabel={t => `Show the runs of ${t.task}`}
                    caption="Recorded tasks"
                  />}
              </CollapsibleSection>}
              <CollapsibleSection title="What tuning would propose" count={d.tune.proposals.length}>
                <Stack gap={2}>
                  {d.tune.proposals.length === 0
                    ? <span>No changes proposed. <Mono>/orchestra:create tune --apply</Mono> is how proposals are written.</span>
                    : <DataTable
                      rows={d.tune.proposals}
                      columns={PROPOSAL_COLUMNS}
                      rowKey={p => p.key}
                      detail={p => <span>{p.evidence}</span>}
                      detailLabel={p => `Show the evidence for ${p.key}`}
                      caption="Proposed changes"
                    />}
                  {d.tune.notes.map((n, i) => <Banner key={i} tone="info">{n}</Banner>)}
                </Stack>
              </CollapsibleSection>
            </Stack>
          )
        }}
      </Loader>
    </>
  )
}
