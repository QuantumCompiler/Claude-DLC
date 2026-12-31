import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { Badge, Banner, Button, Card, Code, Markdown, Mono, Segmented, Stack, type Tone } from '@ink/react'
import { api, apiPost, PHONE_RO, postEvent } from '../../api'
import { shortPath, when } from '../../lib'
import { Snippet } from './Snippet'
import { canPost, DECISION_LABELS, DIM, ERR, isHttp, OutLink, SPACER } from './shared'
import type { Bundle, History, Reply, Review, Thread } from './types'

/** The runs this page has already checked for replies, so a page that draws again does not ask again. */
const repliesChecked: Record<string, boolean> = {}

interface Viewing { n: number; loading?: boolean; error?: string; mode?: 'rendered' | 'source'; markdown?: string; path?: string }

const GOOD: CSSProperties = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }
const BOX: CSSProperties = { borderTop: 'var(--ink-border) solid var(--ink-line)', paddingTop: 'var(--ink-space-2)' }
const SUMMARY: CSSProperties = { cursor: 'pointer' }

const plural = (n: number, w: string): string => n + ' ' + w + (n === 1 ? '' : 's')
const repliesText = (n: number): string => (n === 1 ? '1 reply' : n + ' replies')
const lines = (t: Thread): string => (t.start_line && t.start_line !== t.line ? 'lines ' + t.start_line + '–' : 'line ') + t.line
const replyCount = (b: Bundle): number => (b.summary_replies || []).length + b.threads.reduce((a, t) => a + (t.replies || []).length, 0)
const decisionTone = (d: string): Tone => (d === 'approve' ? 'ok' : d === 'request_changes' ? 'warn' : 'neutral')

/** The replies people left on the PR/MR. */
function Replies({ list }: { list: Reply[] }) {
  return (
    <Stack gap={2}>
      {list.map((x, i) => (
        <div key={i} style={{ ...BOX, marginLeft: 'var(--ink-space-4)' }}>
          <Stack row gap={2} align="center">
            <strong>{'@' + x.author}</strong>
            {x.at ? <span style={DIM}>{when(x.at)}</span> : null}
            <span style={SPACER} />
            {isHttp(x.url) && <OutLink href={x.url}>open</OutLink>}
          </Stack>
          <Markdown text={x.body} />
        </div>
      ))}
    </Stack>
  )
}

function SummarySec({ b }: { b: Bundle }) {
  const nr = (b.summary_replies || []).length
  return (
    <details open data-sec style={BOX}>
      <summary style={SUMMARY}>
        <Stack row gap={2} align="center" style={{ display: 'inline-flex' }}>
          <strong>{b.kind === 'post' ? 'Review comment' : 'Summary'}</strong>
          {nr > 0 && <Badge tone="ok">{repliesText(nr)}</Badge>}
        </Stack>
      </summary>
      <Stack gap={2} style={{ marginTop: 'var(--ink-space-2)' }}>
        <Markdown text={b.summary || '_No summary._'} />
        {nr > 0 && (
          <>
            <span style={DIM}>{b.forge === 'github' ? 'Written on the PR’s conversation after this post:' : 'Replies:'}</span>
            <Replies list={b.summary_replies!} />
          </>
        )}
      </Stack>
    </details>
  )
}

function ThreadSec({ t, b }: { t: Thread; b: Bundle }) {
  const nr = (t.replies || []).length
  return (
    <details data-sec style={BOX}>
      <summary style={SUMMARY}>
        <Stack row gap={2} align="center" wrap style={{ display: 'inline-flex' }}>
          {t.level && <span aria-hidden style={{ display: 'inline-block', width: 'var(--ink-space-2)', height: 'var(--ink-space-2)', borderRadius: 'var(--ink-radius-pill)', background: 'var(--ink-level-' + t.level + ')' }} />}
          <strong>{t.title}</strong>
          <Mono>{t.path}</Mono>
          <span style={DIM}>{lines(t)}</span>
          {b.kind === 'post'
            ? <Badge tone={nr ? 'ok' : 'neutral'}>{nr ? repliesText(nr) : 'no replies'}</Badge>
            : <Badge tone={t.posted ? 'ok' : 'neutral'}>{t.posted ? 'posted' : 'not posted'}</Badge>}
        </Stack>
      </summary>
      <Stack gap={2} style={{ marginTop: 'var(--ink-space-2)' }}>
        <Snippet sn={t.snippet} from={t.start_line || t.line} to={t.line} />
        <Markdown text={t.body} />
        {nr > 0 && <Replies list={t.replies!} />}
      </Stack>
    </details>
  )
}

