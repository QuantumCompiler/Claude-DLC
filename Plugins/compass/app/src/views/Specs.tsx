import { Banner, Card, EmptyState, LevelBadge, Markdown, Panel, Stack } from '@ink/react'
import { apiPath, useLoad } from '../api'
import { Desk } from '../components/Desk'
import { Failed, Loaded } from '../components/Loaded'
import { ProjectView } from '../components/ProjectView'
import { ReviewResult } from '../components/ReviewResult'
import type { Project } from '../project'
import { go } from '../router'
import type { Review, SpecItem } from '../types'

function ReviewBelow({ review }: { review: Review }) {
  const day = (review.finished || review.started).slice(0, 10)
  return (
    <Stack gap={3}>
      <Stack row wrap align="center" gap={2}>
        <h3>Review</h3>
        <ReviewResult review={review} />
        {day && <span className="dim small nowrap">{day}</span>}
      </Stack>
      {review.state === 'not-reviewed' && (
        <EmptyState title="Not reviewed">Run the review with <code>/compass:run</code>.</EmptyState>
      )}
      {review.state === 'running' && <Banner tone="warn">The review is still running. This is not a pass.</Banner>}
      {review.state === 'unfinished' && (
        <Banner tone="warn">
          <span className="wrap">
            The review did not finish{review.reason ? `: ${review.reason}` : ''}. This is not a pass. Run it again with <code>/compass:run</code>.
          </span>
        </Banner>
      )}
      {review.state === 'reviewed' && review.findings.length === 0 && <p>The review finished and found nothing to fix.</p>}
      {review.findings.map((f, i) => (
        <Card key={i} className="document">
          <Stack gap={2}>
            <Stack row wrap align="center" gap={2}>
              <LevelBadge level={f.level} />
              <span className="dim small">{f.kind}</span>
            </Stack>
            <h4>{f.title}</h4>
            {f.quote && <Panel className="quote">{f.quote}</Panel>}
            {f.fix && <p><strong>Fix:</strong> {f.fix}</p>}
          </Stack>
        </Card>
      ))}
    </Stack>
  )
}

function Spec({ project, id }: { project: string; id: string }) {
  const load = useLoad<SpecItem>(apiPath('item', project, { kind: 'spec', id }))
  return (
    <Loaded load={load} what="the spec and its review">
      {spec => (
        <>
          <Card className="document">
            <Stack gap={3}>
              <h2>{spec.title}</h2>
              <p className="path">{spec.path}</p>
              {spec.error
                ? <Failed onRetry={load.retry}>{spec.error}</Failed>
                : <Markdown text={spec.text ?? ''} skipTitle />}
            </Stack>
          </Card>
          <ReviewBelow review={spec.review} />
        </>
      )}
    </Loaded>
  )
}

export function Specs({ project, selected }: { project: Project; selected: string }) {
  return (
    <ProjectView title="Specs" subtitle="Each spec with its last review." project={project}>
      {listing => (
        <>
          {listing.reviews.note && <Banner tone="warn"><span className="wrap">{listing.reviews.note}</span></Banner>}
          {listing.specs.length === 0
            ? <EmptyState title="No specs yet">Specs go here. Write one from an idea with <code>/compass:run</code>.</EmptyState>
            : (
              <Desk rows={listing.specs} heading="Spec" caption="Specs" backLabel="All specs" selected={selected}
                onSelect={id => go('specs', id)}
                columns={[{ key: 'review', header: 'Last review', cell: r => <ReviewResult review={r.review} /> }]}
                document={r => <Spec project={listing.key} id={r.id} />} />
            )}
        </>
      )}
    </ProjectView>
  )
}
