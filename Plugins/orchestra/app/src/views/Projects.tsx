import { useState } from 'react'
import { BarList, Button, Card, CollapsibleSection, DataTable, EmptyState, Grid, Mono, PageHeader, ProjectName, Section, Stack, StatCard, barRows, formatDay, plural, topSeries } from '@ink/react'
import type { DataColumn, DataSort } from '@ink/react'
import type { HubData, ProjectRow } from '../hub'
import { usePoll, useScoped, when } from '../lib'
import { LOCAL, post } from '../api'
import { ArtifactLink } from '../ArtifactLink'
import { MARK, useMark } from '../marked'
import m from '../marked.module.css'
import { AtlasCard } from '../AtlasCard'
import { UnitToggle } from '../unit'
import { Runs, type RunsAnswer } from './Runs'
import { dateOf, dayKey, newest, splitToday } from './dayList'

const title = (hub: HubData, id: string): string => id === 'orchestra' ? 'Orchestra' : hub.plugins.find(p => p.id === id)?.title ?? id
/** Out of the picker and the lists, or back. Nothing is deleted. */
function hide(key: string, hidden: boolean): void {
  post('api/hide', { key, hidden }).then(() => location.reload())
}

const summary = (s: { label: string; value: string }[]): string => s.map(x => `${x.value} ${x.label}`).join(' · ')