/** A Markdown file that was exported, rendered or as source. */
function MdViewer({ v, onClose }: { v: Viewing; onClose: () => void }) {
  const [mode, setMode] = useState<'rendered' | 'source'>('rendered')
  const [copied, setCopied] = useState(false)
  return (
    <div data-md-viewer style={BOX}>
      <Stack gap={2}>
        <Stack row gap={2} align="center" wrap>
          <strong>Markdown file</strong>
          {v.path && <Mono>{shortPath(v.path)}</Mono>}
          <span style={SPACER} />
          {v.markdown !== undefined && (
            <>
              <Segmented label="Show the file as" value={mode} onChange={m => setMode(m as 'rendered' | 'source')}
                options={[{ value: 'rendered', label: 'Rendered' }, { value: 'source', label: 'Source' }]} />
              <Button size="s" onClick={() => { navigator.clipboard.writeText(v.markdown!).then(() => setCopied(true)) }}>{copied ? 'Copied' : 'Copy'}</Button>
            </>
          )}
          <Button size="s" onClick={onClose}>Close</Button>
        </Stack>
        {v.loading ? <span style={DIM}>Loading…</span>
          : v.error ? <span style={ERR}>{v.error}</span>
          : mode === 'source' ? <Code text={v.markdown || ''} label="Markdown source" />
          : <Markdown text={v.markdown || ''} />}
      </Stack>
    </div>
  )
}

/** The Export Markdown and Post buttons under the latest report. */
function Actions({ r, g, hist, onExport }: { r: Review; g: Bundle; hist: History; onExport: () => Promise<void> }) {
  const [line, setLine] = useState<{ text: string; bad: boolean } | null>(null)
  const [exporting, setExporting] = useState(false)
  const [sending, setSending] = useState(false)
  const target = (r.post && r.post.label) || 'the PR/MR'
  const possible = canPost(r)
  const check = g.post || { ok: false }
  const why = !possible ? 'Posting isn’t possible: ' + ((r.post && r.post.why_not) || 'no PR/MR') + '.'
    : !check.ok ? 'Posting is blocked: ' + (check as { why?: string }).why + '. Add findings that weren’t posted, then generate a fresh report.' : ''
  const n = ((check as { new?: unknown[] }).new || []).length
  const shortTarget = target.replace(/ for .*$/, '')
  const act = g.decision === 'approve' ? ' and approve' : g.decision === 'request_changes' ? ' and request changes' : ''
  const label = n ? 'Post ' + n + (hist.posts.length ? ' new' : '') + ' comment' + (n === 1 ? '' : 's') + act + ' to ' + shortTarget
    : 'Post the review' + act + ' to ' + shortTarget

  const exportMd = () => {
    setExporting(true)
    apiPost('api/review/export', { id: r.run_id }).then(onExport)
      .catch((e: Error) => setLine({ text: 'Not exported: ' + e.message, bad: true }))
      .finally(() => setExporting(false))
  }
  const send = () => {
    setSending(true)
    postEvent({ kind: 'send_review', id: r.run_id }).then(() => {
      setLine({ text: 'Sent to your Claude Code conversation: it shows the draft and waits for your yes.', bad: false })
    }).catch((e: Error) => { setSending(false); setLine({ text: 'Not sent: ' + e.message, bad: true }) })
  }
  const text = line ? line.text : why || 'Posting goes through your Claude Code conversation: it shows the draft and posts only when you say yes.'
  return (
    <Stack row gap={3} align="center" wrap style={BOX}>
      <span style={line ? (line.bad ? ERR : GOOD) : why ? ERR : GOOD}>{text}</span>
      <span style={SPACER} />
      <Button disabled={exporting} onClick={exportMd}>Export Markdown</Button>
      <Button variant={r.final && r.final.fresh ? 'primary' : 'secondary'} busy={sending} disabled={!possible || !check.ok || sending} onClick={send}>{label + '…'}</Button>
    </Stack>
  )
}

