/** What the review page reads from GET /api/review: only the fields it uses. */
import type { LevelKey, RunInputs } from '../../lib'

export type Verdict = 'valid' | 'invalid' | 'unsure'

/** Code lines with the number of the first, and the numbers of the flagged ones. */
export interface SnippetData { start: number; lines: string[]; flagged?: number[] }

/** One code spot behind a finding. */
export interface Spot {
  file: string
  start_line: number
  end_line: number
  why?: string
  snippet?: SnippetData | null
  in_diff?: boolean
}

export interface Finding {
  id: string
  level: LevelKey
  title: string
  blurb?: string
  file: string
  start_line: number
  end_line: number
  skills?: string[]
  in_diff?: boolean
  evidence?: string | string[]
  locations?: Spot[]
  snippet?: SnippetData | null
  beyond_diff?: string
  confidence?: string
  fix?: string
}

/** A finding the checker threw out. */
export interface Rejected { skill?: string; title?: string; reason?: string }

/** Your call on one finding, as the page server keeps it. */
export interface Triage {
  verdict: Verdict | null
  note: string
  added: boolean
  custom: boolean
  write: 'generated' | 'typed'
  length: 'concise' | 'standard' | 'verbose'
  human: number
  auto?: boolean
  decided?: { add: boolean; why?: string } | null
  anchor?: number
  include_fix?: boolean
  attach?: { path: string; kind: string }[]
  sign?: boolean
  signature?: string
}

export type TriageMap = Record<string, Partial<Triage>>

/** What changes one finding's call: the fields POST /api/triage accepts. */
export type TriageChange = Partial<Pick<Triage, 'verdict' | 'note' | 'added' | 'custom' | 'write' | 'length' | 'human' | 'auto' | 'anchor' | 'include_fix' | 'sign'>>
  & { attach?: string[]; signature?: string | null }

export interface PlanRun { skill: string; why?: string; files?: string[] }
export interface PlanSkipped { skill: string; why?: string }
export interface Plan { run?: PlanRun[]; skipped?: PlanSkipped[] }

export interface MetaPr {
  number: number | string
  title?: string
  url?: string
  state?: string
  draft?: boolean
  author?: string
  assignees?: string[]
  reviewers?: string[]
  labels?: string[]
}

export interface MetaContext { kind: string; path: string; size: number; files: number; from?: string; exists?: boolean }

export interface Meta {
  repo: { forge?: string; slug?: string; host?: string; name?: string; path?: string }
  pr?: MetaPr | null
  clone?: { there?: boolean; keep?: boolean; path: string } | null
  head?: string
  head_sha?: string
  base?: string
  base_sha?: string
  source?: string
  skills?: string[]
  previous?: { exists?: boolean; title?: string; started_at?: number; run_id: string } | null
  carry?: boolean
  others?: string
  context?: MetaContext[]
}

export interface PostRecord {
  report: number | string
  forge?: string
  number: number | string
  url?: string
  at: number
  ids?: string[]
  decision?: string
  replies_at?: number
}

export interface ExportRecord { n: number; report: number | string; path: string; at: number; exists?: boolean }

export interface ReviewOutcome {
  posted?: string
  markdown?: string
  report?: { n: number | string; at: number }
  saved_at?: number
  posts?: PostRecord[]
  exports?: ExportRecord[]
}

/** The review as GET /api/review answers. The parts the next build draws (others, history, final, post) are kept loose. */
export interface Review {
  run_id: string
  repo: string
  status: string
  phase?: string
  reviewers?: { done: number; total: number }
  error?: string
  started_at: number
  updated_at?: number
  what: { title: string; subtitle?: string }
  inputs: RunInputs
  counts?: Partial<Record<LevelKey, number>>
  findings: Finding[]
  rejected?: Rejected[]
  triage?: TriageMap
  plan?: Plan | null
  outcome?: ReviewOutcome
  group?: string
  group_runs?: string[]
  meta?: Meta
  same_repo?: boolean
  files?: number
  stats?: { added?: number; removed?: number }
  auto?: { policy: string; mode?: string }
  final?: { fresh?: boolean } | null
  post?: { possible?: boolean }
  signature_default?: string
  others?: { comments?: { judgment?: unknown }[]; error?: string } | null
  history?: { reports: unknown[]; posts: PostRecord[]; error?: string } | null
}
