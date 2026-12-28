import type { ReactNode } from 'react'
import { Banner, Button, EmptyState, PageHeader, Stack } from '@ink/react'
import { apiPath, useLoad } from '../api'
import type { Project } from '../project'
import type { Listing, ListingAnswer } from '../types'
import { Failed, Loaded, Reading } from './Loaded'

/** A view of one project: its header, which stays in every state, and `children` once the listing is read. */
export function ProjectView({ title, subtitle, what, things, project, children }: {
  title: string; subtitle: string
  /** What the spinner and the error say is read. */
  what: string
  /** What the view lists, for the text shown when no project is picked. */
  things: string
  project: Project
  /** `retry` reads the listing again. */
  children: (listing: Listing, retry: () => void) => ReactNode
}) {
  const load = useLoad<ListingAnswer>(project.key === null ? null : apiPath('listing', project.key))
  return (
    <>
      <PageHeader title={title} subtitle={subtitle}
        actions={project.key ? <Button onClick={load.retry}>Refresh</Button> : undefined} />
      {project.key === null
        ? project.error !== undefined
          ? <Failed onRetry={project.retry}>Could not read the projects: {project.error}</Failed>
          : <Reading label="Reading the projects…" />
        : (
          <Loaded load={load} what={what}>
            {answer => {
              if (!answer.picked) {
                return <EmptyState title="No project picked">Pick a project in the Project list to see its {things}.</EmptyState>
              }
              return (
                <Stack gap={4}>
                  {answer.problems.length > 0 && (
                    <Banner tone="bad" title="Could not read everything"
                      action={<Button onClick={load.retry}>Retry</Button>}>
                      {answer.problems.map(p => <div key={p} className="wrap">{p}</div>)}
                    </Banner>
                  )}
                  {children(answer, load.retry)}
                </Stack>
              )
            }}
          </Loaded>
        )}
    </>
  )
}

/** A view with no rows. Where something could not be read, it does not say there is nothing. */
export function NoRows({ unsure, title, children }: { unsure: boolean; title: string; children: ReactNode }) {
  if (unsure) {
    return <EmptyState title="Nothing to show">Not everything could be read, so this may not be the whole list.</EmptyState>
  }
  return <EmptyState title={title}>{children}</EmptyState>
}