/** One report or post: its facts, its markdown files, the summary and one fold per finding. */
function BundleView({ r, b, hist, viewing, onView, onClose, checking, checkMsg, onCheck, onExport }: {
  r: Review
  b: Bundle
  hist: History
  viewing: Viewing | null
  onView: (n: number) => void
  onClose: () => void
  checking: boolean
  checkMsg: string
  onCheck: () => void
  onExport: () => Promise<void>
}) {
  const [expanded, setExpanded] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  if (b.error) return <span style={ERR}>{'This report can’t be shown: ' + b.error}</span>
  const latest = b.kind === 'report' && b === hist.reports[0]
  const bits: string[] = []
  if (b.kind === 'report') {
    bits.push('generated ' + when(b.at))
    bits.push(plural(b.added, 'finding') + ': ' + b.threads.length + ' on changed lines' + (b.outside.length ? ', ' + b.outside.length + ' in the summary' : ''))
    if (b.posts && b.posts.length) bits.push('posted as ' + b.posts.map(n => 'post ' + n).join(', '))
    if (b.exports && b.exports.length) bits.push('exported as Markdown ' + (b.exports.length === 1 ? 'once' : b.exports.length + ' times'))
  } else {
    bits.push('posted ' + when(b.at))
    if (b.report) bits.push('from report ' + b.report)
    bits.push(plural(b.threads.length, 'thread'))
    const nr = replyCount(b)
    bits.push(nr ? repliesText(nr) : 'no replies')
  }
  const toggle = () => {
    const open = !expanded
    box.current?.querySelectorAll<HTMLDetailsElement>('details[data-sec]').forEach(x => { x.open = open })
    setExpanded(open)
  }
  return (
    <div ref={box}>
      <Stack gap={3}>
        <Stack row gap={2} align="center" wrap>
          <Badge tone={decisionTone(b.decision)}>{DECISION_LABELS[b.decision] || b.decision}</Badge>
          <span style={DIM}>{bits.join(' · ')}</span>
          <span style={SPACER} />
          {b.kind === 'post' && isHttp(b.url) && <OutLink href={b.url}>{'Open on ' + (b.forge === 'gitlab' ? 'GitLab' : 'GitHub')}</OutLink>}
        </Stack>
        {!PHONE_RO && latest && b.fresh === false && <Banner tone="warn">Your choices changed since this report. Generate a fresh report above to include them.</Banner>}
        {b.kind === 'post' && b.legacy && <span style={DIM}>Posted before reports were kept: what went out, as recorded then.</span>}
        {b.kind === 'report' && b.exports && b.exports.length > 0 && (
          <>
            <Stack row gap={2} align="center" wrap>
              <span style={DIM}>Markdown files:</span>
              {b.exports.slice().reverse().map(e => e.exists
                ? <Button key={e.n} size="s" onClick={() => (viewing && viewing.n === e.n ? onClose() : onView(e.n))}>{(viewing && viewing.n === e.n ? '▾ ' : '') + 'View · ' + when(e.at)}</Button>
                : <Button key={e.n} size="s" disabled title={e.path + ' is no longer there'}>{'Gone · ' + when(e.at)}</Button>)}
            </Stack>
            {viewing && b.exports.some(e => e.n === viewing.n) && <MdViewer key={viewing.n + String(!!viewing.loading)} v={viewing} onClose={onClose} />}
          </>
        )}
        <Stack row gap={2} align="center" wrap>
          <Button variant="quiet" size="s" onClick={toggle}>{expanded ? 'Collapse all' : 'Expand all'}</Button>
          {b.kind === 'post' && (
            <>
              <span style={SPACER} />
              <span style={DIM}>{checkMsg || (b.replies_at ? 'Replies checked ' + when(b.replies_at) : 'Replies not checked yet')}</span>
              {!PHONE_RO && <Button disabled={checking} busy={checking} onClick={onCheck}>{checking ? 'Checking…' : 'Check for replies'}</Button>}
            </>
          )}
        </Stack>
        <SummarySec b={b} />
        {b.threads.map((t, i) => <ThreadSec key={i} t={t} b={b} />)}
        {!PHONE_RO && latest && <Actions r={r} g={b} hist={hist} onExport={onExport} />}
      </Stack>
    </div>
  )
}

/** Reports and posts, in one card: every generated report and every post to the PR/MR, newest first, each shown the
 *  same way (a summary and one thread per finding, each folded) so you can look back at any of them. A post's threads
 *  carry the replies people left; the latest report has Export Markdown and Post. */
