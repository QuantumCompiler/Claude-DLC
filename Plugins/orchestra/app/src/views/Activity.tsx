import { Badge, Card, EmptyState, Mono, PageHeader, Table } from '@ink/react'
import type { Column } from '@ink/react'
import { Loader } from '../Loader'
import { folder, usePoll, useScoped, when } from '../lib'

type Event = { t: string; session: string; project: string; part: string; text: string }

const COLUMNS: Column<Event>[] = [
  { key: 'part', header: 'Part', cell: e => <Badge>{e.part}</Badge> },
  { key: 'text', header: 'Decision', cell: e => <span style={{ whiteSpace: 'normal' }}>{e.text}</span> },
  { key: 'project', header: 'Project', cell: e => <Mono>{folder(e.project)}</Mono> },
  { key: 't', header: 'When', cell: e => when(e.t) },
]

export function Activity() {
  const state = usePoll<{ events: Event[] }>(useScoped('api/activity'))
  return (
    <>
      <PageHeader title="Activity" />
      <Loader state={state}>
        {d => (
          <Card flush>
            <Table rows={d.events} columns={COLUMNS} rowKey={e => e.t + e.session + e.text} empty={<EmptyState title="No decisions logged yet." />} />
          </Card>
        )}
      </Loader>
    </>
  )
}
