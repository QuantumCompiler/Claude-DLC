import { useState, type ReactNode } from 'react'
import { Badge, Button, Card, Mono, Stack } from '@ink/react'
import { apiPost, PHONE_RO } from '../../api'
import { shortPath, STATUS, took, when } from '../../lib'
import { DECISION_LABELS, DIM, ERR, OutLink } from './shared'
import type { Meta, Review } from './types'

const people = (list?: string[]): string | null => (list && list.length ? list.map(x => '@' + x).join(', ') : null)

const plural = (n: number, word: string): string => n + ' ' + word + (n === 1 ? '' : 's')

/** A branch and, when known, the commit it was at. */
function Commit({ name, sha }: { name?: string; sha?: string }) {
  return <span><Mono>{name || '?'}</Mono>{sha ? <span style={DIM}>{' at ' + String(sha).slice(0, 8)}</span> : null}</span>
}

/** The clone the review made, with the button that deletes it. */
function CloneRow({ r, onReload }: { r: Review; onReload: () => void }) {
  const clone = r.meta!.clone!
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const remove = () => {
    setBusy(true)
    apiPost('api/review/delete-clone', { id: r.run_id }).then(onReload)
      .catch((e: Error) => { setBusy(false); setErr('Not deleted: ' + e.message) })
  }
  if (!clone.there) return <span style={DIM}>{clone.keep ? 'deleted' : 'deleted after the review'}</span>
  return (
    <Stack row gap={2} align="center" wrap>
      <Mono>{shortPath(clone.path)}</Mono>
      {!PHONE_RO && r.status !== 'running' && <Button variant="danger" size="s" disabled={busy} onClick={remove}>Delete clone</Button>}
      {err && <span style={ERR}>{err}</span>}
    </Stack>
  )
}

/** Opens the Markdown export `n` in the history card, when that card is on the page. */
function viewExport(n: number): void {
  const hc = document.getElementById('history-card') as (HTMLElement & { openExport?: (n: number) => void }) | null
  if (hc && hc.openExport) { hc.openExport(n); hc.scrollIntoView({ behavior: 'smooth', block: 'start' }) }
}

