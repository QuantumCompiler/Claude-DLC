import { useEffect, useState } from 'react'
import { PageHeader, Stack, type RunRow } from '@ink/react'
import { api } from '../api'
import { withProject } from '../project'
import { usePoll } from '../lib'
import { Inbox } from './home/Inbox'
import { Latest, LatestBuild } from './home/Latest'
import { RecentRuns } from './home/RecentRuns'
import { Running } from './home/Running'
import { Search } from './home/Search'
import { Starter } from './home/Starter'
import { Tiles } from './home/Tiles'
import type { ReviewRow, ReviewsAnswer, RunningRow, StarterAnswer } from './home/types'

/** Home: the starter banner, the search, what is running, the review requests, the tiles, the latest review and the recent implementations. */
export function Home({ onInbox }: { onInbox: (n: number) => void }) {
  const [starter, setStarter] = useState<StarterAnswer | null>(null)
  const [searching, setSearching] = useState(false)
  const [running, setRunning] = useState<RunningRow[] | null>([])
  const [latest, setLatest] = useState<ReviewRow | null>(null)
  const [builds, setBuilds] = useState<RunRow[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    let current = true
    api<StarterAnswer>('api/starter').then(d => { if (current && d.needed) setStarter(d) }).catch(() => {})
    return () => { current = false }
  }, [])

  // The reviews, every 3 s. After an error the running ones are cleared; the latest stays.
  usePoll(() => {
    api<ReviewsAnswer>(withProject('api/reviews')).then(d => {
      const mine = d.reviews  // already only the picked project's
      setError('')
      setRunning(d.running)
      setLatest(mine[0] || null)
    }).catch((e: Error) => {
      setRunning(null)
      setError(e.message)
    })
  }, 3000)

  usePoll(() => {
    api<{ runs: RunRow[] }>(withProject('api/implementations')).then(d => setBuilds(d.runs)).catch(() => setBuilds([]))
  }, 3000)

  return (
    <Stack gap={5}>
      <PageHeader title="Foundry"
        subtitle="Implements changes on Orchestra’s engine, and reviews branches, PRs and MRs." />
      {starter && <Starter starter={starter} />}
      <Search onSearching={setSearching} />
      {!searching && (
        <>
          <Running rows={running} builds={builds.filter(b => b.running)} error={error} newPrimary={!starter} />
          <Inbox onCount={onInbox} />
          <Tiles />
          {latest && <Latest review={latest} />}
          {builds[0] && !builds[0].running && <LatestBuild run={builds[0]} />}
          {builds.length > 0 && <RecentRuns rows={builds} />}
        </>
      )}
    </Stack>
  )
}
