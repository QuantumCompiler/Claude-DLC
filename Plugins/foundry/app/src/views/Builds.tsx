import { useEffect, useState } from 'react'
import { Banner, Button, Card, Mono, PageHeader, Progress, RunReport, RunsList, Select, Stack, TextArea, type RunData, type RunRow } from '@ink/react'
import { api, apiPost, PHONE } from '../api'
import { withProject } from '../project'
import { usePoll, whenIso } from '../lib'
import { go } from '../router'
import type { Library } from './build/types'

const DIM = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' } as const

export const runHash = (r: { session: string; run: string }): string => `#/implement/${r.session}/${r.run || '-'}`
export const openRun = (r: RunRow) => go(runHash(r))

const newButton = (primary = true) => PHONE ? undefined
  : <Button variant={primary ? 'primary' : 'secondary'} icon="plus" onClick={() => go('#/implement/new')}>New implementation</Button>

/** Implementation: the runs, one run, or the New implementation form, by the route's rest. */
export function Builds({ rest }: { rest: string[] }) {
  if (rest[0] === 'new' && !PHONE) return <NewBuild />
  if (rest.length >= 2) return <BuildRun session={rest[0]} run={rest[1] === '-' ? '' : rest[1]} />
  return <BuildList />
}

function BuildList() {
  const [rows, setRows] = useState<RunRow[] | null>(null)
  const [error, setError] = useState('')
  usePoll(() => {
    api<{ runs: RunRow[] }>(withProject('api/implementations')).then(d => { setRows(d.runs); setError('') }).catch((e: Error) => setError(e.message))
  }, 3000)
  return (
    <Stack gap={4}>
      <PageHeader title="Implementation runs" subtitle="Implementations and ports run on Orchestra’s engine, the newest first." actions={newButton()} />
      {error && <Banner tone="bad">{'Could not read the runs: ' + error}</Banner>}
      {!rows && !error && <Progress label="Loading…" />}
      {rows && <RunsList rows={rows} onOpen={openRun} storageKey="foundry-implementations" previousOpen={false} empty="No implementations yet. Start one with New implementation, or /foundry:run implement." />}
    </Stack>
  )
}

function BuildRun({ session, run }: { session: string; run: string }) {
  const [data, setData] = useState<RunData | null>(null)
  const [error, setError] = useState('')
  usePoll(() => {
    api<RunData>(`api/implementation?session=${encodeURIComponent(session)}&run=${encodeURIComponent(run)}`)
      .then(d => { setData(d); setError('') }).catch((e: Error) => setError(e.message))
  }, 5000)
  const back = <Button onClick={() => go('#/implement')}>All runs</Button>
  if (!data) return error ? <Stack gap={3}><Banner tone="bad">{'Could not read this run: ' + error}</Banner>{back}</Stack> : <Progress label="Loading…" />
  return <RunReport data={data} when={whenIso} actions={back} />
}

interface Started { sent: boolean; command: string }

/** What to implement, on a routine or a rules file or neither. The implementation itself runs in a Claude Code session. */
function NewBuild() {
  const [library, setLibrary] = useState<Library | null>(null)
  const [what, setWhat] = useState('')
  const [how, setHow] = useState('')
  const [started, setStarted] = useState<Started | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { api<Library>('api/library?project=here').then(d => {
      setLibrary(d)
      if (d.routines.some(r => r.name === d.default && !r.problem)) setHow(h => h || 'routine:' + d.default)
    }).catch((e: Error) => setError(e.message)) }, [])

  const options = [{ value: '', label: 'Let Claude work it out' },
    ...(library?.routines ?? []).filter(r => r.kind === 'build' && !r.problem).map(r => ({ value: 'routine:' + r.name, label: 'Routine: ' + r.name })),
    ...(library?.rules ?? []).filter(r => !r.problem).map(r => ({ value: 'rules:' + r.path, label: 'Rules file: ' + r.name }))]
  const start = () => {
    const [kind, ...rest] = how.split(':')
    const value = rest.join(':')
    apiPost<Started>('api/implementation/start', { what, routine: kind === 'routine' ? value : '', rules: kind === 'rules' ? value : '' })
      .then(d => { setStarted(d); setError('') }).catch((e: Error) => setError(e.message))
  }

  return (
    <Stack gap={4}>
      <PageHeader title="New implementation" subtitle="A staged change in this session’s repository: inventory, draft, check, review."
        actions={<Button onClick={() => go('#/implement')}>All runs</Button>} />
      <Card>
        <Stack gap={3}>
          <TextArea label="What to implement" rows={5} value={what} maxLength={4000} data-editing={what ? true : undefined}
            placeholder="An issue, a ticket file, or the change in your own words." onChange={e => { setWhat(e.target.value); setStarted(null) }} />
          <Select label="How" value={how} options={options} onChange={e => { setHow(e.target.value); setStarted(null) }} />
          {error && <Banner tone="bad">{error}</Banner>}
          <div><Button variant="primary" disabled={!what.trim() && !how.startsWith('rules:')} onClick={start}>Start implementation</Button></div>
        </Stack>
      </Card>
      {started && (
        <Card title={started.sent ? 'Sent to your Claude Code session' : 'Run this in Claude Code'}>
          <Stack gap={2}>
            <span style={DIM}>{started.sent
              ? 'The implementation runs in the conversation; it shows under Implementation runs as it goes.'
              : 'No session is listening to this app, so paste this into one, in the repository to change.'}</span>
            <Mono>{started.command}</Mono>
          </Stack>
        </Card>
      )}
    </Stack>
  )
}
