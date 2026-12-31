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

/** A changed file no reviewer read, and why. */
export interface Unread { path: string; why?: string }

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
  model?: unknown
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

/** Your summary and decision for the report, and how far through the steps you are. */
export interface ReviewChoices { decision: string; comment: string; stage: 'summary' | 'decision' | 'ready' }

/** A reply on the PR/MR, to a post's summary or one of its threads. */
export interface Reply { author: string; at?: number; url?: string; body: string }

/** One finding's thread in a report or a post. */
export interface Thread {
  title: string
  path: string
  level?: string
  line: number
  start_line?: number
  snippet?: SnippetData | null
  body: string
  replies?: Reply[]
  posted?: boolean
}

/** A generated report (`kind: 'report'`) or a post to the PR/MR (`kind: 'post'`), as the history keeps it. */
export interface Bundle {
  kind: 'report' | 'post'
  n: number | string
  at: number
  error?: string
  decision: string
  summary?: string
  summary_replies?: Reply[]
  threads: Thread[]
  outside: unknown[]
  added: number
  posts?: (number | string)[]
  exports?: ExportRecord[]
  report?: number | string
  forge?: string
  url?: string
  legacy?: boolean
  replies_at?: number
  fresh?: boolean
  post?: { ok: boolean; why?: string; new?: unknown[] }
}

export interface History { reports: Bundle[]; posts: Bundle[]; error?: string }

/** Another person's comment on the PR/MR, with the judge's verdict when it judged. */
export interface OtherComment {
  author?: string
  path?: string
  line?: number
  reply_to?: unknown
  body?: string
  url?: string
  judgment?: { verdict: string; reason?: string } | null
}

export interface Others { comments?: OtherComment[]; judged?: boolean; mode?: string; error?: string }

/** The review as GET /api/review answers. */
export interface Review {
  run_id: string
  repo: string
  repo_root?: string
  base?: string
  review?: Partial<ReviewChoices>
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
  unread?: Unread[]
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
  final?: { n?: number | string; fresh?: boolean } | null
  post?: { possible?: boolean; why_not?: string; label?: string }
  signature_default?: string
  others?: Others | null
  history?: History | null
}
