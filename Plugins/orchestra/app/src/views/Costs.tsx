import { Card, EmptyState, Mono, PageHeader, Stack, Table } from '@ink/react'
import type { Column } from '@ink/react'
import { Loader } from '../Loader'
import { folder, money, usePoll, useScoped, when } from '../lib'

type Session = {
  session: string
  project?: string
  last?: string
  calls?: number
  total_usd?: number
  error?: string
  by_model_usd: Record<string, number>
  by_agent: Record<string, { usd: number }>
  by_kind_usd: Record<string, number>
}

type Line = { name: string; usd: number }

const COLUMNS = (head: string): Column<Line>[] => [
  { key: 'name', header: head, cell: l => l.name.replace(/^orchestra:/, '') },
  { key: 'usd', header: 'Cost', numeric: true, cell: l => <Mono>{money(l.usd)}</Mono> },
]

function Breakdown({ title, map }: { title: string; map: Record<string, number> }) {
  const rows = Object.keys(map).sort((a, b) => map[b] - map[a]).map(name => ({ name, usd: map[name] }))
  return <Table rows={rows} columns={COLUMNS(title)} rowKey={l => l.name} />
}

export function Costs() {
  const state = usePoll<{ rates_read_on: string; sessions: Session[] }>(useScoped('api/costs'))
  return (
    <>
      <PageHeader
        title="Costs"
        subtitle={state.data ? <>The sessions Orchestra saw most recently, priced from Claude Code’s own records (prices read <Mono>{state.data.rates_read_on}</Mono>).</> : undefined}
      />
      <Loader state={state}>
        {d => d.sessions.length === 0 ? <EmptyState title="No sessions recorded yet." /> : (
          <Stack gap={3}>
            {d.sessions.map(s => (
              <Card key={s.session}>
                <details>
                  <summary>
                    {s.total_usd === undefined ? 'no figure' : <Mono>{money(s.total_usd)}</Mono>} · {folder(s.project) ? <Mono>{folder(s.project)}</Mono> : 'unknown folder'} · {when(s.last)}
                  </summary>
                  <Stack gap={3} style={{ marginTop: 'var(--ink-space-3)' }}>
                    <span>Session <Mono>{s.session}</Mono>{s.calls ? <> · <Mono>{s.calls}</Mono> model calls</> : null}</span>
                    {s.error ? <span>{s.error}</span> : (
                      <>
                        <Breakdown title="By model" map={s.by_model_usd} />
                        <Breakdown title="By agent" map={Object.fromEntries(Object.keys(s.by_agent).map(k => [k, s.by_agent[k].usd]))} />
                        <Breakdown title="By token kind" map={s.by_kind_usd} />
                      </>
                    )}
                  </Stack>
                </details>
              </Card>
            ))}
          </Stack>
        )}
      </Loader>
    </>
  )
}
