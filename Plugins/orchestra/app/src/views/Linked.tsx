import { Badge, Banner, Button, Card, EmptyState, Grid, Mono, PageHeader, ProjectName, Section, Stack, StatCard } from '@ink/react'
import type { Tone } from '@ink/react'
import { LOCAL } from '../api'
import type { HubData, Plugin } from '../hub'
import { usePoll, useScoped, when } from '../lib'
import { errorText } from '../errorText'
import { Loader } from '../Loader'
import { AtlasCard } from '../AtlasCard'
import { AtlasViewer } from './AtlasViewer'
import { useMark, useProjectWords } from '../marked'
import { dateOf, newest, newestFirst } from './dayList'

type Doing = 'writing' | 'checking' | 'waiting' | 'unknown'
// `anchor`: where the built atlas opens at the ticket, null when it cannot
type LiveJob = {
  plugin: string; name: string; ticket: string | null; anchor: string | null; doing: Doing; since: string | null
  by?: 'lead' // a job its Lead does itself, with no Drafter
}
type LiveProject = {
  key: string; name: string; atlas: boolean; flagged: { key: string; title: string; anchor: string | null }[] | null
  state: 'ok' | 'unreadable'; leads: boolean; jobs: LiveJob[]
}

const EVERY = 4000
const DOING: Record<Doing, { label: string; tone: Tone }> = {
  writing: { label: 'Writing', tone: 'accent' },
  checking: { label: 'Being checked', tone: 'info' },
  waiting: { label: 'Waiting', tone: 'warn' },
  unknown: { label: 'Can’t tell', tone: 'neutral' },
}
/** A row's badge words. A Lead's own job that is waiting is one whose Lead has gone quiet. */
const said = (job: LiveJob) =>
  job.by === 'lead' ? `${job.doing === 'waiting' ? 'Quiet' : DOING[job.doing].label}, by the Lead` : DOING[job.doing].label
const dim = { color: 'var(--ink-text-dim)' } as const
const wraps = { overflowWrap: 'anywhere', minWidth: 0 } as const

function WorkOf({ hub, work }: { hub: HubData; work: LiveProject }) {
  const atlas = `#/charter/atlas/${encodeURIComponent(work.key)}`
  const atlasAt = (anchor: string | null) => (anchor ? `${atlas}/${encodeURIComponent(anchor)}` : atlas)
  const titleOf = (id: string) => hub.plugins.find(p => p.id === id)?.title ?? id.charAt(0).toUpperCase() + id.slice(1)
  const ticket = (t: string) => (/^\d+$/.test(t) ? `#${t}` : t)
  return (
    <Stack gap={3}>
      {work.state === 'unreadable' && (
        <Banner tone="warn">Can’t tell who is working: a Lead’s job list could not be read.</Banner>
      )}
      {work.jobs.length > 0 && (
        <Grid min="240px">
          {work.jobs.map((job, i) => (
            <Card key={`${job.plugin}-${i}`} style={wraps} title={job.name} subtitle={titleOf(job.plugin)}
              aside={<Badge tone={DOING[job.doing].tone} dot>{said(job)}</Badge>}>
              <Stack gap={1}>
                {job.ticket && (
                  <span>Ticket {work.atlas ? <a href={atlasAt(job.anchor)}>{ticket(job.ticket)}</a> : ticket(job.ticket)}</span>
                )}
                {when(job.since) && <span style={dim}>Since {when(job.since)}</span>}
              </Stack>
            </Card>
          ))}
        </Grid>
      )}
      {work.jobs.length === 0 && work.state === 'ok' && <EmptyState title="No Lead is at work." />}
      {!work.atlas && <span style={dim}>No atlas is built here, so flagged tickets cannot be listed.</span>}
      {work.atlas && work.flagged === null && <span style={dim}>The atlas’s ticket list could not be read.</span>}
      {work.flagged?.length === 0 && <span style={dim}>No ticket is flagged in progress in the last atlas build.</span>}
      {!!work.flagged?.length && (
        <Card title="Flagged in progress" subtitle="As of the atlas’s last build">
          <Stack gap={2}>
            {work.flagged.map(t => (
              <span key={t.key} style={wraps}><a href={atlasAt(t.anchor)}><Mono>{t.key}</Mono></a> {t.title}</span>
            ))}
          </Stack>
        </Card>
      )}
    </Stack>
  )
}

/** The jobs being worked on now, read again every few seconds. */
function WorkingNow({ hub, project }: { hub: HubData; project: string }) {
  const state = usePoll<{ projects: LiveProject[] }>(useScoped('api/nest/live'), EVERY)
  const mark = useMark()
  return (
    <Section title="Being worked on now">
      <Loader state={state}>
        {data => {
          // with every project picked, only those that have something to say
          const shown = project ? data.projects
            : data.projects.filter(p => p.jobs.length > 0 || p.state !== 'ok' || !!p.flagged?.length)
          return (
            <Stack gap={4}>
              {state.error && (
                <Banner tone="warn" action={<Button onClick={state.reload}>Retry</Button>}>
                  This is not updating and may be out of date. {errorText(state.error)}
                </Banner>
              )}
              {shown.length === 0 && <EmptyState title="No Lead is at work." />}
              {shown.map(work => (
                <Stack key={work.key} gap={2}>
                  {!project && <h3 style={wraps}><ProjectName name={work.name} mark={mark(work.name, { key: work.key })} /></h3>}
                  <WorkOf hub={hub} work={work} />
                </Stack>
              ))}
            </Stack>
          )
        }}
      </Loader>
    </Section>
  )
}

/** A plugin with no app to frame: why, and its page for each project that has one. */
export function Linked({ hub, plugin, project, route = '' }: { hub: HubData; plugin: Plugin; project: string; route?: string }) {
  const rows = newestFirst(
    hub.projects.filter(p => !p.hidden && (!project || p.key === project))
      .flatMap(p => p.plugins.filter(u => u.plugin === plugin.id).map(u => ({ p, u }))),
    ({ u }) => dateOf(u.last_used),
  )
  const last = newest(rows, ({ u }) => dateOf(u.last_used))
  const words = useProjectWords()
  if (plugin.id === 'charter' && route.startsWith('atlas/')) {
    // atlas/<project key>[/<ticket anchor>]
    const [key, anchor] = route.slice('atlas/'.length).split('/').map(part => {
      try { return decodeURIComponent(part) } catch { return part } // as written: no such project or ticket
    })
    return <AtlasViewer hub={hub} projectKey={key} anchor={anchor} />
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
        {plugin.id === 'charter' && (LOCAL ? <WorkingNow hub={hub} project={project} /> : (
          // the phone is not sent work in progress, so it asks for none
          <Section title="Being worked on now"><span style={dim}>Work in progress is shown on your Mac.</span></Section>
        ))}
        {rows.length > 0 && (
          <Section title="Atlases">
            <Grid min="200px">
              {rows.map(({ p, u }) => (
                <AtlasCard key={p.key} title={words(p.name, { key: p.key })} subtitle={<>Last used {when(u.last_used)}</>} url={u.url} project={p.key} local={!!u.local}>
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
