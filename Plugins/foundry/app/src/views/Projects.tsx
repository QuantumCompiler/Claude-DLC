import { useEffect, useState } from 'react'
import { Button, Card, PageHeader, Stack } from '@ink/react'
import { api } from '../api'
import { when } from '../lib'
import { pick } from '../project'
import { go } from '../router'

interface Project { key: string; name: string; reviews: number; running: number; last_used: number }
export interface ProjectsAnswer { projects: Project[]; unknown: number; here: string }

const DIM = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' } as const

/** Every project with reviews, the latest first; opening one shows its reviews. */
export function Projects() {
  const [data, setData] = useState<ProjectsAnswer | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { api<ProjectsAnswer>('api/projects').then(setData).catch((e: Error) => setError(e.message)) }, [])
  const open = (key: string) => { pick(key); go('#/reviews') }
  return (
    <Stack gap={4}>
      <PageHeader title="Projects" subtitle="Every repository with saved reviews, the most recently reviewed first." />
      {error && <span style={DIM}>{error}</span>}
      {data && data.projects.length === 0 && <span style={DIM}>No project has a review yet.</span>}
      {data && data.projects.map(p => (
        <Card key={p.key} title={p.name + (p.key === data.here ? ' (this one)' : '')}>
          <Stack row gap={3} align="center">
            <span style={DIM}>
              {p.reviews + (p.reviews === 1 ? ' review' : ' reviews') + (p.running ? ', ' + p.running + ' running' : '') + ' · last ' + when(p.last_used)}
            </span>
            <span style={{ flex: 1 }} />
            <Button onClick={() => open(p.key)}>See its reviews</Button>
          </Stack>
        </Card>
      ))}
      {data && data.unknown > 0 && <span style={DIM}>{data.unknown + ' older reviews belong to no known project; All projects shows them.'}</span>}
    </Stack>
  )
}
