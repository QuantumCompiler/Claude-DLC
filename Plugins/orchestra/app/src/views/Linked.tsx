import { EmptyState, Grid, Mono, PageHeader, Section, Stack, StatCard } from '@ink/react'
import type { HubData, Plugin } from '../hub'
import { when } from '../lib'
import { AtlasCard } from '../AtlasCard'
import { AtlasViewer } from './AtlasViewer'
import { dateOf, newest, newestFirst } from './dayList'

/** A plugin with no app to frame: why, and its page for each project that has one. */
export function Linked({ hub, plugin, project, route = '' }: { hub: HubData; plugin: Plugin; project: string; route?: string }) {
  const rows = newestFirst(
    hub.projects.filter(p => !p.hidden && (!project || p.key === project))
      .flatMap(p => p.plugins.filter(u => u.plugin === plugin.id).map(u => ({ p, u }))),
    ({ u }) => dateOf(u.last_used),
  )
  const last = newest(rows, ({ u }) => dateOf(u.last_used))
  if (plugin.id === 'charter' && route.startsWith('atlas/')) {
    let key = route.slice('atlas/'.length)
    try { key = decodeURIComponent(key) } catch { /* shown as written: no such project */ }
    return <AtlasViewer hub={hub} projectKey={key} />
  }
  return (
    <>
      <PageHeader title={plugin.title} subtitle={plugin.note} />
      <Stack gap={4}>
        <Grid min="150px">
          <StatCard label="Projects" value={<Mono>{rows.length}</Mono>} />
          <StatCard label="Atlases published" value={<Mono>{rows.filter(({ u }) => u.url).length}</Mono>} />
          <StatCard label="Last used" value={when(last) || 'Never'} />
        </Grid>
        {rows.length > 0 && (
          <Section title="Atlases">
            <Grid min="200px">
              {rows.map(({ p, u }) => (
                <AtlasCard key={p.key} title={p.name} subtitle={<>Last used {when(u.last_used)}</>} url={u.url} project={p.key} local={!!u.local}>
                  <Mono>{u.summary.map(x => `${x.value} ${x.label}`).join(' · ')}</Mono>
                </AtlasCard>
              ))}
            </Grid>
          </Section>
        )}
        {rows.length === 0 && <EmptyState title="No projects recorded yet." />}
      </Stack>
    </>
  )
}
