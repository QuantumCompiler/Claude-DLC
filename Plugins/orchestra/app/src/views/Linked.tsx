import { Card, EmptyState, PageHeader, Stack } from '@ink/react'
import type { HubData, Plugin } from '../hub'
import { when } from '../lib'

/** A plugin with no app to frame: why, and its page for each project that has one. */
export function Linked({ hub, plugin, project }: { hub: HubData; plugin: Plugin; project: string }) {
  const rows = hub.projects.filter(p => !p.hidden && (!project || p.key === project))
    .flatMap(p => p.plugins.filter(u => u.plugin === plugin.id).map(u => ({ p, u })))
  return (
    <>
      <PageHeader title={plugin.title} subtitle={plugin.note} />
      <Stack gap={3}>
        {rows.map(({ p, u }) => (
          <Card key={p.key} title={p.name} subtitle={<>Last used {when(u.last_used)}</>}>
            <Stack gap={2}>
              <span>{u.summary.map(x => `${x.value} ${x.label}`).join(' · ')}</span>
              {u.url && <a href={u.url} target="_blank" rel="noreferrer">Open the atlas</a>}
            </Stack>
          </Card>
        ))}
        {rows.length === 0 && <EmptyState title="No projects recorded yet." />}
      </Stack>
    </>
  )
}
