import { useRef, useState } from 'react'
import { Banner, Card, Progress, Stack } from '@ink/react'
import { api } from '../../api'
import { progressPct, progressText, usePoll } from '../../lib'
import { FindingsCard } from './FindingsCard'
import { Head } from './Head'
import { FinishCard, HistoryCard, OthersCard } from './next'
import { NotReadCard } from './NotReadCard'
import { PlanCard } from './PlanCard'
import { DIM, hidden } from './shared'
import type { Review } from './types'

/** The runs of the branch or PR/MR this review belongs to, when it is one of several. */
interface Runs { n: number; at: number; group: string }

/** The link back to the list and, for one of several runs, to all of them. */
function BackTo({ runs }: { runs: Runs | null }) {
  return (
    <Stack row gap={2} align="center" wrap>
      <a href="#/reviews">← Reviews</a>
      {runs && (
        <>
          <span style={DIM}>/</span>
          <a href={'#/reviews/runs/' + encodeURIComponent(runs.group)}>{'All ' + runs.n + ' runs'}</a>
          <span style={DIM}>{'Run ' + runs.at + ' of ' + runs.n}</span>
        </>
      )}
    </Stack>
  )
}

/** Everything under the head, by how the review ended up. */
function Body({ r, findingId, onShown, onReload }: { r: Review; findingId?: string; onShown: () => void; onReload: () => void }) {
  const [changes, setChanges] = useState(0)  // goes up with every call saved; the finish card refreshes by it
  if (r.status === 'running') {
    return (
      <Stack gap={4}>
        <Card>
          <Stack gap={2}>
            <Progress label={progressText(r) + '…'} value={progressPct(r) / 100} />
            <span style={DIM}>This page updates by itself as the review goes.</span>
          </Stack>
        </Card>
        {r.plan && <PlanCard plan={r.plan} />}
      </Stack>
    )
  }
  return (
    <Stack gap={4}>
      {r.status === 'failed' && (
        <Banner tone="bad">{'This review stopped' + (r.error ? ': ' + r.error : '; the Claude Code conversation it ran in says why.')}</Banner>
      )}
      {r.status === 'abandoned' && <Banner tone="bad">This review stopped reporting before it finished (its session probably ended).</Banner>}
      {r.plan && <PlanCard plan={r.plan} />}
      {r.status === 'done' && (
        <>
          <NotReadCard r={r} />
          <FindingsCard r={r} findingId={findingId} onShown={onShown} onChange={() => setChanges(n => n + 1)} />
          <FinishCard r={r} changes={changes} onReload={onReload} />
        </>
      )}
      {r.others && <OthersCard r={r} />}
      {r.history && (r.history.reports.length || r.history.posts.length) ? <HistoryCard r={r} /> : null}
      {r.history && !r.history.reports.length && !r.history.posts.length && r.history.error
        ? <Banner tone="bad">{'The reports and posts can’t be shown: ' + r.history.error}</Banner> : null}
    </Stack>
  )
}

/** A review: `#/reviews/<run-id>`, and `#/reviews/<run-id>/finding/<id>` opened on one finding. It reads the review
 *  every 3 seconds and draws again only when something that shows changed, so what is being typed is not lost. */
export function ReviewPage({ id, findingId }: { id: string; findingId?: string }) {
  const [r, setR] = useState<Review | null>(null)
  const [error, setError] = useState('')
  const [runs, setRuns] = useState<Runs | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [drawn, setDrawn] = useState(0)  // each redraw of the body starts it afresh from the review
  const lastKey = useRef('')
  const stopped = useRef(false)
  const wanted = useRef(findingId)  // the finding to open, once

  const load = () => {
    if (stopped.current) return
    api<Review>('api/review?id=' + encodeURIComponent(id)).then(d => {
      if (d.group_runs && d.group_runs.length > 1) {
        const n = d.group_runs.length
        setRuns(prev => prev || { n, at: n - d.group_runs!.indexOf(id), group: d.group || '' })
      }
      const key = JSON.stringify([d.status, d.phase, d.reviewers, d.counts, d.findings.length, hidden, d.outcome])
      if (key === lastKey.current) return
      lastKey.current = key
      setError('')
      setR(d)
      setDrawn(n => n + 1)
    }).catch((e: Error) => { stopped.current = true; setError(e.message) })  // an error stops the polling
  }
  usePoll(load, 3000)
  const reload = () => { lastKey.current = ''; load() }

  return (
    <Stack gap={4}>
      <BackTo runs={runs} />
      {error && <Banner tone="bad">{error}</Banner>}
      {r && <Head r={r} confirming={confirming} setConfirming={setConfirming} onReload={reload} />}
      {r && <Body key={drawn} r={r} findingId={wanted.current} onShown={() => { wanted.current = undefined }} onReload={reload} />}
    </Stack>
  )
}
