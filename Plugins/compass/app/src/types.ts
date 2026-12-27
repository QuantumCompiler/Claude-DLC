/** The data of `page_data.py`; its module docstring is the source. */
export type Level = 'critical' | 'medium' | 'low'

export interface Finding {
  level: Level
  kind: string
  title: string
  section: string
  quote: string
  blurb: string
  fix: string
  line: number | null
  needs_decision: boolean
}

export interface Review {
  state: 'not-reviewed' | 'reviewed' | 'running' | 'unfinished'
  label: string
  counts: Record<Level, number> | null
  findings: Finding[]
  started: string
  finished: string
  reason: string
  run_id: string
}

export interface FileRow { id: string; title: string; path: string; error: string | null }

export interface SpecRow extends FileRow { review: Review }
export interface SpecItem extends SpecRow { text: string | null }

export interface Claim { claim: string; sources: string[]; confidence: string }
export interface Research { question: string; claims: Claim[]; users: string; not_known: string[] }
export interface ResearchRow extends FileRow { date: string; claims: number | null; parsed: Research | null }
export interface SourceEntry { url: string; read: string; passage: string; quotes: string[] }
export interface SourcesLog { path: string; error: string | null; parsed: SourceEntry[] | null; text: string | null }
export interface ResearchItem extends ResearchRow { text: string | null; sources_log: SourcesLog | null }

/** The listing of a picked project. The next views add the types of their rows. */
export interface Listing {
  picked: true
  key: string
  project: string
  problems: string[]
  paths: Record<string, string>
  reviews: { available: boolean; note: string | null }
  specs: SpecRow[]
  research: ResearchRow[]
  feedback: unknown[]
  strategy: unknown
  launch: { queue: boolean; releases: unknown[] }
}

export type ListingAnswer = Listing | { picked: false; message: string }
