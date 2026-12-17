import { EmptyState, Grid, Mono, PageHeader, Stack } from '@ink/react'
import type { HubData, Plugin } from '../hub'
import { when } from '../lib'
import { AtlasCard } from '../AtlasCard'

/** A plugin with no app to frame: why, and its page for each project that has one. */
export function Linked({ hub, plugin, project }: { hub: HubData; plugin: Plugin; project: string }) {
  const rows = hub.projects.filter(p => !p.hidden && (!project || p.key === project))
    .flatMap(p => p.plugins.filter(u => u.plugin === plugin.id).map(u => ({ p, u })))
  return (
    <>
      <PageHeader title={plugin.title} subtitle={plugin.note} />
      <Stack gap={3}>
        <Grid min="200px">
          {rows.map(({ p, u }) => (
            <AtlasCard key={p.key} title={p.name} subtitle={<>Last used {when(u.last_used)}</>} url={u.url}>
              <Mono>{u.summary.map(x => `${x.value} ${x.label}`).join(' · ')}</Mono>
            </AtlasCard>
          ))}
        </Grid>
        {rows.length === 0 && <EmptyState title="No projects recorded yet." />}
      </Stack>
    </>
  )
}
