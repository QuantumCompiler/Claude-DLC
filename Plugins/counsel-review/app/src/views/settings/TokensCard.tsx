import { useEffect, useState } from 'react'
import { Badge, Banner, Button, Card, Mono, Panel, Stack, TextField } from '@ink/react'
import { api, apiPost } from '../../api'
import { when } from '../../lib'
import { TOKEN_HELP } from './tokenHelp'
import type { Message, TokenCheck, TokenKind, TokensAnswer } from './types'

const KINDS: TokenKind[] = ['github', 'gitlab']
const dim = { color: 'var(--ink-text-dim)' }

/** The line saying what the last check found. */
function CheckLine({ c }: { c: TokenCheck }) {
  const color = c.ok === false || (c.missing && c.missing.length) ? 'var(--ink-bad)' : c.error ? 'var(--ink-text-dim)' : 'var(--ink-ok)'
  const who = c.login ? 'Signed in as @' + c.login : c.error ? 'Couldn’t check it: ' + c.error : 'Checked'
  const scopes = c.scopes ?? []
  const what = c.type === 'classic' ? ' · classic token, scopes: ' + (scopes.length ? scopes.join(', ') : 'none')
    : c.type === 'fine-grained' ? ' · fine-grained token'
    : c.scopes ? ' · scopes: ' + (scopes.join(', ') || 'none') : ''
  return (
    <div style={{ color }}>
      {who + what + (c.expires ? ' · expires ' + c.expires : '') + ' · checked ' + when(c.at)}
      {c.note && <div style={dim}>{c.note}</div>}
    </div>
  )
}

function TokenSection({ kind, status, draft, busy, message, onDraft, onAct }: {
  kind: TokenKind
  status: TokensAnswer[TokenKind]
  draft: string
  busy: boolean
  message: Message | null
  onDraft: (text: string) => void
  onAct: (body: { do: 'save' | 'check' | 'clear'; token?: string }) => void
}) {
  const h = TOKEN_HELP[kind]
  const placeholder = status.set ? 'Paste a new token to replace it' : kind === 'github' ? 'github_pat_… or ghp_…' : 'glpat-…'
  return (
    <Stack gap={3}>
      <Stack row gap={2} align="center">
        <h3>{h.title}</h3>
        {status.set ? <Badge tone="ok">{'set · ends in ' + status.ends}</Badge> : <Badge>not set</Badge>}
      </Stack>
      <span style={dim}>{h.lead}</span>
      <Panel>
        <Stack gap={2}>
          <strong>The token needs exactly these permissions:</strong>
          {h.perms.map(([group, items]) => (
            <div key={group}>
              <div style={{ fontWeight: 'var(--ink-weight-strong)', color: 'var(--ink-text-dim)' }}>{group}</div>
              <ul style={{ margin: 0, paddingLeft: 'var(--ink-space-5)' }}>
                {items.map(([name, text]) => <li key={name}><strong>{name}</strong>{' — ' + text + '.'}</li>)}
              </ul>
            </div>
          ))}
          <span style={dim}>{h.foot + ' Give it an expiry date; when it lapses, add a new one here.'}</span>
          <div><a href={h.make} target="_blank" rel="noopener">{h.makeText}</a></div>
        </Stack>
      </Panel>
      {status.set && status.check && <CheckLine c={status.check} />}
      <Stack row gap={2} wrap align="center">
        <div style={{ flex: '1 1 calc(var(--ink-space-8) * 6)' }}>
          <TextField type="password" autoComplete="off" spellCheck={false} aria-label={h.title} placeholder={placeholder}
            value={draft} onChange={e => onDraft(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && draft.trim()) onAct({ do: 'save', token: draft }) }} />
        </div>
        <Button busy={busy} disabled={!draft.trim() || busy} onClick={() => onAct({ do: 'save', token: draft })}>
          {busy ? 'Checking…' : 'Check and save'}
        </Button>
        {status.set && <Button disabled={busy} onClick={() => onAct({ do: 'check' })}>Check again</Button>}
        {status.set && <Button disabled={busy} onClick={() => onAct({ do: 'clear' })}>Remove</Button>}
      </Stack>
      {message && <Banner tone={message.kind}>{message.text}</Banner>}
    </Stack>
  )
}

/** Access tokens: saved and removed on their own, straight away, not with the save bar. A token typed here lives
 *  in this component's memory only. */
export function TokensCard() {
  const [tok, setTok] = useState<TokensAnswer | null>(null)
  const [draft, setDraft] = useState<Record<TokenKind, string>>({ github: '', gitlab: '' })
  const [msg, setMsg] = useState<Record<TokenKind, Message | null>>({ github: null, gitlab: null })
  const [busy, setBusy] = useState<Record<TokenKind, boolean>>({ github: false, gitlab: false })

  useEffect(() => {
    let current = true
    api<TokensAnswer>('/api/tokens').then(d => { if (current) setTok(d) }).catch((e: Error) => {
      if (!current) return
      setTok({ github: { set: false }, gitlab: { set: false } })
      setMsg(m => ({ ...m, github: { text: 'Could not read the tokens: ' + e.message, kind: 'bad' } }))
    })
    return () => { current = false }
  }, [])

  const act = (kind: TokenKind, body: { do: 'save' | 'check' | 'clear'; token?: string }) => {
    setBusy(b => ({ ...b, [kind]: true }))
    setMsg(m => ({ ...m, [kind]: null }))
    apiPost<TokensAnswer>('/api/tokens', { kind, ...body }).then(d => {
      setTok(d)
      setBusy(b => ({ ...b, [kind]: false }))
      setDraft(x => ({ ...x, [kind]: '' }))
      setMsg(m => ({
        ...m,
        [kind]: body.do === 'clear'
          ? { text: 'Removed. Counsel Review uses ' + (kind === 'github' ? 'gh' : 'glab') + '’s own sign-in again.', kind: 'ok' }
          : null,
      }))
    }).catch((e: Error) => {
      setBusy(b => ({ ...b, [kind]: false }))
      setMsg(m => ({ ...m, [kind]: { text: e.message, kind: 'bad' } }))
    })
  }

  return (
    <Card data-key="tokens" title="Git access tokens"
      subtitle={<>Kept in <Mono>tokens.json</Mono> in Counsel Review’s data folder, readable by your user account only, never in <Mono>settings.toml</Mono> or a repository. This page never gets a token back: only its last four characters.</>}>
      {!tok
        ? <p style={dim}>Loading…</p>
        : (
          <Stack gap={5}>
            {KINDS.map(kind => (
              <TokenSection key={kind} kind={kind} status={tok[kind]} draft={draft[kind]} busy={busy[kind]} message={msg[kind]}
                onDraft={text => setDraft(x => ({ ...x, [kind]: text }))} onAct={body => act(kind, body)} />
            ))}
          </Stack>
        )}
    </Card>
  )
}
