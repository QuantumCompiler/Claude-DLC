/** What the Routines & Skills view reads from the page server: only the fields it uses. */
import type { LevelKey } from '../../lib'

export interface RoutineRow {
  name: string
  title?: string
  skills: 'all' | string[]
  hunter: boolean
  min_level: string
  source: string
}

export interface SkillRow {
  name: string
  applies: string
  local: boolean
  source: string
}

export interface RoutinesAnswer {
  routines: RoutineRow[]
  skills: SkillRow[]
  default_routine: string
}

export interface AttachItem { path: string; kind: string; exists?: boolean }

export interface RoutineFull extends RoutineRow {
  notes?: string
  path?: string
  pool?: string[]
  attach_items?: AttachItem[]
}

export interface SkillFull { name: string; local: boolean; source: string; text: string }

/** GET /api/manage: where an item lives, and what deleting it would do. */
export interface Managed {
  source: string
  path: string
  sha: string
  text?: string
  delete_means: string
  used_by?: string[]
}

export interface SaveAnswer {
  name?: string
  renamed?: boolean
  routines_updated?: string[]
  settings_updated?: string[]
}

export interface SearchHit { kind: string; name: string; snippet?: string }

export interface RunListed {
  run_id: string
  repo: string
  status: string
  started_at: number
  updated_at?: number
  what: { title: string; subtitle?: string }
  inputs: { routine?: string }
  counts?: Partial<Record<LevelKey, number>>
  auto?: { policy: string }
  outcome?: { posted?: string; markdown?: string; report?: string; saved_at?: number }
}

export interface ListedReviews { running: RunListed[]; reviews: RunListed[] }
