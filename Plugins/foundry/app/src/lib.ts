import { useCallback, useEffect, useRef, useState } from 'react'

/** The small helpers of the old page, with the same behaviour. */

export function when(t: number | null | undefined): string {
  if (!t) return ''
  const d = new Date(t * 1000)
  const now = new Date()
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  if (d.toDateString() === now.toDateString()) return 'Today, ' + time
  const y = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1)
  if (d.toDateString() === y.toDateString()) return 'Yesterday, ' + time
  return d.toLocaleDateString([], { month: 'short', day: 'numeric', year: d.getFullYear() === now.getFullYear() ? undefined : 'numeric' }) + ', ' + time
}

/** `when` for the engine's times, which are written as text. */
export function whenIso(t: string): string {
  return t ? when(Date.parse(t) / 1000) : ''
}

export function ago(t: number): string {
  const s = Math.max(0, Date.now() / 1000 - t)
  if (s < 60) return 'just now'
  if (s < 3600) return Math.floor(s / 60) + ' min ago'
  if (s < 86400) return Math.floor(s / 3600) + ' h ago'
  return when(t)
}

export function took(r: { started_at?: number; updated_at?: number; status?: string }): string {
  if (!r.started_at || !r.updated_at || r.status === 'running') return ''
  const s = Math.max(0, Math.round(r.updated_at - r.started_at))
  return s < 60 ? s + ' s' : Math.round(s / 60) + ' min'
}

export function shortPath(p: string): string {
  return String(p).replace(/^\/(Users|home)\/[^/]+/, '~')
}

export interface RunInputs {
  mode?: string
  target?: string
  routine?: string
  forge?: string
  diff_only?: boolean
  clone?: { keep?: boolean } | null
}

export function modeLabel(i?: RunInputs | null): string {
  if (!i || i.mode !== 'peer') return 'Self: my branch'
  return 'Peer' + (i.target ? ': ' + i.target : '')
}

export function runSentence(i?: RunInputs | null): string {
  if (!i) return ''
  return modeLabel(i) + ' · routine ' + i.routine
}

export interface Outcome { posted?: string; markdown?: string; report?: string; saved_at?: number }

export function outcomeText(o?: Outcome | null): string {
  if (!o) return ''
  const parts: string[] = []
  if (o.posted) parts.push('posted')
  if (o.markdown) parts.push('Markdown saved')
  if (!parts.length && o.report) parts.push('report generated')
  if (!parts.length && o.saved_at) parts.push('saved for later')
  return parts.join(' · ')
}

export const PHASES: Record<string, string> = {
  starting: 'Starting',
  hunting: 'The hunter is picking review skills',
  reviewing: 'Reviewers at work',
  checking: 'Checking findings',
  reporting: 'Writing the report',
  done: 'Done',
  failed: 'Stopped',
}

export const STATUS: Record<string, string> = { done: 'Done', failed: 'Stopped', abandoned: 'Abandoned', running: 'Running' }

export type LevelKey = 'critical' | 'medium' | 'low'
export const LEVELS: [LevelKey, string][] = [['critical', 'Critical'], ['medium', 'Medium'], ['low', 'Low']]

export interface Progressing { phase?: string; reviewers?: { done: number; total: number } }

export function progressText(r: Progressing): string {
  let label = (r.phase && PHASES[r.phase]) || r.phase || 'Starting'
  if (r.phase === 'reviewing' && r.reviewers && r.reviewers.total) label += ': ' + r.reviewers.done + ' of ' + r.reviewers.total
  return label
}

export function progressPct(r: Progressing): number {
  const rv = r.reviewers
  const part = rv && rv.total ? Math.min(1, rv.done / rv.total) : 0
  switch (r.phase) {
    case 'collecting': return 4
    case 'hunting': return 12
    case 'reviewing': return Math.round(18 + 70 * part)
    case 'checking': return 93
    default: return 100
  }
}

export function qwords(q: string): string[] {
  return q.toLowerCase().trim().split(/\s+/).filter(Boolean)
}

export function matches(ws: string[], text?: string): boolean {
  const t = (text || '').toLowerCase()
  return ws.every(w => t.indexOf(w) >= 0)
}

/** Runs `fn` at once, then every `ms`, until the component goes away. */
export function usePoll(fn: () => void, ms: number): void {
  const ref = useRef(fn)
  ref.current = fn
  useEffect(() => {
    ref.current()
    const id = setInterval(() => ref.current(), ms)
    return () => clearInterval(id)
  }, [ms])
}

/** A string kept in sessionStorage under the old page's key (the old page still reads it). An empty value removes it. */
export function useSessionState(key: string, initial = ''): [string, (v: string) => void] {
  const [value, setValue] = useState<string>(() => sessionStorage.getItem(key) ?? initial)
  const set = useCallback((v: string) => {
    if (v) sessionStorage.setItem(key, v)
    else sessionStorage.removeItem(key)
    setValue(v)
  }, [key])
  return [value, set]
}
