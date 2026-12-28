import { Badge, Banner, Button, Card, DataTable, EmptyState, LevelBadge, type DataColumn } from '@ink/react'
import { apiPath, useLoad } from '../api'
import { Desk } from '../components/Desk'
import { Failed, Loaded } from '../components/Loaded'
import { NoRows, ProjectView } from '../components/ProjectView'
import { CountBadges } from '../components/Results'
import { Plain } from '../components/Text'
import type { Project } from '../project'
import { go } from '../router'
import type { DriftFinding, DriftItem, DriftRow } from '../types'

/** Only "clean" may look clean. */
function StateBadge({ report }: { report: DriftRow }) {
  if (report.state === 'clean') return <Badge tone="ok">No findings</Badge>
  if (report.state === 'findings' && report.counts) return <CountBadges counts={report.counts} />
  if (report.state === 'partial') return <Badge tone="warn">Partial</Badge>
  if (report.state === 'nothing') return <Badge tone="warn">Nothing was scanned</Badge>
  return <Badge tone="warn">Cannot be told</Badge>
}

const where = (f: DriftFinding) => `${f.file}:${f.line}`

const COLUMNS: DataColumn<DriftFinding>[] = [
  { key: 'level', header: 'Level', cell: f => <LevelBadge level={f.level} /> },
  {
    key: 'finding', header: 'Finding', cell: f => (
      <div className="text-cell">
        {f.title}. {f.fix}
        <div className="under path">{where(f)}</div>
      </div>
    ),
  },
  { key: 'where', header: 'Where', narrowHide: true, cell: f => <div className="path text-cell">{where(f)}</div> },
]

function Report({ project, id }: { project: string; id: string }) {
  const load = useLoad<DriftItem>(apiPath('item', project, { kind: 'drift', id }))
  return (
    <Loaded load={load} what="the report">
      {report => {
        const c = report.counts
        return (
          <>
            <h2 className="wrap">Report of {report.date || report.id}</h2>
            <p className="path">{report.path}</p>
            {report.scanned !== null && c && (
              <p className="dim">{report.scanned} files scanned · {c.critical} critical, {c.medium} medium, {c.low} low.</p>
            )}
            <div><StateBadge report={report} /></div>
            {report.error && <Failed onRetry={load.retry}>{report.error}</Failed>}
            {report.state === 'partial' && (
              <Banner tone="bad" action={<Button onClick={load.retry}>Read again</Button>}>
                <div>Partial report: {report.not_scanned.length} not scanned. This is not a clean result.</div>
                {report.not_scanned.map(s => <div key={s.file} className="wrap">{s.file}: {s.why}</div>)}
              </Banner>
            )}
            {report.state === 'nothing' && (
              <Banner tone="warn">Nothing was scanned, so this report says nothing about drift.</Banner>
            )}
            {report.state === 'clean' && <EmptyState title="No findings">Every file in the report was scanned.</EmptyState>}
            {report.state === 'unreadable' && report.text !== null && (
              <>
                <Banner tone="warn">This file does not follow the report format, so it is shown as plain text.</Banner>
                <Plain text={report.text} />
              </>
            )}
            {report.findings.length > 0 && (
              <Card flush className="wraps">
                <DataTable rows={report.findings} columns={COLUMNS} rowKey={f => `${where(f)} ${f.level} ${f.title} ${f.fix}`}
                  caption="Findings" maxRows={report.findings.length * 4 + 2} />
              </Card>
            )}
          </>
        )
      }}
    </Loaded>
  )
}

export function Drift({ project, selected }: { project: Project; selected: string }) {
  return (
    <ProjectView title="Ink drift" subtitle="Where apps drift from Ink, newest report first." what="the drift reports"
      things="drift reports" project={project}>
      {listing => listing.drift.length === 0
        ? (
          <NoRows unsure={listing.problems.length > 0} title="No drift report yet">
            Ask for one with <code>/atelier:design ink drift</code>.
          </NoRows>
        )
        : (
          <Desk<DriftRow> rows={listing.drift} title={r => r.date || r.id} below={r => <StateBadge report={r} />}
            broken={r => r.error !== null}
            heading="Report" caption="Drift reports" backLabel="All reports" selected={selected}
            onSelect={id => go('drift', id)}
            document={r => <Report project={listing.key} id={r.id} />} />
        )}
    </ProjectView>
  )
}
