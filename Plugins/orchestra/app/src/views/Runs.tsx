import { PageHeader, RunsTable, type RunRow } from '@ink/react'
import { Loader } from '../Loader'
import { runHref, usePoll, useScoped, when } from '../lib'

export type { RunRow }
export const openRun = (r: RunRow) => { location.hash = runHref(r) }

export function Runs() {
  const state = usePoll<{ runs: RunRow[] }>(useScoped('api/runs'))
  return (
    <>
      <PageHeader title="Runs" />
      <Loader state={state}>
        {d => <RunsTable rows={d.runs} onOpen={openRun} when={when} empty="No playbook runs yet. /foundry:run starts one." />}
      </Loader>
    </>
  )
}
