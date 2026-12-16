import { LevelBadge, RunResult, type RunRow } from '@ink/react'
import { runHash } from '../Builds'
import { LEVELS, STATUS, when, whenIso } from '../../lib'
import { LinkCard } from './LinkCard'
import type { ReviewRow } from './types'

/** The newest review of the repository this session is in. */
export function Latest({ review }: { review: ReviewRow }) {
  const counts = review.status === 'done' ? review.counts : undefined
  return (
    <LinkCard href={'#/reviews/' + review.run_id}
      title={review.what.title + (review.what.subtitle ? ' — ' + review.what.subtitle : '')}
      subtitle={'Latest review here · ' + when(review.started_at)}>
      {counts
        ? <div style={{ display: 'flex', gap: 'var(--ink-space-2)', flexWrap: 'wrap' }}>
            {LEVELS.map(([level]) => <LevelBadge key={level} level={level} count={counts[level] || 0} />)}
          </div>
        : <span style={{ color: 'var(--ink-text-dim)' }}>{STATUS[review.status] || review.status}</span>}
    </LinkCard>
  )
}

/** The newest build or port. */
export function LatestBuild({ run }: { run: RunRow }) {
  return (
    <LinkCard href={runHash(run)} title={run.title} subtitle={'Latest build · ' + whenIso(run.started)}>
      <div style={{ display: 'flex', gap: 'var(--ink-space-2)' }}><RunResult result={run.result} /></div>
    </LinkCard>
  )
}
