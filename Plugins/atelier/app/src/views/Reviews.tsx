import { Banner, Button, Card, CollapsibleSection, EmptyState, Stack } from '@ink/react'
import { apiPath, useLoad } from '../api'
import { Desk } from '../components/Desk'
import { Failed, Loaded } from '../components/Loaded'
import { NoRows, ProjectView } from '../components/ProjectView'
import { Findings, ResultBadge } from '../components/Results'
import { Plain } from '../components/Text'
import type { Project } from '../project'
import { go } from '../router'
import type { Result, UiReviewRow, UsabilityItem, UsabilityRow } from '../types'

type Row =
  | { id: string; kind: 'usability'; review: UsabilityRow }
  | { id: string; kind: 'ui'; review: UiReviewRow }

/** A design review's name carries when it ran, so two runs of one ticket read differently. */
function title(row: Row): string {
  if (row.kind === 'usability') return `Usability: ${row.review.id}`
  const { id, ticket, base, result } = row.review
  const what = ticket ? `Design: change for ticket ${ticket}` : `Design: change${base ? ` against ${base}` : ''}`
  return `${what} · ${result.started ? result.started.slice(0, 16).replace('T', ' ') : `run ${id}`}`
}

/** Why a review that is not a finished one says nothing. */
function NotAPass({ result }: { result: Result }) {
  const lead = result.state === 'running'
    ? 'The newest review is still running'
    : result.state === 'unfinished'
      ? 'The newest review did not finish'
      : 'It cannot be told whether the newest review finished'
  return (
    <Banner tone="warn">
      <span className="wrap">{lead}{result.reason ? `: ${result.reason}` : ''}. This is not a pass.</span>
    </Banner>
  )
}

function Passed() {
  return <EmptyState title="No findings">The review finished and found nothing to fix.</EmptyState>
}

function Usability({ project, id }: { project: string; id: string }) {
  const load = useLoad<UsabilityItem>(apiPath('item', project, { kind: 'usability', id }))
  return (
    <Loaded load={load} what="the review">
      {review => {
        const { result, parsed } = review
        const finished = result.state === 'reviewed'
        return (
          <>
            <h2 className="wrap">Usability review: {review.id}</h2>
            {review.path && <p className="path">{review.path}</p>}
            <div><ResultBadge result={result} /></div>
            {review.error && <Failed onRetry={load.retry}>{review.error}</Failed>}
            {!finished && <NotAPass result={result} />}
            {finished && result.findings.length === 0 && <Passed />}
            {finished && <Findings findings={result.findings} />}
            {!!parsed?.rejected && finished && (
              <p className="dim">Left out as not a finding of a reviewed file and line: {parsed.rejected}.</p>
            )}
            {!finished && parsed && (
              <CollapsibleSection title="The file on disk, which is not this result" defaultOpen={false}>
                <Stack gap={3}>
                  {parsed.findings.length === 0 && <p>The file lists no findings.</p>}
                  <Findings findings={parsed.findings} />
                </Stack>
              </CollapsibleSection>
            )}
            {!parsed && review.text !== null && (
              <Card className="document">
                <Stack gap={3}>
                  <p>This file does not follow the review format, so it is shown as plain text.</p>
                  <Plain text={review.text} />
                </Stack>
              </Card>
            )}
          </>
        )
      }}
    </Loaded>
  )
}

function Ui({ review }: { review: UiReviewRow }) {
  const { result } = review
  return (
    <>
      <h2 className="wrap">{title({ id: '', kind: 'ui', review })}</h2>
      <p className="path">
        run {review.id}{review.base && ` · against ${review.base}`}
      </p>
      <div><ResultBadge result={result} /></div>
      {result.state !== 'reviewed' && <NotAPass result={result} />}
      {result.state === 'reviewed' && result.findings.length === 0 && <Passed />}
      {result.state === 'reviewed' && <Findings findings={result.findings} />}
    </>
  )
}

export function Reviews({ project, selected }: { project: Project; selected: string }) {
  return (
    <ProjectView title="Reviews" subtitle="Usability and design reviews." what="the reviews and their runs" things="reviews"
      project={project}>
      {(listing, retry) => {
        const rows: Row[] = [
          ...listing.usability.map(review => ({ id: `u:${review.id}`, kind: 'usability' as const, review })),
          ...listing.ui_reviews.runs.map(review => ({ id: `d:${review.id}`, kind: 'ui' as const, review })),
        ]
        return (
          <>
            {!listing.records.complete && (
              <Banner tone="warn" action={<Button onClick={retry}>Retry</Button>}>
                {listing.records.note ?? 'Some run records cannot be read'}, so it cannot be told whether the newest reviews
                finished. Nothing here counts as a pass without that.
              </Banner>
            )}
            <p className="dim">{listing.ui_reviews.note}</p>
            {rows.length === 0
              ? (
                <NoRows unsure={listing.problems.length > 0 || !listing.records.complete} title="No reviews yet">
                  Ask for a usability or design review with <code>/atelier:design</code>.
                </NoRows>
              )
              : (
                <Desk<Row> rows={rows} title={title} below={r => <ResultBadge result={r.review.result} />}
                  broken={r => r.kind === 'usability' && r.review.error !== null}
                  heading="Review" caption="Reviews" backLabel="All reviews" selected={selected}
                  onSelect={id => go('reviews', id)}
                  document={r => r.kind === 'usability'
                    ? <Usability project={listing.key} id={r.review.id} />
                    : <Ui review={r.review} />} />
              )}
          </>
        )
      }}
    </ProjectView>
  )
}
