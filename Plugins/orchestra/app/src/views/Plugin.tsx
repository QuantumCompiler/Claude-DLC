import { Banner, Card, EmptyState, Grid, Mono, PageHeader, RunsList, Section, Stack, StatCard, type RunRow } from '@ink/react'
import type { HubData, Plugin } from '../hub'
import { Loader } from '../Loader'
import { usePoll, useScoped } from '../lib'
import { UnitToggle, useUnit } from '../unit'
import { estMark } from './costsView'
import { forList, openRun } from './Runs'
import { useProjectWords } from '../marked'

type PluginData = {
  id: string
  title: string
  version: string
  plugin_on: boolean
  routines_on: boolean
  enable: string
  commands: { name: string; hint: string }[]
  start: string
  routines: { name: string; description: string }[]
  runs: (RunRow & { parent?: string })[]
}
type Cost = { session: string; last?: string; total_usd?: number; estimated_calls?: number }

/** The text of a plugin's file, with what it wraps in backticks shown as code. */
const marked = (text: string) => text.split(/`([^`]+)`/).map((part, i) => (i % 2 ? <Mono key={i}>{part}</Mono> : part))

/** Names with what they say, one under the other, so long text wraps on a narrow screen. */
function Entries({ rows, none }: { rows: { name: string; text: string }[]; none: string }) {
  if (rows.length === 0) return <EmptyState title={none} />
  return (
    <Card>
      <Stack gap={3}>
        {rows.map(r => (
          <Stack key={r.name} gap={1} style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
            <div><Mono>{r.name}</Mono></div>
            {r.text && <span style={{ color: 'var(--ink-text-dim)' }}>{marked(r.text)}</span>}
          </Stack>
        ))}
      </Stack>
    </Card>
  )
}

/** The page Orchestra draws for a plugin with no app of its own. */
export function PluginPage({ hub, plugin, project }: { hub: HubData; plugin: Plugin; project: string }) {
  const state = usePoll<PluginData>(useScoped(`api/plugin?id=${encodeURIComponent(plugin.id)}`), 30000)
  const costs = usePoll<{ sessions: Cost[] }>(useScoped('api/costs'))
  const { unit } = useUnit()
  const words = useProjectWords()
  const found = project ? hub.projects.find(p => p.key === project) : undefined
  const where = found ? words(found.name, { key: found.key }) : ''
  return (
    <>
      <PageHeader title={plugin.title} actions={<UnitToggle />} />
      <Loader state={state}>
        {d => (
          <Stack gap={4}>
            <Grid min="150px">
              <StatCard label="Plugin" value={d.plugin_on ? 'On' : 'Off'} note={d.version ? <>version <Mono>{d.version}</Mono></> : undefined} />
              <StatCard label="Routines in Orchestra" value={d.routines_on ? 'On' : 'Off'} />
              <StatCard label="Recent runs" value={<Mono>{d.runs.length}</Mono>} />
            </Grid>
            {!d.plugin_on ? (
              <Banner tone="warn">
                {d.title} is off{where ? ` for ${where}` : ''}. To turn it on, run <Mono>{d.enable}</Mono>, then start a new session.
              </Banner>
            ) : !d.routines_on ? (
              <Banner tone="info">
                Orchestra does not run {d.title}'s routines yet: add <Mono>{d.id}</Mono> to the setting <Mono>personas.enabled</Mono> on
                Orchestra's <a href="#/settings">Settings page</a>.
              </Banner>
            ) : null}
            <Section title="Commands">
              <Entries rows={d.commands.map(c => ({ name: c.name, text: c.hint }))} none="No commands." />
            </Section>
            <Section title="Routines">
              <Entries rows={d.routines.map(r => ({ name: r.name, text: r.description }))} none="No routines." />
            </Section>
            <Section title="Recent runs">
              <div style={{ minWidth: 0 }}>
                {d.runs.length === 0 ? (
                  <EmptyState title={`There are no ${d.title} runs yet${where ? ` in ${where}` : ''}.`}>
                    {d.start ? <><Mono>{d.start}</Mono> starts one.</> : null}
                  </EmptyState>
                ) : (
                  <Stack gap={4}>
                    {estMark(costs.data?.sessions ?? [], unit) ? <Banner tone="info">Some day totals are estimates (est.): fast calls on a model with no fast price.</Banner> : null}
                    {/* the list's day totals are dollars: in Usage mode they are left out (null = not in) */}
                    <RunsList rows={d.runs.map(forList).map(r => (r.name ? { ...r, name: words(r.name) } : r))} costs={unit === 'usage' ? null : costs.data?.sessions ?? null} onOpen={openRun}
                      storageKey={`orchestra-plugin-${d.id}`} previousOpen={false} empty={`There are no ${d.title} runs yet.`} />
                  </Stack>
                )}
              </div>
            </Section>
          </Stack>
        )}
      </Loader>
    </>
  )
}
