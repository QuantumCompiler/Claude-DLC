import { Badge, Card, EmptyState, Mono, PageHeader, Table } from '@ink/react'
import type { Column } from '@ink/react'
import { Loader } from '../Loader'
import { folder, runHref, usePoll, useScoped, when } from '../lib'

export type RunRow = { session: string; run: string; title: string; kind: string; started: string; project: string; result: string }

const TONES: Record<string, 'ok' | 'bad' | 'warn'> = { pass: 'ok', fail: 'bad', unfinished: 'warn' }

export const RUN_COLUMNS: Column<RunRow>[] = [
  { key: 'title', header: 'Run', cell: r => r.title, sortBy: r => r.title },
  { key: 'kind', header: 'Kind', cell: r => r.kind, sortBy: r => r.kind },
  { key: 'project', header: 'Project', cell: r => <Mono>{folder(r.project)}</Mono>, sortBy: r => folder(r.project) },
  { key: 'started', header: 'Started', cell: r => when(r.started), sortBy: r => r.started },
  { key: 'result', header: 'Result', cell: r => <Badge tone={TONES[r.result] ?? 'neutral'}>{r.result}</Badge>, sortBy: r => r.result },
]

export function RunsTable({ rows, empty }: { rows: RunRow[]; empty: string }) {
  return (
    <Card flush>
      <Table
        rows={rows}
        columns={RUN_COLUMNS}
        rowKey={r => r.session + '/' + r.run}
        onRowClick={r => { location.hash = runHref(r) }}
        empty={<EmptyState title={empty} />}
      />
    </Card>
  )
}

export function Runs() {
  const state = usePoll<{ runs: RunRow[] }>(useScoped('api/runs'))
  return (
    <>
      <PageHeader title="Runs" />
      <Loader state={state}>
        {d => <RunsTable rows={d.runs} empty="No playbook runs yet. /orchestra:conduct build starts one." />}
      </Loader>
    </>
  )
}
