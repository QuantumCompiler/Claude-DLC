import { Card, Grid, Mono, PageHeader, RunsList, Section, Stack, StatCard } from '@ink/react'
import { Loader } from '../Loader'
import { usePoll, useScoped, when } from '../lib'
import { PlanLimitsCard, UnitToggle, formatCost, useUnit } from '../unit'
import { CostPerDay, hasMoney } from './Costs'
import { estMark, figureIn } from './costsView'
import type { Session } from './costsView'
import { openRun } from './Runs'
import type { RunRow } from './Runs'
import { useProjectWords } from '../marked'

type HomeData = {
  version: string
  enabled: boolean
  parts: Record<string, boolean>
  latest: { total_usd?: number; estimated_calls?: number; name?: string; last?: string; error?: string; tokens_by_kind?: Record<string, number> } | null
  runs: RunRow[]
  runs_total: number
  phone: { urls: string[]; anywhere: string; qr: string; code: string } | null
}

export function Home() {
  const state = usePoll<HomeData>(useScoped('api/home'))
  const costs = usePoll<{ sessions: Session[] }>(useScoped('api/costs'))
  const sessions = costs.data?.sessions ?? []
  const { unit } = useUnit()
  const words = useProjectWords()
  return (
    <>
      <PageHeader title="Home" actions={<UnitToggle />} />
      <Loader state={state}>
        {d => {
          const parts = Object.keys(d.parts).map(k => k + (d.parts[k] ? ' on' : ' off')).join(', ')
          const latest = d.latest
          const figure = latest ? figureIn({ ...latest, session: '', by_model_usd: {}, by_agent: {}, by_kind_usd: {} }, unit) : undefined
          const name = latest?.name ?? ''
          const rest = latest ? [when(latest.last), latest.error].filter(Boolean).join(' · ') : ''
          const note = latest ? <>{name ? <Mono>{name}</Mono> : null}{name && rest ? ' · ' : null}{rest}</> : 'nothing recorded yet'
          return (
            <Stack gap={5}>
              <Grid>
                <StatCard label="Orchestra" value={d.enabled ? 'On' : 'Off'} note={<>version <Mono>{d.version}</Mono> · {parts}</>} />
                <StatCard
                  label="Latest session"
                  value={figure === undefined ? 'no figure' : <Mono>{formatCost(figure, unit) + estMark(latest ? [latest] : [], unit)}</Mono>}
                  note={note}
                />
                <StatCard label="Playbook runs" value={<Mono>{String(d.runs_total)}</Mono>} note="kept in the data folder" />
              </Grid>
              {unit === 'usage' && <PlanLimitsCard />}
              {hasMoney(sessions, unit) && (
                <Card aside={<a href="#/costs">All costs</a>}>
                  <CostPerDay sessions={sessions} />
                </Card>
              )}
              {d.phone && (
                <Card title="On your phone" subtitle={<>On the same Wi-Fi, type one of these, then the code <Mono>{d.phone.code}</Mono>.</>}>
                  <Stack gap={2}>
                    {d.phone.urls.map(u => <Mono key={u}>{u}</Mono>)}
                    {d.phone.anywhere
                      ? <span>Anywhere, through Tailscale: <Mono>{d.phone.anywhere}</Mono></span>
                      : <span>To open it from anywhere, install Tailscale on this Mac and the iPhone, signed in to the same account.</span>}
                    {d.phone.qr && <img src={d.phone.qr} width={180} height={180} alt={`QR code of ${d.phone.anywhere || d.phone.urls[0]}`} />}
                  </Stack>
                </Card>
              )}
              <Section title="Latest runs">
                <RunsList rows={d.runs.map(r => (r.name ? { ...r, name: words(r.name) } : r))} onOpen={openRun} storageKey="orchestra-home" tabs={false} empty="No playbook runs yet." />
              </Section>
            </Stack>
          )
        }}
      </Loader>
    </>
  )
}
