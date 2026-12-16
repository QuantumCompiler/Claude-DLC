import { Card, EmptyState, Mono, PageHeader, Stack, Table } from '@ink/react'
import type { Column } from '@ink/react'
import type { HubData, ProjectRow } from '../hub'
import { when } from '../lib'
import { Runs } from './Runs'

const title = (hub: HubData, id: string): string => id === 'orchestra' ? 'Orchestra' : hub.plugins.find(p => p.id === id)?.title ?? id
const summary = (s: { label: string; value: string }[]): string => s.map(x => `${x.value} ${x.label}`).join(' · ')

export function Projects({ hub }: { hub: HubData }) {
  const columns: Column<ProjectRow>[] = [
    { key: 'name', header: 'Project', cell: p => p.name, sortBy: p => p.name },
    { key: 'uses', header: 'Used by', cell: p => p.plugins.map(u => title(hub, u.plugin)).join(', ') },
    { key: 'summary', header: 'Summary', cell: p => <span style={{ whiteSpace: 'normal' }}>{p.plugins.map(u => summary(u.summary)).filter(Boolean).join(' · ')}</span> },
    { key: 'last', header: 'Last used', cell: p => when(p.last_used), sortBy: p => p.last_used },
  ]
  return (
    <>
      <PageHeader title="Projects" />
      <Card flush>
        <Table rows={hub.projects} columns={columns} rowKey={p => p.key}
          onRowClick={p => { location.hash = `#/projects/${encodeURIComponent(p.key)}` }}
          empty={<EmptyState title="No projects recorded yet." />} />
      </Card>
    </>
  )
}

/** One project: every installed plugin used there, and Orchestra's runs in it. */
export function ProjectPage({ hub, id }: { hub: HubData; id: string }) {
  const project = hub.projects.find(p => p.key === id)
  if (!project) return <EmptyState title="No such project." />
  return (
    <>
      <PageHeader title={project.name} subtitle={<Mono>{project.paths[0] ?? project.key}</Mono>} />
      <Stack gap={4}>
        {project.plugins.map(u => {
          const plugin = hub.plugins.find(p => p.id === u.plugin)
          return (
            <Card key={u.plugin} title={title(hub, u.plugin)} subtitle={<>Last used {when(u.last_used)}</>}>
              <Stack gap={2}>
                <span>{summary(u.summary) || 'Nothing to count yet.'}</span>
                {plugin && <a href={`#/${plugin.id}${u.route ? `/${u.route}` : ''}`}>Open {plugin.title}</a>}
              </Stack>
            </Card>
          )
        })}
        <Runs />
      </Stack>
    </>
  )
}
