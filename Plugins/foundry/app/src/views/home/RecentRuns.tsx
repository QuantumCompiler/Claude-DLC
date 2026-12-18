import { RunsList, Section, type RunRow } from '@ink/react'
import { openRun } from '../Builds'

/** The implementations as Recent (today or running) and Previous (closed), without the filter tabs. */
export function RecentRuns({ rows }: { rows: RunRow[] }) {
  return (
    <Section title="Recent implementations">
      <RunsList rows={rows} onOpen={openRun} storageKey="foundry-home" tabs={false} previousOpen={false}
        empty="No implementations yet." />
    </Section>
  )
}