const DEFAULT_SORT: DataSort = { key: 'last', dir: 'desc' }
const lastOf = (p: ProjectRow) => dateOf(p.last_used)
const timeOf = (d: Date | undefined) => (d ? d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' }) : '')
const hrefOf = (p: ProjectRow) => `#/projects/${encodeURIComponent(p.key)}`

function ProjectsTable({ hub, projects, sort, onSort }: { hub: HubData; projects: ProjectRow[]; sort: DataSort; onSort: (s: DataSort) => void }) {
  const mark = useMark()
  const grouped = sort.key === DEFAULT_SORT.key && sort.dir === DEFAULT_SORT.dir
  const days: Record<string, { label: string; count: number }> = {}
  const dayOf = (p: ProjectRow) => { const d = lastOf(p); return d ? dayKey(d) : 'unknown' }
  for (const p of projects) {
    const key = dayOf(p)
    const d = lastOf(p)
    const day = days[key] ?? (days[key] = { label: d ? formatDay(d) : 'Unknown date', count: 0 })
    day.count += 1
  }
  const columns: DataColumn<ProjectRow>[] = [
    { key: 'name', header: 'Project', sortBy: p => p.name.toLowerCase(), cell: p => <a className={m.name} href={hrefOf(p)}><ProjectName name={p.name} mark={mark(p.name, { key: p.key })} /></a> },
    { key: 'uses', header: 'Used by', cell: p => p.plugins.map(u => title(hub, u.plugin)).join(', ') },
    {
      key: 'summary', header: 'Summary', ellipsis: true, narrowHide: true,
      cell: p => { const text = p.plugins.map(u => summary(u.summary)).filter(Boolean).join(' · '); return <span title={text}>{text}</span> },
    },
    { key: 'last', header: 'Last used', firstDir: 'desc', sortBy: p => lastOf(p)?.getTime() ?? 0, cell: p => (grouped ? timeOf(lastOf(p)) : when(p.last_used)) },
  ]
  return (
    <DataTable
      rows={projects}
      columns={columns}
      rowKey={p => p.key}
      defaultSort={DEFAULT_SORT}
      sort={sort}
      onSortChange={onSort}
      groupBy={p => {
        const key = dayOf(p)
        return { key, heading: days[key].label, aside: plural(days[key].count, 'project') }
      }}
      onRowClick={p => { location.hash = hrefOf(p) }}
      caption="Projects"
    />
  )
}

export function Projects({ hub }: { hub: HubData }) {
  const [sort, setSort] = useState<DataSort>(DEFAULT_SORT)
  const mark = useMark()
  const visible = hub.projects.filter(p => !p.hidden)
  const hidden = hub.projects.filter(p => p.hidden)
  const { recent, previous } = splitToday(visible, lastOf)
  const perPlugin = visible.flatMap(p => [...new Set(p.plugins.map(u => u.plugin))].map(id => ({ id })))
  const pluginSeries = topSeries(perPlugin, x => title(hub, x.id))
  const hiddenColumns: DataColumn<ProjectRow>[] = [
    { key: 'name', header: 'Project', sortBy: p => p.name.toLowerCase(), cell: p => <span className={m.name}><Mono><ProjectName name={p.name} mark={mark(p.name, { key: p.key })} /></Mono></span> },
    // the phone only reads: it has no button that changes something
    ...(LOCAL ? [{ key: 'show', header: 'Action', cell: (p: ProjectRow) => <Button onClick={() => hide(p.key, false)}>Show again</Button> }] : []),
  ]
  return (
    <>
      <PageHeader title="Projects" />
      {!LOCAL && <p style={{ color: 'var(--ink-text-dim)' }}>Changes are made on your Mac.</p>}
      {visible.length === 0 && hidden.length === 0 && <EmptyState title="No projects recorded yet." />}
      {(visible.length > 0 || hidden.length > 0) && (
        <Stack gap={4}>
          <Grid min="150px">
            <StatCard label="Projects" value={<Mono>{visible.length}</Mono>} />
            <StatCard label="Plugins in use" value={<Mono>{new Set(perPlugin.map(x => x.id)).size}</Mono>} />
            <StatCard label="Used today" value={<Mono>{recent.length}</Mono>} />
          </Grid>
          {perPlugin.length > 0 && (
            <Card>
              <BarList title="Projects per plugin" rows={barRows({ items: perPlugin, key: x => title(hub, x.id), series: pluginSeries })} format={n => String(n)} />
            </Card>
          )}
          <CollapsibleSection title="Recent projects" count={recent.length} storageKey="orchestra-projects:recent">
            {recent.length === 0 ? <EmptyState title="No projects used today." /> : <ProjectsTable hub={hub} projects={recent} sort={sort} onSort={setSort} />}
          </CollapsibleSection>
          <CollapsibleSection title="Previous projects" count={previous.length} storageKey="orchestra-projects:previous" defaultOpen={false}>
            {previous.length === 0 ? <EmptyState title="No earlier projects." /> : <ProjectsTable hub={hub} projects={previous} sort={sort} onSort={setSort} />}
          </CollapsibleSection>
          {hidden.length > 0 && (
            <CollapsibleSection title="Hidden" count={hidden.length} storageKey="orchestra-projects:hidden" defaultOpen={false}>
              <DataTable rows={hidden} columns={hiddenColumns} rowKey={p => p.key} caption="Hidden projects" />
            </CollapsibleSection>
          )}
        </Stack>
      )}
    </>
  )
}

/** One project: every installed plugin used there, and Orchestra's runs in it. */
export function ProjectPage({ hub, id }: { hub: HubData; id: string }) {
  const runs = usePoll<RunsAnswer>(useScoped('api/runs'))
  const project = hub.projects.find(p => p.key === id)
  if (!project) return <EmptyState title="No such project." />
  // a plugin with its own app: its page is the link, the atlas is not
  const ownApp = (u: { plugin: string }) => { const p = hub.plugins.find(q => q.id === u.plugin); return !!p && !p.note }
  const isTile = (u: { plugin: string; url: string }) => !!u.url && !ownApp(u)
  const tiles = project.plugins.filter(isTile)
  const cards = project.plugins.filter(u => !isTile(u))
  const lastUsed = newest(project.plugins.map(u => u.last_used).concat(project.last_used), dateOf)
  return (
    <>
      <PageHeader title={<ProjectName name={project.name} mark={project.autonomous ? `${MARK} · ${project.autonomous.length} stop${project.autonomous.length === 1 ? '' : 's'}` : null} />} subtitle={<span style={{ overflowWrap: 'anywhere' }}><Mono>{project.paths[0] ?? project.key}</Mono></span>}
        actions={<><UnitToggle />{LOCAL && <Button onClick={() => hide(project.key, !project.hidden)}>{project.hidden ? 'Show in the list' : 'Hide from the list'}</Button>}</>} />
      <Stack gap={4}>
        <Grid min="150px">
          <StatCard label="Plugins used" value={<Mono>{project.plugins.length}</Mono>} />
          <StatCard label="Last used" value={when(lastUsed) || 'Never'} />
          <StatCard label="Orchestra runs" value={<Mono>{runs.data ? runs.data.runs.length : '…'}</Mono>} />
        </Grid>
        <CollapsibleSection title="Plugins" count={project.plugins.length} storageKey="orchestra-project:plugins">
          <Stack gap={4}>
            {tiles.length > 0 && (
              <Grid min="200px">
                {tiles.map(u => (
                  <AtlasCard key={u.plugin} title={title(hub, u.plugin)} subtitle={<>Last used {when(u.last_used)}</>} url={u.url} project={project.key} local={!!u.local}>
                    {summary(u.summary) ? <Mono>{summary(u.summary)}</Mono> : <span>Nothing to count yet.</span>}
                  </AtlasCard>
                ))}
              </Grid>
            )}
            {cards.map(u => {
              const plugin = hub.plugins.find(p => p.id === u.plugin)
              const own = ownApp(u)
              return (
                <Card key={u.plugin} title={title(hub, u.plugin)} subtitle={<>Last used {when(u.last_used)}</>}>
                  <Stack gap={2}>
                    <span>{summary(u.summary) || 'Nothing to count yet.'}</span>
                    {u.plugin === 'charter' && u.local && <a href={`#/charter/atlas/${encodeURIComponent(project.key)}`}>Open the atlas</a>}
                    {u.url && <ArtifactLink url={u.url}>{u.plugin === 'charter' && u.local ? 'Open the artifact' : 'Open the atlas'}</ArtifactLink>}
                    {own && plugin && <a href={`#/${plugin.id}${u.route ? `/${u.route}` : ''}`}>Open {plugin.title}</a>}
                  </Stack>
                </Card>
              )
            })}
          </Stack>
        </CollapsibleSection>
        <Section title="Runs">
          {/* a block that may shrink below its table, so the page does not scroll sideways */}
          <div style={{ minWidth: 0 }}>
            <Runs embedded loaded={runs} />
          </div>
        </Section>
      </Stack>
    </>
  )
}