export function HistoryCard({ r }: { r: Review }) {
  const [hist, setHist] = useState<History>(r.history || { reports: [], posts: [] })
  const [tab, setTab] = useState<'reports' | 'posts'>(hist.reports.length ? 'reports' : 'posts')
  const [pick, setPick] = useState({ reports: 0, posts: 0 })
  const [checking, setChecking] = useState(false)
  const [checkMsg, setCheckMsg] = useState('')
  const [viewing, setViewing] = useState<Viewing | null>(null)
  const card = useRef<HTMLDivElement>(null)
  const histRef = useRef(hist)
  histRef.current = hist

  const refreshHistory = (): Promise<History> =>
    api<Review>('api/review?id=' + encodeURIComponent(r.run_id)).then(full => {
      const h = full.history || histRef.current
      histRef.current = h
      r.history = h
      setHist(h)
      return h
    })

  // Shows Markdown file n inside the report it was made from.
  const openExportIn = (h: History, n: number) => {
    let rep: number | null = null
    h.reports.forEach((b, i) => { (b.exports || []).forEach(e => { if (e.n === n) rep = i }) })
    if (rep === null) return
    setTab('reports')
    setPick(p => ({ ...p, reports: rep as number }))
    setViewing({ n, loading: true })
    api<{ markdown: string; path?: string }>('api/review/markdown?id=' + encodeURIComponent(r.run_id) + '&n=' + n).then(d => {
      setViewing({ n, mode: 'rendered', ...d })
      setTimeout(() => document.querySelector('#history-card [data-md-viewer]')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 0)
    }).catch((e: Error) => setViewing({ n, error: e.message }))
  }
  const openExport = (n: number) => openExportIn(histRef.current, n)

  // The metadata's "View" button finds this card by its id and calls this.
  const latestOpen = useRef(openExport)
  latestOpen.current = openExport
  useEffect(() => {
    const el = document.getElementById('history-card') as (HTMLElement & { openExport?: (n: number) => void }) | null
    if (el) el.openExport = (n: number) => latestOpen.current(n)
    return () => { if (el) delete el.openExport }
  }, [])

  const checkReplies = () => {
    setChecking(true); setCheckMsg('')
    apiPost<{ fetched?: unknown }>('api/review/replies', { id: r.run_id }).then(d =>
      refreshHistory().then(() => { setChecking(false); setCheckMsg(d.fetched ? '' : 'No replies yet') })
    ).catch((e: Error) => { setChecking(false); setCheckMsg('Couldn’t check: ' + e.message) })
  }

  // Replies come from the PR/MR: check once when the page opens, if not checked in the last 10 minutes.
  useEffect(() => {
    const lastCheck = hist.posts.reduce((a, p) => Math.max(a, p.replies_at || 0), 0)
    if (!PHONE_RO && hist.posts.length && !repliesChecked[r.run_id] && Date.now() / 1000 - lastCheck > 600) {
      repliesChecked[r.run_id] = true
      checkReplies()
    }
  }, [])  // eslint-disable-line react-hooks/exhaustive-deps

  const list = hist[tab]
  const idx = pick[tab] >= list.length ? 0 : pick[tab]
  const navLabel = (b: Bundle): string => b.kind === 'report'
    ? 'Report ' + b.n + (b === hist.reports[0] ? ' · latest' : '')
    : (b.legacy ? 'Earlier post' : 'Post ' + b.n) + ' · ' + when(b.at)
  const exported = () => refreshHistory().then(h => {
    const mine = (h.reports[0] && h.reports[0].exports) || []
    if (mine.length) openExportIn(h, mine[mine.length - 1].n)
  })

  return (
    <Card id="history-card" title="Reports and posts"
      aside={<Segmented label="Reports or posts" value={tab} onChange={v => setTab(v as 'reports' | 'posts')}
        options={[{ value: 'reports', label: 'Reports (' + hist.reports.length + ')' }, { value: 'posts', label: 'Previous posts (' + hist.posts.length + ')' }]} />}>
      <div ref={card}>
        <Stack gap={3}>
          {!list.length
            ? <span style={DIM}>{tab === 'reports' ? 'No report generated yet.' : 'Nothing posted to the PR/MR yet.'}</span>
            : (
              <>
                <div style={{ overflowX: 'auto' }}>
                  <Segmented label={tab === 'reports' ? 'Reports' : 'Posts'} value={String(idx)} onChange={v => setPick({ ...pick, [tab]: Number(v) })}
                    options={list.map((b, i) => ({ value: String(i), label: navLabel(b) }))} />
                </div>
                <BundleView key={tab + idx} r={r} b={list[idx]} hist={hist} viewing={viewing} onView={openExport} onClose={() => setViewing(null)}
                  checking={checking} checkMsg={checkMsg} onCheck={checkReplies} onExport={exported} />
              </>
            )}
        </Stack>
      </div>
    </Card>
  )
}
