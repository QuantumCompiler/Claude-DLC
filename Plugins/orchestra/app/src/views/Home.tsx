import { Card, Grid, Mono, PageHeader, RunsList, Section, Stack, StatCard, formatUsd } from '@ink/react'
import { Loader } from '../Loader'
import { usePoll, useScoped, when } from '../lib'
import { CostPerDay, hasMoney } from './Costs'
import type { Session } from './costsView'
import { openRun } from './Runs'
import type { RunRow } from './Runs'

type HomeData = {
  version: string
  enabled: boolean
  parts: Record<string, boolean>
  latest: { total_usd?: number; name?: string; last?: string; error?: string } | null
  runs: RunRow[]
  runs_total: number
  phone: { urls: string[]; code: string } | null
}

export function Home() {
  const state = usePoll<HomeData>(useScoped('api/home'))
  const costs = usePoll<{ sessions: Session[] }>(useScoped('api/costs'))
  const sessions = costs.data?.sessions ?? []
  return (
    <>
      <PageHeader title="Home" />
      <Loader state={state}>
        {d => {
          const parts = Object.keys(d.parts).map(k => k + (d.parts[k] ? ' on' : ' off')).join(', ')
          const latest = d.latest
          const name = latest?.name ?? ''
          const rest = latest ? [when(latest.last), latest.error].filter(Boolean).join(' · ') : ''
          const note = latest ? <>{name ? <Mono>{name}</Mono> : null}{name && rest ? ' · ' : null}{rest}</> : 'nothing recorded yet'
          return (
            <Stack gap={5}>
              <Grid>
                <StatCard label="Orchestra" value={d.enabled ? 'On' : 'Off'} note={<>version <Mono>{d.version}</Mono> · {parts}</>} />
                <StatCard
                  label="Latest session"
                  value={latest && latest.total_usd !== undefined ? <Mono>{formatUsd(latest.total_usd)}</Mono> : 'no figure'}
                  note={note}
                />
                <StatCard label="Playbook runs" value={<Mono>{String(d.runs_total)}</Mono>} note="kept in the data folder" />
              </Grid>
              {hasMoney(sessions) && (
                <Card aside={<a href="#/costs">All costs</a>}>
                  <CostPerDay sessions={sessions} />
                </Card>
              )}
              {d.phone && (
                <Card title="On your phone" subtitle={<>On the same Wi-Fi, type one of these, then the code <Mono>{d.phone.code}</Mono>.</>}>
                  <Stack gap={2}>{d.phone.urls.map(u => <Mono key={u}>{u}</Mono>)}</Stack>
                </Card>
              )}
              <Section title="Latest runs">
                <RunsList rows={d.runs} onOpen={openRun} storageKey="orchestra-home" tabs={false} empty="No playbook runs yet." />
              </Section>
            </Stack>
          )
        }}
      </Loader>
    </>
  )
}
