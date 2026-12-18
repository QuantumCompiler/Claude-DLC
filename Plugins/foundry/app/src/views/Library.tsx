import { useEffect, useState, type ReactNode } from 'react'
import { Badge, Banner, Button, Card, EmptyState, Mono, PageHeader, Progress, SearchBar, Section, Select, Stack } from '@ink/react'
import { api, apiPost, PHONE_RO, postEvent } from '../api'
import { matches, qwords, useSessionState } from '../lib'
import { picked, withProject } from '../project'
import { go } from '../router'
import type { Library, LibraryItem } from './build/types'

const DIM = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' } as const

function Items({ title, items, starter, button, empty, def, note, controls }: {
  title: string; items: LibraryItem[]; starter: string; button: string; empty: string; def?: string; note?: string; controls?: ReactNode
}) {
  const make = () => { postEvent({ kind: 'new_chat', args: starter }).then(() => go('#/create')).catch(() => go('#/create')) }
  // with several projects' files on the page, each project's are under its name, then the rest
  const owners = [...new Set(items.map(x => x.project ?? ''))].sort((a, b) => a === '' ? 1 : b === '' ? -1 : 0)
  const grouped = owners.filter(o => o !== '').length > 1
  const card = (x: LibraryItem) => (
    <Card key={x.path} title={<Mono>{x.name}</Mono>} subtitle={x.description || (x.title !== x.name ? x.title : undefined)}
      aside={<Stack row gap={2}>
        {(x.project_default || def === x.name) && <Badge tone="ok">default</Badge>}
        {x.problem && <Badge tone="bad">broken</Badge>}
        <Badge tone="neutral">{x.source}</Badge>
      </Stack>}>
      {x.problem && <p style={DIM}>{x.problem}</p>}
      <details>
        <summary style={DIM}>Show the file</summary>
        <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', margin: 'var(--ink-space-3) 0 0' }}>{x.text}</pre>
        <span style={{ ...DIM, overflowWrap: 'anywhere' }}>{x.path}</span>
      </details>
    </Card>
  )
  return (
    <Section title={title} aside={PHONE_RO ? undefined : <Stack row gap={2} align="center" wrap style={{ justifyContent: 'flex-end' }}>
      {controls}<Button icon="plus" onClick={make}>{button}</Button>
    </Stack>}>
      {items.length === 0 && <Card><EmptyState title={empty} /></Card>}
      {note && <p style={DIM}>{note}</p>}
      <Stack gap={2}>
        {!grouped && items.map(card)}
        {grouped && owners.map(o => (
          <Stack gap={2} key={o}>
            <h3 style={{ margin: 0, fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }}>{o || 'Not tied to a project'}</h3>
            {items.filter(x => (x.project ?? '') === o).map(card)}
          </Stack>
        ))}
      </Stack>
    </Section>
  )
}

/** The implementation side of Routines & Skills: the implementation routines, implementation skills and rules files an implementation can use. */
export function BuildLibrary() {
  const [data, setData] = useState<Library | null>(null)
  const [error, setError] = useState('')
  const [q, setQ] = useSessionState('cr-q-library')
  const load = () => api<Library>(withProject('api/library')).then(setData).catch((e: Error) => setError(e.message))
  useEffect(() => { load() }, [])

  const words = qwords(q)
  const found = (items: LibraryItem[]) => items.filter(x => matches(words, [x.name, x.title, x.description, x.text].join(' ')))
  const builds = (data?.routines ?? []).filter(r => r.kind !== 'conduct')
  const def = data?.default ?? ''
  const options = [{ value: '', label: 'Default: none' }, ...[...new Set(builds.filter(r => !r.problem).map(r => r.name))].map(n => ({ value: n, label: 'Default: ' + n }))]
  if (def && !options.some(o => o.value === def)) options.push({ value: def, label: 'Default: ' + def + ' (not here)' })
  const stale = data && def && !builds.some(r => r.name === def)
    ? `Your default, ${def}, is not among ${picked() ? 'this project’s' : 'these projects’'} routines: an implementation there starts without one.`
    : undefined
  const choose = (name: string) => {
    apiPost('api/implementation/default', { name, project: picked() }).then(() => { setError(''); return load() }).catch((e: Error) => setError(e.message))
  }
  const kept = data?.default_from === 'project'  // the project's files say which: not changed from here
  const none = (what: string) => words.length ? 'No ' + what + ' matches.' : 'No ' + what + 's yet.'
  return (
    <Stack gap={5}>
      <PageHeader title="Routines & Rules"
        subtitle="What implementations run: each project’s own files (.claude/orchestra), then yours." />
      <SearchBar value={q} onChange={setQ} placeholder="Search implementation routines, implementation skills and rules files" />
      {error && <Banner tone="bad">{error}</Banner>}
      {!data && !error && <Progress label="Loading…" />}
      {data && <>
        <Items title="Implementation routines" items={found(builds)} starter="a new implementation routine" button="New implementation routine" empty={none('implementation routine')} def={def} note={stale ?? (kept ? 'This project’s default, set in its .claude/orchestra/defaults.json.' : undefined)}
          controls={<Select aria-label="Default implementation routine" title="The default implementation routine: what an implementation with no routine or rules file starts on" disabled={kept}
            value={def} options={options} onChange={e => choose(e.target.value)} />} />
        <Items title="Implementation skills" items={found(data.skills)} starter="a new implementation skill" button="New implementation skill" empty={none('implementation skill')} />
        <Items title="Rules files" items={found(data.rules)} starter="a new rules file" button="New rules file" empty={none('rules file')} />
      </>}
    </Stack>
  )
}
