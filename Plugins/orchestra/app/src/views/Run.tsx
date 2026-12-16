import { Button, RunReport, type RunData } from '@ink/react'
import { Loader } from '../Loader'
import { usePoll, when } from '../lib'

export function Run({ session, run }: { session: string; run: string }) {
  const state = usePoll<RunData>(`api/run?session=${encodeURIComponent(session)}&run=${encodeURIComponent(run)}`)
  return (
    <Loader state={state}>
      {d => <RunReport data={d} when={when} actions={<Button onClick={() => { location.hash = '#/runs' }}>All runs</Button>} />}
    </Loader>
  )
}
