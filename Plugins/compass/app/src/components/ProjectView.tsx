import type { ReactNode } from 'react'
import { Banner, Button, EmptyState, PageHeader, Stack } from '@ink/react'
import { apiPath, useLoad } from '../api'
import type { Project } from '../project'
import type { Listing, ListingAnswer } from '../types'
import { Failed, Loaded, Reading } from './Loaded'

/** A view of one project: its header, which stays in every state, and `children` once the listing is read. */
export function ProjectView({ title, subtitle, actions, project, children }: {
  title: string; subtitle: string; actions?: ReactNode; project: Project
  /** `retry` reads the listing again. */
  children: (listing: Listing, retry: () => void) => ReactNode
}) {
  const load = useLoad<ListingAnswer>(project.key === null ? null : apiPath('listing', project.key))
  return (
    <>
      <PageHeader title={title} subtitle={subtitle} actions={actions} />
      {project.key === null
        ? project.error !== undefined
          ? <Failed onRetry={project.retry}>Could not read the projects: {project.error}</Failed>
          : <Reading label="Reading the projects…" />
        : (
          <Loaded load={load} what={`the project’s ${title.toLowerCase()}`}>
            {answer => {
              if (!answer.picked) {
                return <EmptyState title="No project picked">Pick a project in the Project list to see its Compass files.</EmptyState>
              }
              // With no paths, nothing of the project was read: an empty state would be untrue.
              const readable = Object.keys(answer.paths).length > 0
              return (
                <Stack gap={4}>
                  {answer.problems.length > 0 && (
                    <Banner tone={readable ? 'warn' : 'bad'} title="Could not read everything"
                      action={<Button onClick={load.retry}>Retry</Button>}>
                      {answer.problems.map(p => <div key={p} className="wrap">{p}</div>)}
                    </Banner>
                  )}
                  {readable && children(answer, load.retry)}
                </Stack>
              )
            }}
          </Loaded>
        )}
    </>
  )
}
