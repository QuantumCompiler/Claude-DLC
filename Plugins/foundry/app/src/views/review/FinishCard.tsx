import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { Badge, Button, Card, Segmented, Stack, TextArea } from '@ink/react'
import { api, apiPost, PHONE_RO, postEvent } from '../../api'
import { DECISION_LABELS, DIM, ERR, SPACER } from './shared'
import type { Review, ReviewChoices } from './types'

const STAGE: Record<string, number> = { summary: 0, decision: 1, ready: 2 }
const GOOD: CSSProperties = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-ok)' }
const DOT: CSSProperties = { display: 'inline-block', width: 'var(--ink-space-2)', height: 'var(--ink-space-2)', borderRadius: 'var(--ink-radius-pill)', marginRight: 'var(--ink-space-2)' }

/** One step: its number, its title and what is in it. */
function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <Stack gap={2}>
      <Stack row gap={2} align="center"><Badge>{String(n)}</Badge><strong>{title}</strong></Stack>
      {children}
    </Stack>
  )
}

/** Generate report, in three steps that open one after another: your summary, your decision, then generate the report
 *  (or save the review for later). The report freezes all of it; Markdown and posting come from it. */
export function FinishCard({ r, changes, onReload }: { r: Review; changes: number; onReload: () => void }) {
  const gitlab = (r.inputs && r.inputs.forge) === 'gitlab'
  const [review, setReview] = useState<ReviewChoices>({ decision: 'comment', comment: '', stage: 'summary', ...(r.review || {}) })
  const [text, setText] = useState(review.comment || '')
  const [status, setStatus] = useState('')
  const [decisionErr, setDecisionErr] = useState('')
  const [fresh, setFresh] = useState(r.final ? !!r.final.fresh : false)
  const [msg, setMsg] = useState<{ text: string; kind: 'good' | 'bad' } | null>(null)
  const [laterBusy, setLaterBusy] = useState(false)
  const [genBusy, setGenBusy] = useState(false)
  const hasReport = !!(r.final && r.final.n)
  const reviewRef = useRef(review)
  const textRef = useRef(text)
  const typing = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const checking = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  useEffect(() => () => { clearTimeout(typing.current); clearTimeout(checking.current) }, [])

  // Whether the latest report still matches your choices, after any change.
  const recheck = () => {
    if (!hasReport) return
    clearTimeout(checking.current)
    checking.current = setTimeout(() => {
      api<Review>('api/review?id=' + encodeURIComponent(r.run_id)).then(d => setFresh(!!(d.final && d.final.fresh))).catch(() => {})
    }, 400)
  }
  useEffect(() => { if (changes) recheck() }, [changes])  // eslint-disable-line react-hooks/exhaustive-deps

  const saveReview = (change: Partial<ReviewChoices>) =>
    apiPost<{ review: Partial<ReviewChoices> }>('api/review/decision', { id: r.run_id, ...change }).then(d => {
      const next = { ...reviewRef.current, ...d.review }
      reviewRef.current = next
      r.review = next
      setReview(next)
      recheck()
      return next
    })

  const saveComment = () => {
    clearTimeout(typing.current)
    const value = textRef.current
    if (value === (reviewRef.current.comment || '')) return
    setStatus('Saving…')
    saveReview({ comment: value }).then(() => setStatus('Saved')).catch((e: Error) => setStatus('Not saved: ' + e.message))
  }

  const at = STAGE[review.stage] || 0
  const tri = r.triage || {}
  const added = r.findings.filter(x => tri[x.id] && tri[x.id].added)
  const owed = added.filter(x => { const c = tri[x.id]; return (c.custom === false || c.write !== 'typed') && !c.model })
  const primary = !(hasReport && fresh)  // once a fresh report is there, posting it is the one primary

  const later = () => {
    setLaterBusy(true)
    apiPost('api/review/save', { id: r.run_id })
      .then(() => setMsg({ text: 'Saved. Your choices stay with this review: open it from Reviews any time to generate the report.', kind: 'good' }))
      .catch((e: Error) => { setLaterBusy(false); setMsg({ text: 'Not saved: ' + e.message, kind: 'bad' }) })
  }
  const generate = () => {
    setGenBusy(true)
    apiPost<{ needs_claude?: unknown[]; to_decide?: unknown[] }>('api/review/generate', { id: r.run_id }).then(d => {
      if (d.needs_claude) {
        return postEvent({ kind: 'send_review', id: r.run_id, what: 'report' }).then(() => {
          const nd = (d.to_decide || []).length
          const nw = d.needs_claude!.length - nd
          const doing = [nd ? 'deciding ' + nd + ' finding' + (nd === 1 ? '' : 's') + ' left to it' : '', nw ? 'writing ' + nw + ' comment' + (nw === 1 ? '' : 's') : ''].filter(Boolean).join(' and ')
          setMsg({ text: 'Claude is ' + doing + ' in your Claude Code conversation, then generates the report. It shows up here when it’s ready.', kind: 'good' })
        })
      }
      onReload()
    }).catch((e: Error) => { setGenBusy(false); setMsg({ text: 'Not generated: ' + e.message, kind: 'bad' }) })
  }

  const chosen = at >= 2 ? review.decision : ''
  const note = msg ? msg.text
    : hasReport ? (fresh ? 'Report ' + r.final!.n + ' already has these choices; you can still generate a fresh one.' : 'Your choices changed since report ' + r.final!.n + '.')
    : 'Nothing leaves this app until you export or post a generated report.'

  // Look only: what was written and decided is read; nothing is filled in or generated here.
  if (PHONE_RO) {
    const decided = review.stage === 'ready' ? DECISION_LABELS[review.decision] : ''
    return review.comment || decided ? (
      <Card id="finish-card" title="Summary and decision">
        <Stack gap={2}>
          {review.comment && <div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{review.comment}</div>}
          {decided && <span style={DIM}>{'Decision: ' + decided}</span>}
        </Stack>
      </Card>
    ) : null
  }

  return (
    <Card id="finish-card" title="Generate report"
      aside={<Badge tone={hasReport && fresh ? 'ok' : 'neutral'}>{!hasReport ? 'no report yet' : fresh ? 'report ' + r.final!.n + ' is up to date' : 'changed since report ' + r.final!.n}</Badge>}>
      <Stack gap={4}>
        <span style={DIM}>Your summary, your decision and the findings you added become the report. The Markdown file and the PR/MR comments are made from a generated report.</span>

        <Step n={1} title="Summary">
          <TextArea rows={3} maxLength={4000} value={text} aria-label="Summary for the report"
            placeholder="What the report should say overall: the general comments that open it, before the findings. Optional."
            onChange={e => {
              setText(e.target.value); textRef.current = e.target.value
              setStatus(''); clearTimeout(typing.current); typing.current = setTimeout(saveComment, 700)
            }}
            onBlur={saveComment} />
          <Stack row gap={2} align="center">
            <span style={DIM}>{status}</span>
            <span style={SPACER} />
            {at === 0 && (
              <Button variant={primary ? 'primary' : 'secondary'} onClick={() => {
                saveComment()
                saveReview({ stage: 'decision' }).catch((e: Error) => setStatus(e.message))
              }}>{text.trim() ? 'Continue' : 'Continue without a summary'}</Button>
            )}
          </Stack>
        </Step>

        {at >= 1 && (
          <Step n={2} title="Decision">
            <Stack row gap={3} align="center" wrap>
              <Segmented label="Decision" value={chosen} options={Object.keys(DECISION_LABELS).map(v => ({ value: v, label: DECISION_LABELS[v] }))}
                onChange={v => { setDecisionErr(''); saveReview({ decision: v, stage: 'ready' }).catch((e: Error) => setDecisionErr(e.message)) }} />
              {decisionErr
                ? <span style={ERR}>{decisionErr}</span>
                : <span style={DIM}>{chosen === '' ? 'Pick one to go on.'
                  : chosen === 'request_changes' && gitlab ? 'On GitLab, posting opens the summary with “Changes requested.”, since that state can’t be set from here.'
                  : 'Goes with the report however you use it: kept here, as Markdown, or posted.'}</span>}
            </Stack>
          </Step>
        )}

        {at >= 2 && (
          <Step n={3} title="Generate the report">
            {added.length > 0 ? (
              <>
                <span style={DIM}>{added.length + ' finding' + (added.length === 1 ? '' : 's') + ' in the report' + (owed.length ? '; Claude writes ' + owed.length + ' of the comments when you generate it, in your Claude Code conversation.' : '.')}</span>
                <ul style={{ margin: 0, paddingLeft: 'var(--ink-space-5)' }}>
                  {added.map(x => (
                    <li key={x.id}><span aria-hidden style={{ ...DOT, background: 'var(--ink-level-' + x.level + ')' }} />{x.title}</li>
                  ))}
                </ul>
              </>
            ) : <span style={DIM}>No findings added: the report carries your summary and decision only. Add findings above to include them.</span>}
            <Stack row gap={3} align="center" wrap>
              <span style={msg ? (msg.kind === 'bad' ? ERR : GOOD) : DIM}>{note}</span>
              <span style={SPACER} />
              <Button disabled={laterBusy} onClick={later}>Save for later</Button>
              <Button variant={primary ? 'primary' : 'secondary'} busy={genBusy} disabled={genBusy} onClick={generate}>
                {hasReport ? 'Generate a fresh report' : 'Generate report'}
              </Button>
            </Stack>
          </Step>
        )}
      </Stack>
    </Card>
  )
}
