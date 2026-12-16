import { useEffect, useState, type ReactNode } from 'react'
import { Badge, Banner, Button, Card, EmptyState, Mono, PageHeader, Progress, SearchBar, Section, Select, Stack } from '@ink/react'
import { api, apiPost, PHONE_RO, postEvent } from '../api'
import { matches, qwords, useSessionState } from '../lib'
import { SideSwitch } from './SideSwitch'
import { withProject } from '../project'
import { go } from '../router'
import type { Library, LibraryItem } from './build/types'

const DIM = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' } as const

function Items({ title, items, starter, button, empty, def, controls }: {
  title: string; items: LibraryItem[]; starter: string; button: string; empty: string; def?: string; controls?: ReactNode
}) {
  const make = () => { postEvent({ kind: 'new_chat', args: starter }).then(() => go('#/create')).catch(() => go('#/create')) }
  return (
    <Section title={title} aside={PHONE_RO ? undefined : <Stack row gap={2} align="center" wrap style={{ justifyContent: 'flex-end' }}>
      {controls}<Button icon="plus" onClick={make}>{button}</Button>
    </Stack>}>
      {items.length === 0 && <Card><EmptyState title={empty} /></Card>}
      <Stack gap={2}>
        {items.map(x => (
          <Card key={x.path} title={<Mono>{x.name}</Mono>} subtitle={x.description || (x.title !== x.name ? x.title : undefined)}
            aside={<Stack row gap={2}>
              {def === x.name && <Badge tone="ok">default</Badge>}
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
        ))}
      </Stack>
    </Section>
  )
}

/** The build side of Routines & Skills: the build routines, build skills and rules files a build can use. */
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
  const choose = (name: string) => {
    apiPost('api/build/default', { name }).then(() => { setError(''); return load() }).catch((e: Error) => setError(e.message))
  }
  const none = (what: string) => words.length ? 'No ' + what + ' matches.' : 'No ' + what + 's yet.'
  return (
    <Stack gap={5}>
      <PageHeader title="Routines & Skills"
        subtitle="What builds run: each project’s own files (.claude/orchestra), then yours." />
      <SideSwitch side="build" />
      <SearchBar value={q} onChange={setQ} placeholder="Search build routines, build skills and rules files" />
      {error && <Banner tone="bad">{error}</Banner>}
      {!data && !error && <Progress label="Loading…" />}
      {data && <>
        <Items title="Build routines" items={found(builds)} starter="a new build routine" button="New build routine" empty={none('build routine')} def={def}
          controls={<Select aria-label="Default build routine" title="The default build routine: what a build with no routine or rules file starts on"
            value={def} options={options} onChange={e => choose(e.target.value)} />} />
        <Items title="Build skills" items={found(data.skills)} starter="a new build skill" button="New build skill" empty={none('build skill')} />
        <Items title="Rules files" items={found(data.rules)} starter="a new rules file" button="New rules file" empty={none('rules file')} />
      </>}
    </Stack>
  )
}
