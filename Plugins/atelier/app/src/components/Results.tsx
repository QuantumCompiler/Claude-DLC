import { Badge, Card, LevelBadge, Stack } from '@ink/react'
import type { Counts, Finding, Level, Result } from '../types'

const LEVELS: Level[] = ['critical', 'medium', 'low']

export function CountBadges({ counts }: { counts: Counts }) {
  return (
    <span className="badges">
      {LEVELS.filter(level => counts[level] > 0).map(level => <LevelBadge key={level} level={level} count={counts[level]} />)}
    </span>
  )
}

/** A review's result. Only a finished review can look like a pass. */
export function ResultBadge({ result }: { result: Result }) {
  if (result.state === 'running') return <Badge tone="warn">Did not finish (running)</Badge>
  if (result.state === 'unfinished') return <Badge tone="warn">Did not finish</Badge>
  if (result.state !== 'reviewed' || !result.counts) return <Badge tone="warn">Cannot be told</Badge>
  if (LEVELS.every(level => result.counts?.[level] === 0)) return <Badge tone="ok">No findings</Badge>
  return <CountBadges counts={result.counts} />
}

export function Findings({ findings }: { findings: Finding[] }) {
  return (
    <>
      {findings.map((f, i) => (
        <Card key={i} className="document">
          <Stack gap={2}>
            <div><LevelBadge level={f.level} /></div>
            <h3>{f.title}</h3>
            {f.file && (
              <p className="path">
                {f.file}
                {f.start_line !== null && `:${f.start_line}`}
                {f.end_line !== null && f.end_line !== f.start_line && `-${f.end_line}`}
              </p>
            )}
            {f.blurb && <p>{f.blurb}</p>}
            {f.fix && <p><strong>Fix:</strong> {f.fix}</p>}
          </Stack>
        </Card>
      ))}
    </>
  )
}
