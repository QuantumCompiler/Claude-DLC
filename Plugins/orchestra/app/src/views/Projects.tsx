import { Button, Card, EmptyState, Grid, Mono, PageHeader, Stack, Table } from '@ink/react'
import type { Column } from '@ink/react'
import type { HubData, ProjectRow } from '../hub'
import { when } from '../lib'
import { post } from '../api'
import { ArtifactLink } from '../ArtifactLink'
import { AtlasCard } from '../AtlasCard'
import { Runs } from './Runs'

const title = (hub: HubData, id: string): string => id === 'orchestra' ? 'Orchestra' : hub.plugins.find(p => p.id === id)?.title ?? id
/** Out of the picker and the lists, or back. Nothing is deleted. */
function hide(key: string, hidden: boolean): void {
  post('api/hide', { key, hidden }).then(() => location.reload())
}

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
        <Table rows={hub.projects.filter(p => !p.hidden)} columns={columns} rowKey={p => p.key}
          onRowClick={p => { location.hash = `#/projects/${encodeURIComponent(p.key)}` }}
          empty={<EmptyState title="No projects recorded yet." />} />
      </Card>
      {hub.projects.some(p => p.hidden) && (
        <details style={{ marginTop: 'var(--ink-space-4)' }}>
          <summary>Hidden ({hub.projects.filter(p => p.hidden).length})</summary>
          {hub.projects.filter(p => p.hidden).map(p => (
            <div key={p.key} style={{ marginTop: 'var(--ink-space-2)' }}><Mono>{p.name}</Mono> <Button onClick={() => hide(p.key, false)}>Show again</Button></div>
          ))}
        </details>
      )}
    </>
  )
}

/** One project: every installed plugin used there, and Orchestra's runs in it. */
export function ProjectPage({ hub, id }: { hub: HubData; id: string }) {
  const project = hub.projects.find(p => p.key === id)
  if (!project) return <EmptyState title="No such project." />
  // a plugin with its own app: its page is the link, the atlas is not
  const ownApp = (u: { plugin: string }) => { const p = hub.plugins.find(q => q.id === u.plugin); return !!p && !p.note }
  const isTile = (u: { plugin: string; url: string }) => !!u.url && !ownApp(u)
  const tiles = project.plugins.filter(isTile)
  const cards = project.plugins.filter(u => !isTile(u))
  return (
    <>
      <PageHeader title={project.name} subtitle={<Mono>{project.paths[0] ?? project.key}</Mono>}
        actions={<Button onClick={() => hide(project.key, !project.hidden)}>{project.hidden ? 'Show in the list' : 'Hide from the list'}</Button>} />
      <Stack gap={4}>
        {tiles.length > 0 && (
          <Grid min="200px">
            {tiles.map(u => (
              <AtlasCard key={u.plugin} title={title(hub, u.plugin)} subtitle={<>Last used {when(u.last_used)}</>} url={u.url}>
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
                {u.url && <ArtifactLink url={u.url}>Open the atlas</ArtifactLink>}
                {own && plugin && <a href={`#/${plugin.id}${u.route ? `/${u.route}` : ''}`}>Open {plugin.title}</a>}
              </Stack>
            </Card>
          )
        })}
        <Runs />
      </Stack>
    </>
  )
}
