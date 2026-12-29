import { useMemo, useState } from 'react'
import { Badge, BarList, Card, CollapsibleSection, DataTable, EmptyState, Grid, Mono, PageHeader, Stack, StackedColumns, StatCard, barRows, dayColumns, formatDay, plural, topSeries } from '@ink/react'
import type { DataColumn, DataSort } from '@ink/react'
import { Loader } from '../Loader'
import { usePoll, useScoped } from '../lib'
import { dateOf, dayKey, splitToday } from './dayList'
import { ProjectName } from '../ProjectName'
import { useMark, useProjectWords } from '../marked'
import m from '../marked.module.css'

type Event = { t: string; session: string; project: string; name: string; part: string; text: string }

const DEFAULT_SORT: DataSort = { key: 'when', dir: 'desc' }

const projectOf = (e: Event) => e.name || 'unknown'
const whenOf = (e: Event) => dateOf(e.t)
const timeOf = (d: Date | undefined) => (d ? d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' }) : '')
const dayOf = (e: Event) => { const d = whenOf(e); return d ? dayKey(d) : 'unknown' }

function DecisionsTable({ events, sort, onSort, caption }: { events: Event[]; sort: DataSort; onSort: (s: DataSort) => void; caption: string }) {
  const mark = useMark()
  const days = useMemo(() => {
    const out: Record<string, { label: string; count: number }> = {}
    for (const e of events) {
      const key = dayOf(e)
      const d = whenOf(e)
      const day = out[key] ?? (out[key] = { label: d ? formatDay(d) : 'Unknown date', count: 0 })
      day.count += 1
    }
    return out
  }, [events])
  const columns: DataColumn<Event>[] = [
    { key: 'part', header: 'Part', sortBy: e => e.part.toLowerCase(), cell: e => <Badge>{e.part}</Badge> },
    { key: 'text', header: 'Decision', ellipsis: true, cell: e => <span title={e.text}>{e.text}</span> },
    { key: 'project', header: 'Project', narrowHide: true, sortBy: e => projectOf(e).toLowerCase(), cell: e => <span className={m.name}><ProjectName name={projectOf(e)} mark={mark(projectOf(e), { path: e.project })} /></span> },
    { key: 'when', header: 'When', firstDir: 'desc', sortBy: e => whenOf(e)?.getTime() ?? 0, cell: e => timeOf(whenOf(e)) },
  ]
  return (
    <DataTable
      rows={events}
      columns={columns}
      rowKey={e => e.t + e.session + e.text}
      defaultSort={DEFAULT_SORT}
      sort={sort}
      onSortChange={onSort}
      groupBy={e => {
        const key = dayOf(e)
        const day = days[key]
        return { key, heading: day.label, aside: plural(day.count, 'decision') }
      }}
      detail={e => (
        <Stack gap={2}>
          <span>{e.text}</span>
          <span>Session <Mono>{e.session}</Mono></span>
        </Stack>
      )}
      detailLabel={() => 'Show the whole decision'}
      caption={caption}
    />
  )
}

export function Activity() {
  const state = usePoll<{ events: Event[] }>(useScoped('api/activity'))
  const [sort, setSort] = useState<DataSort>(DEFAULT_SORT)
  const words = useProjectWords()
  return (
    <>
      <PageHeader title="Activity" />
      <Loader state={state}>
        {d => {
          if (d.events.length === 0) return <EmptyState title="No decisions logged yet." />
          const { recent, previous } = splitToday(d.events, whenOf)
          const projects = new Set(d.events.map(projectOf))
          const parts = new Map<string, number>()
          for (const e of d.events) parts.set(e.part, (parts.get(e.part) ?? 0) + 1)
          const common = [...parts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))[0]
          const partSeries = topSeries(d.events, e => e.part)
          const projectSeries = topSeries(d.events, projectOf)
          return (
            <Stack gap={4}>
              <Grid min="150px">
                <StatCard label="Decisions" value={<Mono>{d.events.length}</Mono>} />
                <StatCard label="Today" value={<Mono>{recent.length}</Mono>} />
                <StatCard label="Projects" value={<Mono>{projects.size}</Mono>} />
                <StatCard label="Most common part" value={common[0]} note={plural(common[1], 'decision')} />
              </Grid>
              <Card>
                <Grid min="280px">
                  <StackedColumns
                    title="Decisions per day"
                    columns={dayColumns({ items: d.events, when: whenOf, series: partSeries, key: e => e.part })}
                    series={partSeries}
                    format={n => String(n)}
                  />
                  <div className={m.bars}><BarList title="Decisions by project" rows={barRows({ items: d.events, key: projectOf, series: projectSeries, label: name => words(name) })} format={n => String(n)} /></div>
                </Grid>
              </Card>
              <CollapsibleSection title="Recent decisions" count={recent.length} storageKey="orchestra-activity:recent">
                {recent.length === 0 ? <EmptyState title="No decisions today." /> : <DecisionsTable events={recent} sort={sort} onSort={setSort} caption="Decisions" />}
              </CollapsibleSection>
              <CollapsibleSection title="Previous decisions" count={previous.length} storageKey="orchestra-activity:previous" defaultOpen={false}>
                {previous.length === 0 ? <EmptyState title="No earlier decisions." /> : <DecisionsTable events={previous} sort={sort} onSort={setSort} caption="Decisions" />}
              </CollapsibleSection>
            </Stack>
          )
        }}
      </Loader>
    </>
  )
}
