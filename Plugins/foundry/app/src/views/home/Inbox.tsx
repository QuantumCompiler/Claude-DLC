import { Fragment, useState, type ReactNode } from 'react'
import { Badge, Banner, Button, Card, Mono, Section } from '@ink/react'
import { api, apiPost, PHONE_RO } from '../../api'
import { ago, usePoll } from '../../lib'
import { go } from '../../router'
import type { InboxAnswer, InboxItem } from './types'

const dim = { color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' } as const
const warn = { color: 'var(--ink-warn)' } as const

function Details({ it }: { it: InboxItem }) {
  const parts: ReactNode[] = []
  parts.push(<Mono key="repo">{it.repo + (it.host !== 'github.com' && it.host !== 'gitlab.com' ? ' on ' + it.host : '')}</Mono>)
  parts.push('@' + it.author)
  if (it.updated_at) parts.push('updated ' + ago(Date.parse(it.updated_at) / 1000))
  if (it.draft) parts.push('draft')
  if (it.reviewed) {
    parts.push(
      <span key="reviewed">
        <a href={'#/reviews/' + it.reviewed.run_id}>{it.reviewed.new_commits ? 'reviewed before' : 'reviewed'}</a>
        {it.reviewed.new_commits && <span style={warn}>, new commits since</span>}
      </span>,
    )
  }
  if (it.revoked) parts.push(<span key="revoked" style={warn}>your approval was revoked</span>)
  else if (it.reviewed && it.requested_at && it.reviewed.at && Date.parse(it.requested_at) / 1000 > it.reviewed.at) {
    parts.push(<span key="again" style={warn}>review asked for again</span>)
  }
  return (
    <div style={dim}>
      {parts.map((p, i) => <Fragment key={i}>{i > 0 && ' · '}{p}</Fragment>)}
    </div>
  )
}

function AutoLine({ auto }: { auto: NonNullable<InboxItem['auto']> }) {
  const text = auto.why_not ? ': not now, ' + auto.why_not
    : auto.mode === 'post' ? ': will be reviewed and posted automatically'
    : ': will be reviewed automatically, for you to post'
  return <div style={dim}><a href="#/reviews/automation">{'auto · ' + auto.policy}</a>{text}</div>
}

function Request({ it, onDismiss }: { it: InboxItem; onDismiss: (it: InboxItem) => void }) {
  const gitlab = it.kind === 'gitlab'
  const review = () => {
    sessionStorage.setItem('cr-review-target', it.url)
    go('#/reviews/new')
  }
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--ink-space-3)', padding: 'var(--ink-space-3) var(--ink-space-4)', borderTop: 'var(--ink-border) solid var(--ink-line)' }}>
      <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 'var(--ink-space-1)' }}>
        <div title={it.title}>
          <Mono>{(gitlab ? 'MR !' : 'PR #') + it.number}</Mono>{' '}
          <span style={{ fontWeight: 'var(--ink-weight-strong)' }}>{it.title}</span>
        </div>
        <Details it={it} />
        {it.auto && <AutoLine auto={it.auto} />}
      </div>
      <div style={{ display: 'flex', gap: 'var(--ink-space-2)', flex: 'none' }}>
        {!PHONE_RO && <Button size="s" onClick={review}>Review</Button>}
        <Button size="s" title={gitlab ? 'Open it on GitLab' : 'Open it on GitHub'}
          onClick={() => { window.open(it.url, '_blank', 'noopener') }}>Open</Button>
        {!PHONE_RO && <Button size="s" variant="quiet" title="Hide it until it gets new commits" onClick={() => onDismiss(it)}>Dismiss</Button>}
      </div>
    </div>
  )
}

/** "Waiting for your review": the open PRs and MRs that ask for you, polled every 15 s. Hidden when the check is off. */
export function Inbox({ onCount }: { onCount: (n: number) => void }) {
  const [d, setD0] = useState<InboxAnswer | null>(null)
  const [checking, setChecking] = useState(false)
  const [error, setError] = useState('')

  // Every answer also sets the shell's count of requests waiting.
  const setD = (a: InboxAnswer) => {
    setD0(a)
    onCount(a && a.on ? a.items.length : 0)
  }

  usePoll(() => { api<InboxAnswer>('api/inbox').then(setD).catch(() => {}) }, 15000)

  if (!d || !d.on) return null

  const check = () => {
    setChecking(true)
    setError('')
    apiPost<InboxAnswer>('api/inbox', { do: 'check' })
      .then(r => { setChecking(false); setD(r) })
      .catch((e: Error) => { setChecking(false); setError('Could not check: ' + e.message) })
  }
  const dismiss = (it: InboxItem) => {
    setError('')
    apiPost<InboxAnswer>('api/inbox', { do: 'dismiss', key: it.key }).then(setD).catch((e: Error) => setError(e.message))
  }
  const restore = () => {
    setError('')
    apiPost<InboxAnswer>('api/inbox', { do: 'restore' }).then(setD).catch((e: Error) => setError(e.message))
  }

  const trouble = (d.sources || []).filter(s => !s.ok && !s.unused)
  return (
    <Section title="Waiting for your review"
      aside={
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--ink-space-3)' }}>
          {d.items.length > 0 && <Badge tone="info">{d.items.length}</Badge>}
          <span style={dim}>{checking ? 'Checking…' : d.checked_at ? 'Checked ' + ago(d.checked_at) : 'Not checked yet'}</span>
          {!PHONE_RO && <Button size="s" disabled={checking} busy={checking} onClick={check}>Check now</Button>}
        </div>
      }>
      {error && <Banner tone="bad">{error}</Banner>}
      <Card flush>
        {d.items.length === 0
          ? (
            <p style={{ ...dim, padding: 'var(--ink-space-4)' }}>
              {d.checked_at
                ? 'Nobody is waiting on a review from you.'
                : 'Foundry checks GitHub and GitLab every ' + d.every + ' minutes while Claude Code runs.'}
            </p>
          )
          : d.items.map(it => <Request key={it.key} it={it} onDismiss={dismiss} />)}
      </Card>
      {(trouble.length > 0 || !!d.dismissed) && (
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 'var(--ink-space-3)' }}>
          {trouble.map(s => (
            <span key={s.host} style={dim}><Badge tone="bad">{'Couldn’t check ' + s.host}</Badge>{' ' + s.why}</span>
          ))}
          {!!d.dismissed && (
            <span style={dim}>
              {d.dismissed + ' dismissed '}
              {!PHONE_RO && <Button size="s" onClick={restore}>Show them</Button>}
            </span>
          )}
        </div>
      )}
    </Section>
  )
}
