/** What Home reads from the page server: only the fields it uses. */
import type { LevelKey } from '../../lib'

export interface RunningRow {
  run_id: string
  repo: string
  started_at: number
  what: { title: string; subtitle?: string }
  inputs?: { routine?: string }
  phase?: string
  reviewers?: { done: number; total: number }
}

export interface ReviewRow {
  run_id: string
  repo_root: string
  status: string
  started_at: number
  what: { title: string; subtitle?: string }
  counts?: Partial<Record<LevelKey, number>>
}

export interface ReviewsAnswer {
  reviews: ReviewRow[]
  running: RunningRow[]
  current_repo?: string
}

export interface InboxItem {
  key: string
  kind: string
  number: number
  title: string
  repo: string
  host: string
  author: string
  url: string
  updated_at?: string
  draft?: boolean
  requested_at?: string
  revoked?: boolean
  reviewed?: { run_id: string; new_commits?: boolean; at?: number }
  auto?: { policy: string; why_not?: string; mode?: string }
}

export interface InboxAnswer {
  on: boolean
  items: InboxItem[]
  checked_at?: number | null
  every: number
  sources?: { ok: boolean; unused?: boolean; host: string; why: string }[]
  dismissed?: number
}

export interface StarterAnswer {
  needed: boolean
  why: string
  missing: string[]
}

export interface SearchResult {
  kind: string
  title: string
  href: string
  level?: LevelKey
  status?: string
  detail?: string
  snippet?: string
  chat?: string
}

export interface SearchAnswer {
  results: SearchResult[]
  more?: number
}
