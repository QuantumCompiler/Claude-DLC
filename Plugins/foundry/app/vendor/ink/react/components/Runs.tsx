// Orchestra's build and port runs, drawn the same in every app that shows them (Orchestra's own, and a persona's).
import type { ReactNode } from 'react'
import { Badge } from './Badge'
import { Card } from './Card'
import { Mono, Stack } from './Layout'
import { PageHeader } from './Nav'

/** One run, as `orchestra.py app-data runs` and Orchestra's own app list it. */
export type RunRow = {
  session: string; run: string; title: string; kind: string; started: string
  project: string; name: string; result: string; running?: boolean
}

export type RunData = {
  title: string; result: string; running?: boolean; kind: string; project: string; started: string
  rounds: number | null; outcome: string | null; report: string | null; brief: string | null; diff: string | null
  checks: { ok: boolean; exit: number; summary: string }[]
  reviews: { verdict: string; issues: string }[]
}

const TONES: Record<string, 'ok' | 'bad' | 'warn'> = { pass: 'ok', fail: 'bad', unfinished: 'warn', unreviewed: 'warn' }

export function RunResult({ result, running }: { result: string; running?: boolean }) {
  return running ? <Badge tone="accent">running</Badge> : <Badge tone={TONES[result] ?? 'neutral'}>{result}</Badge>
}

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

/** One run: how it ended, its report, checks, reviews, change and brief. */
export function RunReport({ data: d, when, actions }: { data: RunData; when: (iso: string) => string; actions?: ReactNode }) {
  const parts = [
    d.kind,
    d.project && <Mono key="project">{d.project}</Mono>,
    when(d.started),
    d.rounds === null ? '' : `${d.rounds} fix round(s)`,
  ].filter(Boolean)
  return (
    <>
      <PageHeader title={d.title} subtitle={parts.map((p, i) => <span key={i}>{i > 0 ? ' · ' : ''}{p}</span>)} actions={actions} />
      <Stack gap={3}>
        <Card title="Result" aside={<RunResult result={d.result} running={d.running} />}>{d.outcome}</Card>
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
}
