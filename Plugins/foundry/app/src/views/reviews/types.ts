/** What the Reviews list, the runs page and New Review read from the page server: only the fields they use. */
import type { LevelKey } from '../../lib'
import type { RunListed } from '../routines/types'

/** One run, running or finished: a RunListed with the group its runs share and the fields Running shows. */
export type ListedRun = RunListed & {
  group: string
  repo_root: string
  /** The repository's project key (its folder when it has none): what the filter groups by. */
  repo_id: string
  inputs: { mode?: string; target?: string; routine?: string }
  phase?: string
  reviewers?: { done: number; total: number }
  /** Changed files no reviewer read. */
  not_read?: number
}

export interface ReviewsData {
  running: ListedRun[]
  reviews: ListedRun[]
  repos: { id: string; name: string; count?: number }[]
  current_repo?: string | null
}

/** A group of runs of the same branch or PR/MR: one row of the list. */
export interface RunGroup { key: string; runs: ListedRun[] }

export interface ReviewHit {
  kind: string
  run_id: string
  title: string
  href: string
  level?: LevelKey
  detail?: string
}

export interface ReviewHits { runs: Record<string, true>; findings: Record<string, ReviewHit[]> }

/** GET /api/repos */
export interface KnownRepo { name: string; root: string; current?: boolean }
export interface KnownRepos { repos: KnownRepo[]; current: string | null }

/** GET /api/repo?path= */
export interface RepoInfo {
  root: string
  name?: string
  branch?: string | null
  base?: string
  branches: string[]
  ahead?: number | null
  uncommitted?: boolean
  remote?: string
  host?: string
}

/** GET /api/pr?link= */
export interface PrInfo {
  kind?: string
  repo?: string
  host?: string
  number: number | string
  copies?: KnownRepo[]
}

/** GET /api/folders (the folder browser of the repository field) */
export interface FolderListing {
  path: string
  parent?: string | null
  repo?: boolean
  folders: { name: string; path: string; repo?: boolean }[]
}

/** GET /api/overview: only what the form reads. */
export interface Overview {
  routines: string[]
  defaults: { mode?: string; routine?: string }
}
