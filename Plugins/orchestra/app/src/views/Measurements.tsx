import { Banner, Card, EmptyState, Mono, PageHeader, Stack } from '@ink/react'
import { Loader } from '../Loader'
import { money, usePoll } from '../lib'

type Side = { n: number; passed: number; min: number; max: number; mean: number }
type Task = {
  task: string
  error?: string
  off?: Side | null
  on?: Side | null
  difference?: number | null
  within_spread?: boolean | null
}
type Data = {
  tasks: Task[]
  tune: { proposals: { key: string; old: unknown; new: unknown; evidence: string }[]; notes: string[] }
}

function SideLine({ name, side }: { name: string; side?: Side | null }) {
  return (
    <Stack row style={{ justifyContent: 'space-between' }}>
      <span>
        <strong>{name}</strong>{' '}
        {side ? <><Mono>{side.n}</Mono> run(s), <Mono>{side.passed}</Mono> passed, <Mono>{money(side.min)}</Mono> to <Mono>{money(side.max)}</Mono></> : 'no runs'}
      </span>
      {side && <Mono>{money(side.mean)}</Mono>}
    </Stack>
  )
}

function Difference({ task }: { task: Task }) {
  if (task.difference === null || task.difference === undefined) return null
  const tail = task.within_spread
    ? ', which is within the spread between runs, so it is not a measured difference.'
    : task.within_spread === null ? '; one run each way is not yet a finding.' : '.'
  return <span>On costs <Mono>{money(Math.abs(task.difference))}</Mono>{Number(task.difference) > 0 ? ' more' : ' less'} than off{tail}</span>
}

export function Measurements() {
  const state = usePoll<Data>('/api/measurements')
  return (
    <>
      <PageHeader title="Measurements" />
      <Loader state={state}>
        {d => (
          <Stack gap={3}>
            {d.tasks.length === 0 && <EmptyState title="No recorded runs. /orchestra:conduct record <task> <pass|fail> saves one." />}
            {d.tasks.map(t => (
              <Card key={t.task} title={t.task}>
                {t.error ? <span>{t.error}</span> : (
                  <Stack gap={2}>
                    <SideLine name="Orchestra off" side={t.off} />
                    <SideLine name="Orchestra on" side={t.on} />
                    <Difference task={t} />
                  </Stack>
                )}
              </Card>
            ))}
            <Card title="What tuning would propose">
              <Stack gap={2}>
                {d.tune.proposals.map(p => (
                  <span key={p.key}><Mono>{`${p.key}: ${String(p.old)} → ${String(p.new)}`}</Mono> {p.evidence}</span>
                ))}
                {d.tune.proposals.length === 0 && <span>No changes proposed. <Mono>/orchestra:create tune --apply</Mono> is how proposals are written.</span>}
                {d.tune.notes.map((n, i) => <Banner key={i} tone="info">{n}</Banner>)}
              </Stack>
            </Card>
          </Stack>
        )}
      </Loader>
    </>
  )
}
