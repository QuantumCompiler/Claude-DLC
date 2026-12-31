import { Banner, Card, Mono, Stack } from '@ink/react'
import { DIM } from './shared'
import type { Review } from './types'

/** A list longer than this starts folded. */
const FOLD_OVER = 10

/** The changed files no reviewer read, every one by name, under why. Nothing when all were read. */
export function NotReadCard({ r }: { r: Review }) {
  const unread = r.unread || []
  if (!unread.length) return null
  const n = unread.length
  const all = r.files || n
  const reasons = new Map<string, string[]>()
  for (const x of unread) {
    const why = x.why || 'the hunter gave it to no reviewer'
    const names = reasons.get(why)
    if (names) names.push(x.path); else reasons.set(why, [x.path])
  }
  return (
    <Card title="Files not read">
      <Stack gap={3}>
        <Banner tone="warn">
          {'Not a complete review: ' + n + ' of ' + all + ' changed file' + (all === 1 ? '' : 's') + (n === 1 ? ' was' : ' were') + ' not read by any reviewer.'}
        </Banner>
        <details open={n <= FOLD_OVER}>
          <summary style={{ cursor: 'pointer' }}>{n + ' file name' + (n === 1 ? '' : 's')}</summary>
          <Stack gap={3} style={{ marginTop: 'var(--ink-space-2)' }}>
            {[...reasons].map(([why, names]) => (
              <Stack key={why} gap={1}>
                <span style={DIM}>{why + ' (' + names.length + ')'}</span>
                {names.map(p => <div key={p} style={{ overflowWrap: 'anywhere' }}><Mono>{p}</Mono></div>)}
              </Stack>
            ))}
          </Stack>
        </details>
      </Stack>
    </Card>
  )
}
