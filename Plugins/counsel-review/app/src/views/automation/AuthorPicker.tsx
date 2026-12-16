import { useEffect, useRef, useState } from 'react'
import { Button, Segmented, Stack, TextField } from '@ink/react'
import { api } from '../../api'
import { Chips } from './Chips'
import { Note } from './controls'
import { asAuthor } from './meta'
import type { PeopleAnswer } from './types'

type Found =
  | { kind: 'hidden' }
  | { kind: 'searching' }
  | { kind: 'failed'; message: string }
  | { kind: 'people'; by: string; answer: PeopleAnswer }

/** The hosts of the repositories (those with a dot), so the search asks the right forges. */
function hostsOf(repos: string[]): string {
  return repos.map(r => r.replace(/^[a-z]+:\/\//, '').split('/')[0].toLowerCase()).filter(h => /\./.test(h)).join(',')
}

/** A policy's Authors: chips for the people picked, and a search of GitHub/GitLab people by username or email. */
export function AuthorPicker({ authors, repos, onChange }: {
  authors: string[]; repos: string[]; onChange: (authors: string[]) => void
}) {
  const [by, setBy] = useState('user')
  const [text, setText] = useState('')
  const [found, setFound] = useState<Found>({ kind: 'hidden' })
  const seq = useRef(0)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const box = useRef<HTMLDivElement>(null)
  const latest = useRef({ repos, authors })
  latest.current = { repos, authors }

  useEffect(() => () => clearTimeout(timer.current), [])

  const search = (value: string, how: string) => {
    const q = value.trim()
    const mine = ++seq.current
    if (q.length < 2) { setFound({ kind: 'hidden' }); return }
    setFound({ kind: 'searching' })
    api<PeopleAnswer>('/api/auto/people?q=' + encodeURIComponent(q) + '&by=' + how + '&hosts=' + encodeURIComponent(hostsOf(latest.current.repos)))
      .then(answer => { if (mine === seq.current) setFound({ kind: 'people', by: how, answer }) })
      .catch((e: Error) => { if (mine === seq.current) setFound({ kind: 'failed', message: e.message }) })
  }

  const add = (raw: string) => {
    const v = (raw || '').trim().replace(/^@/, '').toLowerCase()
    if (!v) return
    clearTimeout(timer.current)
    if (!authors.includes(v)) onChange([...authors, v])
    setText('')
    seq.current++
    setFound({ kind: 'hidden' })
    box.current?.querySelector('input')?.focus()
  }

  return (
    <Stack gap={2}>
      <Chips items={authors.map(a => ({ id: a, text: asAuthor(a), remove: 'Remove ' + a }))}
        onRemove={i => onChange(authors.filter((_, j) => j !== i))} />
      <Stack row gap={2} align="center" wrap>
        <Segmented label="Search by" value={by} options={[{ value: 'user', label: 'Username' }, { value: 'email', label: 'Email' }]}
          onChange={v => { setBy(v); search(text, v) }} />
        <div ref={box} style={{ flex: 1, minWidth: 'var(--ink-space-8)' }}>
          <TextField type="text" value={text} aria-label="Add an author"
            placeholder={by === 'email' ? 'Search by email, or type one and press Enter' : 'Search by username, or type one and press Enter'}
            onChange={e => {
              setText(e.target.value)
              const v = e.target.value
              clearTimeout(timer.current)
              timer.current = setTimeout(() => search(v, by), 300)
            }}
            onKeyDown={e => {
              if (e.key === 'Enter') { e.preventDefault(); add(text) }
              if (e.key === 'Escape') { clearTimeout(timer.current); seq.current++; setFound({ kind: 'hidden' }) }
            }} />
        </div>
      </Stack>
      {found.kind === 'searching' && <Note>Searching…</Note>}
      {found.kind === 'failed' && <Note>{'Couldn’t search: ' + found.message}</Note>}
      {found.kind === 'people' && (
        <Stack gap={1} align="flex-start">
          {found.answer.people.map(u => (
            <Button key={u.host + '/' + u.login} size="s" variant="quiet"
              onClick={() => add(found.by === 'email' ? u.email || '' : u.login)}>
              {(found.by === 'email' ? u.email + ' · @' + u.login : '@' + u.login) + (u.name ? ' · ' + u.name : '') + (u.host !== 'github.com' ? ' · ' + u.host : '')}
            </Button>
          ))}
          {!found.answer.people.length && (
            <Note>{found.by === 'email' ? 'Nobody shows that email publicly. Press Enter to add it as typed.' : 'Nobody found. Press Enter to add it as typed.'}</Note>
          )}
          {found.answer.errors.map(e => <Note key={e}>{'Couldn’t search ' + e}</Note>)}
        </Stack>
      )}
    </Stack>
  )
}
