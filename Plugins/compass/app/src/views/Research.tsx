import { Card, CollapsibleSection, EmptyState, Markdown, Stack } from '@ink/react'
import { apiPath, useLoad } from '../api'
import { Desk } from '../components/Desk'
import { Failed, Loaded } from '../components/Loaded'
import { ProjectView } from '../components/ProjectView'
import type { Project } from '../project'
import { go } from '../router'
import type { Research as Topic, ResearchItem, SourcesLog } from '../types'

function Parsed({ topic }: { topic: Topic }) {
  return (
    <>
      <h3>Question</h3>
      <Markdown text={topic.question} />
      <h3>Findings</h3>
      {topic.claims.length === 0 && <p>None.</p>}
      {topic.claims.map((c, i) => (
        <Stack key={i} gap={1}>
          <Markdown text={c.claim} />
          <p className="dim small wrap">{c.sources.join(', ')} · {c.confidence}</p>
        </Stack>
      ))}
      <h3>Users</h3>
      <Markdown text={topic.users} />
      <h3>What is not known</h3>
      <Markdown text={topic.not_known.length ? topic.not_known.map(x => `- ${x}`).join('\n') : 'None.'} />
    </>
  )
}

function Sources({ log, onRetry }: { log: SourcesLog; onRetry: () => void }) {
  return (
    <CollapsibleSection title="Sources log" count={log.parsed?.length} defaultOpen={false}>
      {log.error
        ? <Failed onRetry={onRetry}>{log.error}</Failed>
        : (
          <Card className="document">
            {log.parsed
              ? (
                <Stack gap={3}>
                  {log.parsed.map(s => (
                    <Stack key={s.url} gap={1}>
                      <p className="path">{s.url}{s.read && ` · read ${s.read}`}</p>
                      {s.passage && <p className="wrap">{s.passage}</p>}
                      {s.quotes.map((q, i) => <p key={i} className="dim wrap">“{q}”</p>)}
                    </Stack>
                  ))}
                </Stack>
              )
              : <Markdown text={log.text ?? ''} />}
          </Card>
        )}
    </CollapsibleSection>
  )
}

function ResearchTopic({ project, id }: { project: string; id: string }) {
  const load = useLoad<ResearchItem>(apiPath('item', project, { kind: 'research', id }))
  return (
    <Loaded load={load} what="the topic and its sources log">
      {topic => (
        <>
          <Card className="document">
            <Stack gap={3}>
              <h2>{topic.title}</h2>
              <p className="path">{topic.path}{topic.date && <> · <span className="nowrap">{topic.date}</span></>}</p>
              {topic.error
                ? <Failed onRetry={load.retry}>{topic.error}</Failed>
                : topic.parsed
                  ? <Parsed topic={topic.parsed} />
                  : <Markdown text={topic.text ?? ''} skipTitle />}
            </Stack>
          </Card>
          {topic.sources_log && <Sources log={topic.sources_log} onRetry={load.retry} />}
        </>
      )}
    </Loaded>
  )
}

export function Research({ project, selected }: { project: Project; selected: string }) {
  return (
    <ProjectView title="Research" subtitle="Each topic with its claims and their sources." project={project}>
      {listing => listing.research.length === 0
        ? <EmptyState title="No topics yet">Research topics go here. Research one with <code>/compass:run</code>.</EmptyState>
        : (
          <Desk rows={[...listing.research].sort((a, b) => b.date.localeCompare(a.date))} heading="Topic" caption="Research topics"
            backLabel="All topics" selected={selected} onSelect={id => go('research', id)}
            columns={[
              { key: 'date', header: 'Date', cell: r => <span className="dim nowrap">{r.date}</span> },
              { key: 'claims', header: 'Claims', numeric: true, cell: r => r.claims ?? '—' },
            ]}
            document={r => <ResearchTopic project={listing.key} id={r.id} />} />
        )}
    </ProjectView>
  )
}
