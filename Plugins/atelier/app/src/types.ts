/** The data of `page_data.py`; its module docstring is the source. */
export type Level = 'critical' | 'medium' | 'low'
export type Counts = Record<Level, number>

export interface Choice {
  state: 'waiting' | 'chosen' | 'no-screens' | 'not-chosen' | 'unknown'
  label: string
  letter: string
  name: string
  why: string
  run_id: string
}

export interface Direction {
  letter: string
  named: boolean
  name: string
  for: string
  differs: string
  path: string
  exists: boolean
  error: string | null
}

export interface DesignRow {
  id: string
  number: string | null
  title: string
  ticket: string | null
  folder: string | null
  error: string | null
  directions: Direction[]
  recordable: boolean
  flow: string
  choice: Choice
}

export interface DesignItem extends Omit<DesignRow, 'directions'> {
  section: string | null
  readme: string | null
  directions: (Direction & { html: string | null })[]
}

export interface FlowRow {
  id: string
  path: string
  error: string | null
  parsed: { sections: { heading: string; text: string }[] } | null
}
export interface FlowItem extends FlowRow { text: string | null }

export interface Finding {
  level: Level
  title: string
  file: string
  blurb: string
  fix: string
  start_line: number | null
  end_line: number | null
}

export interface Result {
  state: 'reviewed' | 'running' | 'unfinished' | 'unknown'
  label: string
  counts: Counts | null
  findings: Finding[]
  started: string
  reason: string
  run_id: string
}

export interface UsabilityRow {
  id: string
  path: string
  error: string | null
  parsed: { files: string[]; findings: Finding[]; rejected: number } | null
  result: Result
}
export interface UsabilityItem extends UsabilityRow { text: string | null }

export interface UiReviewRow { id: string; ticket: string; base: string; result: Result }

export interface DriftFinding { file: string; line: number; level: Level; title: string; fix: string }

export interface DriftRow {
  id: string
  date: string
  path: string
  error: string | null
  state: 'clean' | 'findings' | 'partial' | 'nothing' | 'unreadable'
  label: string
  scanned: number | null
  counts: Counts | null
  findings: DriftFinding[]
  not_scanned: { file: string; why: string }[]
}
export interface DriftItem extends DriftRow { text: string | null }

/** The listing of a picked project. */
export interface Listing {
  picked: true
  key: string
  project: string
  problems: string[]
  records: { available: boolean; complete: boolean; note: string | null }
  designs: DesignRow[]
  flows: FlowRow[]
  usability: UsabilityRow[]
  ui_reviews: { note: string; runs: UiReviewRow[] }
  drift: DriftRow[]
}

export type ListingAnswer = Listing | { picked: false; message: string }
