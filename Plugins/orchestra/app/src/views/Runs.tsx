import { EmptyState, Mono, PageHeader, RunsList, type RunRow } from '@ink/react'
import { Loader } from '../Loader'
import { runHref, usePoll, useScoped } from '../lib'

type Row = RunRow & { parent?: string }
type Cost = { session: string; last?: string; total_usd?: number }

export type { RunRow }
export const openRun = (r: RunRow) => { location.hash = runHref(r) }

export function Runs() {
  const state = usePoll<{ runs: Row[] }>(useScoped('api/runs'))
  const costs = usePoll<{ sessions: Cost[] }>(useScoped('api/costs'))
  return (
    <>
      <PageHeader title="Runs" />
      <Loader state={state}>
        {d => d.runs.length === 0
          ? <EmptyState title={<>No playbook runs yet. <Mono>/foundry:run</Mono> starts one.</>} />
          : <RunsList rows={d.runs} costs={costs.data?.sessions ?? null} onOpen={openRun}
            storageKey="orchestra-runs" previousOpen={false} empty="No playbook runs yet." />}
      </Loader>
    </>
  )
}
