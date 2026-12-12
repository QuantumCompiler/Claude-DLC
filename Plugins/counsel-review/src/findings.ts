// What the pane shows, as plain values. Pure: no `$`.
import type { Counts } from './status'

export type Finding = {
  id: string
  level: 'critical' | 'medium' | 'low'
  title: string
  file: string
  start_line: number
  end_line: number
  blurb: string
  beyond_diff?: string
  skills: string[]
  in_diff: boolean
}

export type PaneData = { findings: Finding[]; counts: Counts | null; label: string }

export const LEVEL_HEADINGS = [
  ['critical', '🔴 Critical'],
  ['medium', '🟠 Medium'],
  ['low', '🟡 Low'],
] as const

export function where(f: Finding): string {
  return `${f.file}:${f.start_line === f.end_line ? f.start_line : `${f.start_line}-${f.end_line}`}`
}

export function detail(f: Finding): string {
  return `${where(f)} · ${f.skills.join(', ')}${f.in_diff ? '' : ' · outside the changed lines'}`
}
