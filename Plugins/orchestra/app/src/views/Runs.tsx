import { PageHeader, RunsTable, type RunRow } from '@ink/react'
import { Loader } from '../Loader'
import { runHref, usePoll, useScoped, when } from '../lib'

export type { RunRow }
export const openRun = (r: RunRow) => { location.hash = runHref(r) }

/** A flow's builds follow it, marked, so the list reads as a tree. */
function tree(rows: (RunRow & { parent?: string })[]): RunRow[] {
  const isChild = (r: { parent?: string }) => rows.some(p => p.kind === 'flow' && p.run === r.parent)
  return rows.filter(r => !isChild(r)).flatMap(r => [r, ...(r.kind !== 'flow' ? [] :
    rows.filter(c => c.parent === r.run).reverse().map(c => ({ ...c, title: `↳ ${c.title}` })))])
}

export function Runs() {
  const state = usePoll<{ runs: RunRow[] }>(useScoped('api/runs'))
  return (
    <>
      <PageHeader title="Runs" />
      <Loader state={state}>
        {d => <RunsTable rows={tree(d.runs)} onOpen={openRun} when={when} empty="No playbook runs yet. /foundry:run starts one." />}
      </Loader>
    </>
  )
}
