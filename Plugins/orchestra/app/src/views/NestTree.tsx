import type { ReactNode } from 'react'
import { Badge, Card, Grid, Mono, Stack, StatCard, formatTokens as tokens } from '@ink/react'
import { Loader } from '../Loader'
import { usePoll, useScoped } from '../lib'
import { formatCost } from '../unit'
import type { Unit } from './costsView'
import s from './NestTree.module.css'

type Figures = { usd: string | null; tokens: number | null; seconds: number | null; unknown: string[]; estimated: boolean }
type Drafter = Figures & { id: string; title: string; model: string; state: string; kind: 'agent' | 'session'; past: boolean; moved_up: boolean; started: boolean; kept_from: string | null }
type Job = Figures & { id: string; title: string; state: string; result: string; drafters: Drafter[] }
type Lead = Figures & { title: string; jobs: Job[]; own: Figures; kept_from: string | null }
type Conductor = Figures & { title: string; leads: Lead[]; own: Figures; kept_from: string | null }
type Tree = { enabled: boolean; unread: string[]; conductors: Conductor[]; levels: { conductor: Figures; lead: Figures; drafter: Figures }; total: Figures }

function duration(seconds: number): string {
  const n = Math.round(seconds)
  if (n < 60) return `${n}s`
  if (n < 3600) return n % 60 ? `${Math.floor(n / 60)}m ${n % 60}s` : `${n / 60}m`
  return `${Math.floor(n / 3600)}h ${Math.floor(n / 60) % 60}m`
}

/** One figure: "unknown" with no known part, "<sum> + unknown" with some. */
function shown(figures: Figures, key: 'usd' | 'tokens' | 'seconds'): string {
  const value = figures[key]
  if (value === null) return 'unknown'
  const text = key === 'usd' ? formatCost(value, 'api') + (figures.estimated ? ' est.' : '') : key === 'tokens' ? tokens(Number(value)) : duration(Number(value))
  return figures.unknown.includes(key) ? `${text} + unknown` : text
}

/** Dollars (not in Usage mode), tokens and time. */
function Numbers({ figures, unit }: { figures: Figures; unit: Unit }) {
  return (
    <span className={s.figures}>
      {unit === 'api' && <span><Mono>{shown(figures, 'usd')}</Mono></span>}
      <span><Mono>{shown(figures, 'tokens')}</Mono> <span className={s.faint}>tokens</span></span>
      <span><Mono>{shown(figures, 'seconds')}</Mono></span>
    </span>
  )
}

const gone = (date: string | null) => date ? `Session gone, kept from ${date}` : null

function Row({ level, label, name, notes, figures, unit }: { level: string; label: string; name: ReactNode; notes: (string | null)[]; figures: Figures; unit: Unit }) {
  const said = notes.filter(Boolean).join(' · ')
  return (
    <div className={s.row}>
      <div className={`${s.name} ${s[level]}`}>
        <Badge>{label}</Badge>
        <span className={s.text}>
          <span>{name}</span>
          {said && <span className={s.faint}>{said}</span>}
        </span>
      </div>
      <Numbers figures={figures} unit={unit} />
    </div>
  )
}

const own = (figures: Figures, unit: Unit) =>
  `Own session: ${unit === 'api' ? `${shown(figures, 'usd')}, ` : ''}${shown(figures, 'tokens')} tokens, ${shown(figures, 'seconds')}`

function Rows({ tree, unit }: { tree: Tree; unit: Unit }) {
  return (
    <Card flush>
      {tree.conductors.map((c, i) => (
        <div key={i}>
          <Row level="conductor" label="Conductor" name={c.title} notes={[own(c.own, unit), gone(c.kept_from)]} figures={c} unit={unit} />
          {c.leads.map((lead, j) => (
            <div key={j}>
              <Row level="lead" label="Lead" name={lead.title} notes={[own(lead.own, unit), gone(lead.kept_from)]} figures={lead} unit={unit} />
              {lead.jobs.map(job => (
                <div key={job.id}>
                  <Row level="job" label="Job" name={job.title} notes={[job.id, job.result || job.state]} figures={job} unit={unit} />
                  {job.drafters.map(d => (
                    <Row
                      key={d.id}
                      level="drafter"
                      label={d.kind === 'agent' ? 'Agent' : d.past ? 'Past session' : 'Drafter session'}
                      name={d.title}
                      notes={[d.model, d.state, d.moved_up ? 'moved up' : null, d.started ? null : 'not started', d.kind === 'agent' ? "in the Lead's figure" : gone(d.kept_from)]}
                      figures={d}
                      unit={unit}
                    />
                  ))}
                </div>
              ))}
            </div>
          ))}
        </div>
      ))}
    </Card>
  )
}

function Totals({ tree, unit }: { tree: Tree; unit: Unit }) {
  const cards: [string, Figures][] = [['Conductor', tree.levels.conductor], ['Leads and their agents', tree.levels.lead], ['Drafter sessions', tree.levels.drafter], ['All nested', tree.total]]
  return (
    <Grid min="150px">
      {cards.map(([label, figures]) => (
        <StatCard
          key={label}
          label={label}
          value={<Mono>{shown(figures, unit === 'api' ? 'usd' : 'tokens')}</Mono>}
          note={unit === 'api' ? `${shown(figures, 'tokens')} tokens · ${shown(figures, 'seconds')}` : shown(figures, 'seconds')}
        />
      ))}
    </Grid>
  )
}

/** The cost of nested sessions: totals per level, then Conductor, Lead, job, and its agents or Drafter sessions. */
export function NestTree({ unit }: { unit: Unit }) {
  const state = usePoll<Tree>(useScoped('api/nest'))
  return (
    <section className={s.section}>
      <h2 className={s.title}>Nested sessions</h2>
      <Loader state={state}>
        {tree => {
          const unread = tree.unread.length > 0 && <p className={s.line}>Could not read: {tree.unread.join(', ')}</p>
          if (tree.conductors.length === 0) {
            return unread || <p className={s.line}>{tree.enabled ? 'No Lead has run yet.' : 'Nesting is off.'}</p>
          }
          return (
            <Stack gap={3}>
              {!tree.enabled && <p className={s.line}>Nesting is off now.</p>}
              {unread}
              <Totals tree={tree} unit={unit} />
              <Rows tree={tree} unit={unit} />
            </Stack>
          )
        }}
      </Loader>
    </section>
  )
}
