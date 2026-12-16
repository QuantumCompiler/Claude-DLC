import { useEffect, useState } from 'react'
import { Badge, Banner, Button, Card, EmptyState, Mono, PageHeader, Progress, Section, Stack } from '@ink/react'
import { api, PHONE_RO, postEvent } from '../api'
import { withProject } from '../project'
import { go } from '../router'
import type { Library, LibraryItem } from './build/types'

const DIM = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' } as const

function Items({ title, items, starter, button, empty }: {
  title: string; items: LibraryItem[]; starter: string; button: string; empty: string
}) {
  const make = () => { postEvent({ kind: 'new_chat', args: starter }).then(() => go('#/create')).catch(() => go('#/create')) }
  return (
    <Section title={title} aside={PHONE_RO ? undefined : <Button icon="plus" onClick={make}>{button}</Button>}>
      {items.length === 0 && <Card><EmptyState title={empty} /></Card>}
      <Stack gap={2}>
        {items.map(x => (
          <Card key={x.path} title={<Mono>{x.name}</Mono>} subtitle={x.description || (x.title !== x.name ? x.title : undefined)}
            aside={<Stack row gap={2}>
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

/** Routines & Rules: the build routines, build skills and rules files a build here can use. */
export function BuildLibrary() {
  const [data, setData] = useState<Library | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { api<Library>(withProject('api/library')).then(setData).catch((e: Error) => setError(e.message)) }, [])
  return (
    <Stack gap={5}>
      <PageHeader title="Routines & Rules"
        subtitle="How builds run: the project’s own files (.claude/orchestra), then yours. Pick a project to see its files." />
      {error && <Banner tone="bad">{'Could not read them: ' + error}</Banner>}
      {!data && !error && <Progress label="Loading…" />}
      {data && <>
        <Items title="Build routines" items={data.routines.filter(r => r.kind !== 'conduct')} starter="a new build routine" button="New build routine" empty="No build routines yet." />
        <Items title="Build skills" items={data.skills} starter="a new build skill" button="New build skill" empty="No build skills yet." />
        <Items title="Rules files" items={data.rules} starter="a new rules file" button="New rules file" empty="No rules files kept yet. A build can also take any rules file by its path." />
      </>}
    </Stack>
  )
}
