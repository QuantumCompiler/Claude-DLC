import { useEffect, useState } from 'react'
import { Button, Card, PageHeader, Stack } from '@ink/react'
import { api } from '../api'
import { when } from '../lib'
import { pick } from '../project'
import { go } from '../router'

interface Project { key: string; name: string; reviews: number; running: number; last_used: number; builds?: number }
export interface ProjectsAnswer { projects: Project[]; unknown: number; here: string }

const DIM = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' } as const

/** Every project with implementations or reviews, the latest first; opening one shows them. */
export function Projects() {
  const [data, setData] = useState<ProjectsAnswer | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { api<ProjectsAnswer>('api/projects').then(setData).catch((e: Error) => setError(e.message)) }, [])
  const open = (key: string, page: string) => { pick(key); go(page) }
  return (
    <Stack gap={4}>
      <PageHeader title="Projects" subtitle="Every repository with implementations or saved reviews, the most recently used first." />
      {error && <span style={DIM}>{error}</span>}
      {data && data.projects.length === 0 && <span style={DIM}>No project has an implementation or a review yet.</span>}
      {data && data.projects.map(p => (
        <Card key={p.key} title={p.name + (p.key === data.here ? ' (this one)' : '')}>
          <Stack row gap={3} align="center">
            <span style={DIM}>
              {(p.builds ? p.builds + (p.builds === 1 ? ' implementation · ' : ' implementations · ') : '') + p.reviews + (p.reviews === 1 ? ' review' : ' reviews') + (p.running ? ', ' + p.running + ' running' : '') + ' · last ' + when(p.last_used)}
            </span>
            <span style={{ flex: 1 }} />
            {!!p.builds && <Button onClick={() => open(p.key, '#/implement')}>Its implementations</Button>}
            <Button onClick={() => open(p.key, '#/reviews')}>Its reviews</Button>
          </Stack>
        </Card>
      ))}
      {data && data.unknown > 0 && <span style={DIM}>{data.unknown + ' older reviews belong to no known project; All projects shows them.'}</span>}
    </Stack>
  )
}
