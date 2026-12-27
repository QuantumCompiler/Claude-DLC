import { Badge, Banner, Card, DataTable, EmptyState, Markdown, Segmented, Stack } from '@ink/react'
import { Failed } from '../components/Loaded'
import { PlainText } from '../components/PlainText'
import { ProjectView } from '../components/ProjectView'
import type { Project } from '../project'
import { go } from '../router'
import type { Priority, Status, Strategy as Plan, StrategyEntry, StrategyView } from '../types'

/** A file's status line, in its own words: only "decided by the user" looks decided. */
function StatusLine({ status, status_kind }: Status) {
  if (!status) return <Badge>No status line</Badge>
  const tone = status_kind === 'decided' ? 'ok' : status_kind === 'proposal' ? 'warn' : 'neutral'
  return <Badge tone={tone}>Status: {status}</Badge>
}

function Entries({ title, entries }: { title: string; entries: StrategyEntry[] }) {
  return (
    <>
      <h3>{title}</h3>
      {entries.length === 0 && <p>None.</p>}
      {entries.map((e, i) => (
        <Stack key={i} gap={1}>
          <p className="wrap"><strong>{e.title}</strong></p>
          {e.detail.length > 0 && <Markdown text={e.detail.join('\n')} />}
          {e.why && <p className="wrap">Why: {e.why}</p>}
          {e.sources.map((s, j) => <p key={j} className="dim small wrap">Source: {s}</p>)}
          {e.evidence.map((s, j) => <p key={j} className="dim small wrap">Evidence: {s}</p>)}
        </Stack>
      ))}
    </>
  )
}

function Parsed({ plan }: { plan: Plan }) {
  return (
    <>
      <Entries title="Goals" entries={plan.goals} />
      <Entries title="Next" entries={plan.next} />
      <Entries title="Dropped" entries={plan.dropped} />
      <h3>Not known</h3>
      {plan.not_known.length === 0
        ? <p>None.</p>
        : <ul className="points">{plan.not_known.map((x, i) => <li key={i}>{x}</li>)}</ul>}
    </>
  )
}

function Reasons({ file, onRetry }: { file: StrategyView['strategy']; onRetry: () => void }) {
  if (file.error) return <Failed onRetry={onRetry}>{file.error}</Failed>
  if (!file.exists) {
    return <EmptyState title="No strategy yet">The strategy goes here. Weigh your ideas against the goals with <code>/compass:run</code>.</EmptyState>
  }
  if (!file.parsed) {
    return (
      <Stack gap={3}>
        <div><StatusLine status={file.status} status_kind={file.status_kind} /></div>
        <PlainText what="The strategy" text={file.text ?? ''} onRetry={onRetry} />
      </Stack>
    )
  }
  return (
    <Card className="document">
      <Stack gap={3}>
        <div><StatusLine status={file.status} status_kind={file.status_kind} /></div>
        <p className="path">{file.path}</p>
        <Parsed plan={file.parsed} />
      </Stack>
    </Card>
  )
}

type PriorityRow = Priority & { key: string }

function PriorityTable({ rows }: { rows: Priority[] }) {
  if (rows.length === 0) return <Card><p>No priorities in the file.</p></Card>
  return (
    <Card flush className="wraps">
      <DataTable<PriorityRow>
        rows={rows.map((r, i) => ({ ...r, key: String(i) }))}
        rowKey={r => r.key}
        caption="Priorities"
        columns={[
          { key: 'ticket', header: 'Ticket', cell: r => <div className="title-cell"><strong className="two-lines" title={r.ticket}>{r.ticket}</strong></div> },
          { key: 'priority', header: 'Priority', cell: r => <span className="nowrap">{r.priority}</span> },
          { key: 'reason', header: 'Why', narrowHide: true, cell: r => <div className="text-cell">{r.reason}</div> },
        ]}
        detailLabel={r => `Details of ${r.ticket}`}
        detail={r => (
          <Stack gap={1} className="wrap">
            <p>{r.ticket}</p>
            <p>Why: {r.reason}</p>
            {r.release && <p>Release: {r.release}</p>}
            {r.source && <p>Source: {r.source}</p>}
          </Stack>
        )}
      />
    </Card>
  )
}

function Priorities({ file, onRetry }: { file: StrategyView['priorities']; onRetry: () => void }) {
  return (
    <Stack gap={3}>
      <Stack row wrap align="center" gap={2} style={{ justifyContent: 'space-between' }}>
        <h2>Priorities</h2>
        {file.exists && !file.error && <StatusLine status={file.status} status_kind={file.status_kind} />}
      </Stack>
      {file.error
        ? <Failed onRetry={onRetry}>{file.error}</Failed>
        : !file.exists
          ? <EmptyState title="No priorities yet">The order of work goes here. Weigh your ideas against the goals with <code>/compass:run</code>.</EmptyState>
          : file.parsed
            ? <PriorityTable rows={file.parsed} />
            : <PlainText what="The priorities file" text={file.text ?? ''} onRetry={onRetry} />}
    </Stack>
  )
}

function RoadmapPart({ roadmap, onRetry }: { roadmap: StrategyView['roadmap']; onRetry: () => void }) {
  if (roadmap.error) return <Failed onRetry={onRetry}>{roadmap.error}</Failed>
  const note = roadmap.from_queue ? roadmap.note : null
  if (roadmap.text === null) {
    return note
      ? <EmptyState title="No roadmap from Compass">{note}</EmptyState>
      : <EmptyState title="No roadmap yet">The roadmap goes here. Weigh your ideas against the goals with <code>/compass:run</code>.</EmptyState>
  }
  return (
    <Stack gap={4}>
      {note && <Banner>{note}</Banner>}
      <Card className="document">
        <Stack gap={3}>
          <p className="path">{roadmap.path}</p>
          <Markdown text={roadmap.text} />
        </Stack>
      </Card>
    </Stack>
  )
}

export function Strategy({ project, selected }: { project: Project; selected: string }) {
  const part = selected === 'roadmap' ? 'roadmap' : 'strategy'
  return (
    <ProjectView title="Strategy" project={project}
      subtitle={part === 'roadmap' ? 'The roadmap file as written.' : 'The reasons, with the order of work beside them.'}
      actions={(
        <div className="part-switch">
          <Segmented label="Strategy or roadmap" value={part} onChange={v => go('strategy', v === 'roadmap' ? v : '')}
            options={[{ value: 'strategy', label: 'Strategy' }, { value: 'roadmap', label: 'Roadmap' }]} />
        </div>
      )}>
      {(listing, retry) => {
        const view = listing.strategy
        if (!view) return null
        if (part === 'roadmap') return <RoadmapPart roadmap={view.roadmap} onRetry={retry} />
        if (!view.strategy.exists && !view.priorities.exists) {
          return <EmptyState title="No strategy yet">The strategy goes here. Weigh your ideas against the goals with <code>/compass:run</code>.</EmptyState>
        }
        return (
          <div className="beside-box">
            <div className="beside">
              <Reasons file={view.strategy} onRetry={retry} />
              <Priorities file={view.priorities} onRetry={retry} />
            </div>
          </div>
        )
      }}
    </ProjectView>
  )
}
