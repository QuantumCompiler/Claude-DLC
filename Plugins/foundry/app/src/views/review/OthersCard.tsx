import { Badge, Card, Markdown, Mono, Stack, type Tone } from '@ink/react'
import { DIM, ERR, isHttp, OutLink, SPACER } from './shared'
import type { Review } from './types'

const VERDICT: Record<string, string> = { valid: 'Valid', partly: 'Partly valid', not_valid: 'Not valid', unclear: 'Unclear' }
const TONE: Record<string, Tone> = { valid: 'ok', partly: 'warn', not_valid: 'bad', unclear: 'neutral' }

/** Other people's PR/MR comments, read for this review, each with the judge's verdict when it judged them. */
export function OthersCard({ r }: { r: Review }) {
  const o = r.others
  if (!o) return null
  const comments = o.comments || []
  const judged = !!o.judged
  return (
    <Card>
      <details open={judged}>
        <summary style={{ cursor: 'pointer', fontSize: 'var(--ink-text-m)', fontWeight: 'var(--ink-weight-strong)' }}>
          {(judged ? 'Other people’s comments, judged' : 'Other people’s comments') + ' (' + comments.length + ')'}
        </summary>
        <Stack gap={3} style={{ marginTop: 'var(--ink-space-3)' }}>
          {o.error ? <span style={ERR}>{'Couldn’t read them: ' + o.error}</span> : (
            <>
              {judged ? (
                <Stack row gap={2} wrap>
                  {['valid', 'partly', 'not_valid', 'unclear'].map(v => {
                    const n = comments.filter(c => c.judgment && c.judgment.verdict === v).length
                    return n ? <Badge key={v} tone={TONE[v]}>{n + ' ' + VERDICT[v].toLowerCase()}</Badge> : null
                  })}
                </Stack>
              ) : <span style={DIM}>{o.mode === 'judge' ? 'Not judged yet.' : 'Read by the reviewers as context.'}</span>}
              {!comments.length && <span style={DIM}>Nobody else had commented.</span>}
              {comments.map((c, i) => (
                <details key={i} open={!!(c.judgment && c.judgment.verdict !== 'valid')}
                  style={{ marginLeft: c.reply_to ? 'var(--ink-space-5)' : undefined, borderTop: 'var(--ink-border) solid var(--ink-line)', paddingTop: 'var(--ink-space-2)' }}>
                  <summary style={{ cursor: 'pointer' }}>
                    <Stack row gap={2} align="center" wrap style={{ display: 'inline-flex' }}>
                      <strong>{'@' + (c.author || 'someone')}</strong>
                      {c.path ? <Mono>{c.path + (c.line ? ':' + c.line : '')}</Mono> : <span style={DIM}>{c.reply_to ? 'reply' : 'on the conversation'}</span>}
                      <span style={DIM}>{(c.body || '').replace(/\s+/g, ' ').slice(0, 80)}</span>
                      <span style={SPACER} />
                      {c.judgment && <Badge tone={TONE[c.judgment.verdict] || 'neutral'}>{VERDICT[c.judgment.verdict] || c.judgment.verdict}</Badge>}
                    </Stack>
                  </summary>
                  <Stack gap={2} style={{ marginTop: 'var(--ink-space-2)' }}>
                    <Markdown text={c.body || ''} />
                    {isHttp(c.url) && <span><OutLink href={c.url}>Open on the PR/MR</OutLink></span>}
                    {c.judgment && c.judgment.reason && <div><strong>Judge: </strong>{c.judgment.reason}</div>}
                  </Stack>
                </details>
              ))}
            </>
          )}
        </Stack>
      </details>
    </Card>
  )
}
