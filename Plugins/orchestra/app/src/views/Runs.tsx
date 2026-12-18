import { EmptyState, Mono, PageHeader, type RunRow } from '@ink/react'
import { Loader } from '../Loader'
import { runHref, usePoll, useScoped } from '../lib'
import { RunsList } from '../RunsList'
import type { Cost, Row } from '../runsView'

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
          : <RunsList rows={d.runs} costs={costs.data?.sessions ?? null} onOpen={openRun} />}
      </Loader>
    </>
  )
}
