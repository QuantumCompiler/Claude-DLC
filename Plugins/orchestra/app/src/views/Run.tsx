import { Badge, Button, Card, Mono, PageHeader, Stack } from '@ink/react'
import { Loader } from '../Loader'
import { usePoll, when } from '../lib'

type RunData = {
  title: string
  result: string
  kind: string
  project: string
  started: string
  rounds: number | null
  outcome: string | null
  report: string | null
  brief: string | null
  diff: string | null
  checks: { ok: boolean; exit: number; summary: string }[]
  reviews: { verdict: string; issues: string }[]
}

const TONES: Record<string, 'ok' | 'bad' | 'warn'> = { pass: 'ok', fail: 'bad', unfinished: 'warn' }

function Block({ title, text, open }: { title: string; text: string; open?: boolean }) {
  return (
    <Card>
      <details open={open}>
        <summary>{title}</summary>
        <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', margin: 'var(--ink-space-3) 0 0' }}>{text}</pre>
      </details>
    </Card>
  )
}

export function Run({ session, run }: { session: string; run: string }) {
  const state = usePoll<RunData>(`/api/run?session=${encodeURIComponent(session)}&run=${encodeURIComponent(run)}`)
  return (
    <Loader state={state}>
      {d => {
        const parts = [
          d.kind,
          d.project && <Mono key="project">{d.project}</Mono>,
          when(d.started),
          d.rounds === null ? '' : `${d.rounds} fix round(s)`,
        ].filter(Boolean)
        const note = parts.map((p, i) => <span key={i}>{i > 0 ? ' · ' : ''}{p}</span>)
        return (
          <>
            <PageHeader
              title={d.title}
              subtitle={note}
              actions={<Button onClick={() => { location.hash = '#/runs' }}>All runs</Button>}
            />
            <Stack gap={3}>
              <Card title="Result" aside={<Badge tone={TONES[d.result] ?? 'neutral'}>{d.result}</Badge>}>
                {d.outcome}
              </Card>
              {d.report && <Block title="Report" text={d.report} open />}
              {d.checks.map((c, i) => (
                <Block key={`c${i}`} title={`Check ${i + 1}: ${c.ok ? 'passed' : `failed, exit ${c.exit}`}`} text={c.summary} />
              ))}
              {d.reviews.map((r, i) => <Block key={`r${i}`} title={`Review ${i + 1}: ${r.verdict}`} text={r.issues} />)}
              {d.diff && <Block title="Change" text={d.diff} />}
              {d.brief && <Block title="Brief" text={d.brief} />}
            </Stack>
          </>
        )
      }}
    </Loader>
  )
}
