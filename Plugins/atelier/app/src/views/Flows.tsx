import { Banner, Card, CollapsibleSection, Stack } from '@ink/react'
import { apiPath, useLoad } from '../api'
import { Desk } from '../components/Desk'
import { Failed, Loaded } from '../components/Loaded'
import { NoRows, ProjectView } from '../components/ProjectView'
import { Plain, Prose } from '../components/Text'
import type { Project } from '../project'
import { go } from '../router'
import type { FlowItem, FlowRow } from '../types'

function Flow({ project, id }: { project: string; id: string }) {
  const load = useLoad<FlowItem>(apiPath('item', project, { kind: 'flow', id }))
  return (
    <Loaded load={load} what="the flow">
      {flow => (
        <Card className="document">
          <Stack gap={3}>
            <h2 className="wrap">Flows: {flow.id}</h2>
            <p className="path">{flow.path}</p>
            {flow.error && <Failed onRetry={load.retry}>{flow.error}</Failed>}
            {flow.parsed
              ? flow.parsed.sections.map(s => (
                <CollapsibleSection key={s.heading} title={s.heading}><Prose text={s.text} /></CollapsibleSection>
              ))
              : flow.text !== null && (
                <>
                  <Banner tone="warn">This file does not follow the flows format, so it is shown as plain text.</Banner>
                  <Plain text={flow.text} />
                </>
              )}
          </Stack>
        </Card>
      )}
    </Loaded>
  )
}

export function Flows({ project, selected }: { project: Project; selected: string }) {
  return (
    <ProjectView title="Flows" subtitle="Journeys, screen map and states, as written." what="the flows" things="flows"
      project={project}>
      {listing => listing.flows.length === 0
        ? (
          <NoRows unsure={listing.problems.length > 0} title="No flows yet">
            Ask for a ticket’s flows with <code>/atelier:design</code>.
          </NoRows>
        )
        : (
          <Desk<FlowRow> rows={listing.flows} title={r => r.id} broken={r => r.error !== null}
            heading="Flow" caption="Flows" backLabel="All flows" selected={selected}
            onSelect={id => go('flows', id)}
            document={r => <Flow project={listing.key} id={r.id} />} />
        )}
    </ProjectView>
  )
}
