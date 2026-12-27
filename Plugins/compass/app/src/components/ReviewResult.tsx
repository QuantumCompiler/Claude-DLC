import { Badge, LevelBadge } from '@ink/react'
import type { Level, Review } from '../types'

const LEVELS: Level[] = ['critical', 'medium', 'low']

/** A spec's last review, the same in its row and above its findings. Only a finished review can look like a pass. */
export function ReviewResult({ review }: { review: Review }) {
  if (review.state === 'not-reviewed') return <Badge>Not reviewed</Badge>
  if (review.state === 'running') return <Badge tone="warn">Running, not finished</Badge>
  const { counts } = review
  if (review.state !== 'reviewed' || !counts) return <Badge tone="warn">Review did not finish</Badge>
  const found = LEVELS.filter(level => counts[level] > 0)
  if (found.length === 0) return <Badge tone="ok">No findings</Badge>
  return <span className="badges">{found.map(level => <LevelBadge key={level} level={level} count={counts[level]} />)}</span>
}