/** Review metadata: the repository, the PR/MR and its people, the branches and commits compared, and the run. */
export function MetaCard({ r, onReload }: { r: Review; onReload: () => void }) {
  const m: Meta = r.meta || { repo: {} }
  const pr = m.pr
  const gitlab = m.repo.forge === 'gitlab'
  const rows: [string, ReactNode][] = []
  const pair = (k: string, v: ReactNode) => { if (v !== null && v !== undefined && v !== '' && v !== false) rows.push([k, v]) }

  pair('Repository', (
    <span>
      {m.repo.slug && m.repo.host
        ? <OutLink href={'https://' + m.repo.host + '/' + m.repo.slug}>{m.repo.slug}</OutLink>
        : m.repo.name || r.repo}
      {r.same_repo && <span style={DIM}>{' (this conversation’s)'}</span>}
    </span>
  ))
  if (m.clone) pair('Clone', <CloneRow r={r} onReload={onReload} />)
  else if (m.repo.path) pair('Local folder', <Mono>{shortPath(m.repo.path)}</Mono>)
  if (pr) {
    const label = (gitlab ? '!' : '#') + pr.number + ' ' + (pr.title || '')
    const st = pr.draft ? 'draft' : pr.state
    pair(gitlab ? 'Merge request' : 'Pull request', (
      <span>
        {pr.url ? <OutLink href={pr.url}>{label}</OutLink> : label}
        {st ? <>{' '}<Badge>{st}</Badge></> : null}
      </span>
    ))
    pair('Author', pr.author ? '@' + pr.author : null)
    pair('Assignees', people(pr.assignees) || 'none')
    pair('Reviewers', people(pr.reviewers))
    if (pr.labels && pr.labels.length) pair('Labels', <Stack row gap={1} wrap>{pr.labels.map(x => <Badge key={x}>{x}</Badge>)}</Stack>)
  }
  pair(pr ? 'Source branch' : 'Branch', <Commit name={m.head} sha={m.head_sha} />)
  pair(pr ? 'Target branch' : 'Base branch', <Commit name={m.base} sha={m.base_sha} />)
  pair('Code read from', m.source)
  const stt = r.stats || {}
  if (r.files) pair('Change', plural(r.files, 'file') + (stt.added !== undefined ? ', +' + stt.added + ' −' + (stt.removed || 0) : ''))
  pair('Routine', r.inputs.routine && <Mono>{r.inputs.routine}</Mono>)
  if (m.skills && m.skills.length) pair('Skills', 'picked by hand: ' + m.skills.join(', '))
  if (m.previous) {
    pair('Earlier review', (
      <span>
        {'run again from '}
        {m.previous.exists
          ? <a href={'#/reviews/' + m.previous.run_id}>{(m.previous.title || 'the earlier review') + ' · ' + when(m.previous.started_at)}</a>
          : <span style={DIM}>a review that has since been deleted</span>}
        {m.carry && <span style={DIM}>{' · its findings, your calls and posts were carried over'}</span>}
      </span>
    ))
  }
  if (m.others) {
    const oc = r.others || {}
    const comments = oc.comments || []
    const judged = comments.filter(c => c.judgment).length
    pair('Others’ comments', (m.others === 'judge' ? 'read and judged' : 'read as context') + ' · ' + plural(comments.length, 'comment') +
      (m.others === 'judge' ? ', ' + judged + ' judged' : '') + (oc.error ? ' · couldn’t be read: ' + oc.error : ''))
  }
  const ctx = m.context || []
  if (ctx.length) {
    pair('Extra context', (
      <Stack gap={1}>
        {ctx.map(c => {
          const bits = c.kind === 'file' ? (c.size < 1024 ? c.size + ' B' : Math.round(c.size / 1024) + ' KB')
            : (c.files > 10000 ? 'over 10,000 files' : plural(c.files, 'file'))
          return (
            <Stack row gap={2} align="center" wrap key={c.path}>
              <Badge>{c.kind === 'file' ? 'file' : 'folder'}</Badge>
              <Mono>{shortPath(c.path)}</Mono>
              <span style={DIM}>{' · ' + bits + (c.from === 'routine' ? ' · from the routine' : '') + (c.exists ? '' : ' · no longer there')}</span>
            </Stack>
          )
        })}
      </Stack>
    ))
  }
  pair('When', when(r.started_at) + (took(r) ? ' · took ' + took(r) : ''))
  pair('Status', STATUS[r.status] || r.status)
  if (r.auto) pair('Started by', 'the automatic review policy ' + r.auto.policy + (r.auto.mode === 'post' ? ', which posts as you' : ', in draft mode'))
  const o = r.outcome || {}
  if (r.status === 'done') {
    pair('Report', o.report ? 'report ' + o.report.n + ', generated ' + when(o.report.at) + (r.final && !r.final.fresh ? ' (your choices changed since)' : '')
      : o.saved_at ? 'not generated yet; saved for later ' + when(o.saved_at) : 'not generated yet')
    const posts = o.posts || []
    if (posts.length) {
      pair('Posted', (
        <Stack gap={1}>
          {posts.map((p, i) => {
            const where = (p.forge === 'gitlab' ? 'MR !' : 'PR #') + p.number
            const n = (p.ids || []).length
            return (
              <span key={i}>
                {'report ' + p.report + ' to '}
                {p.url ? <OutLink href={p.url}>{where}</OutLink> : where}
                <span style={DIM}>{' · ' + when(p.at) + ' · ' + plural(n, 'comment') + ' · ' + (DECISION_LABELS[p.decision || 'comment'] || '').toLowerCase()}</span>
              </span>
            )
          })}
        </Stack>
      ))
    } else if (o.posted) pair('Posted', 'yes (before reports were kept)')
    const exps = o.exports || []
    if (exps.length) {
      pair('Markdown', (
        <Stack gap={1}>
          {exps.slice(-3).map(e => (
            <Stack row gap={2} align="center" wrap key={e.n}>
              <span>{'report ' + e.report + ': '}<Mono>{shortPath(e.path)}</Mono></span>
              <span style={DIM}>{' · ' + when(e.at) + (e.exists ? ' · ' : ' · no longer there')}</span>
              {e.exists && <Button variant="quiet" size="s" onClick={() => viewExport(e.n)}>View</Button>}
            </Stack>
          ))}
          {exps.length > 3 && <span style={DIM}>{(exps.length - 3) + ' earlier'}</span>}
        </Stack>
      ))
    } else if (o.markdown) pair('Markdown', <Mono>{shortPath(o.markdown)}</Mono>)
  }

  return (
    <Card title="Review metadata">
      <dl style={{ display: 'grid', gridTemplateColumns: 'max-content minmax(0, 1fr)', columnGap: 'var(--ink-space-5)', rowGap: 'var(--ink-space-2)', margin: 0 }}>
        {rows.map(([k, v]) => (
          <div key={k} style={{ display: 'contents' }}>
            <dt style={{ ...DIM, margin: 0 }}>{k}</dt>
            <dd style={{ margin: 0 }}>{v}</dd>
          </div>
        ))}
      </dl>
    </Card>
  )
}
