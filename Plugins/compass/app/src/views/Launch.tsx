import { Badge, Banner, Card, DataTable, EmptyState, Grid, Markdown, Panel, Stack } from '@ink/react'
import { apiPath, useLoad } from '../api'
import { Failed, Loaded } from '../components/Loaded'
import { PlainText } from '../components/PlainText'
import { ProjectView } from '../components/ProjectView'
import type { Project } from '../project'
import type { DraftFile, LaunchPart, ReleaseItem, ReleaseRow, ResultRow, Results, ResultsFile } from '../types'

const NEEDS_QUEUE = 'Launch needs a queue of ticket files. This project has none yet.'
const PARTS: Record<LaunchPart, { name: string; make: string }> = {
  results: { name: 'results', make: 'report results' },
  notes: { name: 'release notes', make: 'draft the release notes' },
  announcement: { name: 'announcement', make: 'draft the announcement' },
}

const listed = (words: string[], last: string) =>
  words.length < 2 ? words.join('') : `${words.slice(0, -1).join(', ')} ${last} ${words[words.length - 1]}`

function Missing({ missing }: { missing: LaunchPart[] }) {
  if (missing.length === 0) return null
  const make = listed(missing.map(p => PARTS[p].make), 'or')
  return (
    <Panel>
      Missing: {listed(missing.map(p => PARTS[p].name), 'and')}. {make.charAt(0).toUpperCase() + make.slice(1)} with <code>/compass:run</code>.
    </Panel>
  )
}

/** A measure's result, always in words. */
function Result({ result }: { result: string }) {
  return <span className="nowrap"><Badge tone={result === 'met' ? 'ok' : result === 'not met' ? 'bad' : 'neutral'}>{result}</Badge></span>
}

type Row = ResultRow & { key: string }

const fileName = (path: string) => path.slice(path.lastIndexOf('/') + 1)

function ResultsTable({ results, release }: { results: Results; release: string }) {
  // a row names its spec by path; the file's list of specs gives each its title
  const spec = (path: string) => results.specs.find(s => fileName(s.link) === fileName(path))?.title || path
  return (
    <Card flush className="wraps results">
      <DataTable<Row>
        rows={results.rows.map((r, i) => ({ ...r, key: String(i) }))}
        rowKey={r => r.key}
        caption={`Results of ${release}`}
        columns={[
          { key: 'measure', header: 'Measure', cell: r => <div className="title-cell measure-cell"><strong className="two-lines" title={r.measure}>{r.measure}</strong></div> },
          { key: 'spec', header: 'Spec', narrowHide: true, cell: r => <div className="text-cell">{spec(r.spec)}</div> },
          { key: 'result', header: 'Result', cell: r => <Result result={r.result} /> },
          { key: 'data', header: 'Data source', narrowHide: true, cell: r => <div className="text-cell">{r.data_source}</div> },
          { key: 'evidence', header: 'Evidence', narrowHide: true, cell: r => <div className="text-cell">{r.evidence}</div> },
        ]}
        detailLabel={r => `Details of ${r.measure}`}
        detail={r => (
          <Stack gap={1} className="wrap">
            <p>{r.measure}</p>
            <p>Spec: {spec(r.spec)}</p>
            <p>Data source: {r.data_source}</p>
            <p>Evidence: {r.evidence}</p>
          </Stack>
        )}
      />
    </Card>
  )
}

function ResultsPart({ file, release, onRetry }: { file: ResultsFile; release: string; onRetry: () => void }) {
  if (file.error) return <Failed onRetry={onRetry}>{file.error}</Failed>
  if (!file.parsed) return <PlainText what="The results file" text={file.text ?? ''} onRetry={onRetry} />
  return <ResultsTable results={file.parsed} release={release} />
}

function DraftCard({ title, file, onRetry }: { title: string; file: DraftFile; onRetry: () => void }) {
  return (
    <Card className="document">
      <Stack gap={3}>
        <h3>{title}</h3>
        {file.error
          ? (
            <>
              <div><Badge tone="bad">Cannot be read</Badge></div>
              <Failed onRetry={onRetry}>{file.error}</Failed>
            </>
          )
          : (
            <>
              <div>
                {file.draft
                  ? <Badge tone="info">draft, not sent</Badge>
                  : <Badge>{file.status ? `Status: ${file.status}` : 'No status line'}</Badge>}
              </div>
              <p className="path">{file.path}</p>
              {file.parsed
                ? <Markdown text={file.parsed.body} />
                : (
                  <>
                    <p className="dim small">Does not follow its format, so shown as plain text.</p>
                    <Markdown text={file.text ?? ''} />
                  </>
                )}
            </>
          )}
      </Stack>
    </Card>
  )
}

function Release({ project, release, queue }: { project: string; release: ReleaseRow; queue: boolean }) {
  const load = useLoad<ReleaseItem>(apiPath('item', project, { kind: 'release', id: release.id }))
  return (
    <Stack gap={3}>
      <h2 className="wrap">{release.title}</h2>
      {queue && !release.in_queue && <p className="dim small">Not a release in the queue’s releases.md.</p>}
      <Loaded load={load} what={`the launch files of ${release.title}`}>
        {item => (
          <>
            {item.results && <ResultsPart file={item.results} release={item.title} onRetry={load.retry} />}
            {(item.notes || item.announcement) && (
              <Grid min="18rem" gap={4}>
                {item.notes && <DraftCard title="Release notes" file={item.notes} onRetry={load.retry} />}
                {item.announcement && <DraftCard title="Announcement" file={item.announcement} onRetry={load.retry} />}
              </Grid>
            )}
            <Missing missing={item.missing} />
          </>
        )}
      </Loaded>
    </Stack>
  )
}

export function Launch({ project }: { project: Project }) {
  return (
    <ProjectView title="Launch" subtitle="Results first: did each release do what its specs said?" project={project}>
      {listing => {
        const { queue, releases } = listing.launch
        if (releases.length === 0) {
          return (
            <EmptyState title="No launch files yet">
              Release notes, an announcement and results go here. Draft release notes or report results with <code>/compass:run</code>.
              {!queue && ` ${NEEDS_QUEUE}`}
            </EmptyState>
          )
        }
        return (
          <Stack gap={6}>
            {!queue && <Banner tone="warn">{NEEDS_QUEUE}</Banner>}
            {releases.map(r => <Release key={r.id} project={listing.key} release={r} queue={queue} />)}
          </Stack>
        )
      }}
    </ProjectView>
  )
}
