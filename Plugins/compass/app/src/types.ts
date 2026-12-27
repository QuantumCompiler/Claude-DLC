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

export interface Digest {
  date: string
  note: string
  files: { id: string; path: string }[]
  themes: { title: string; files: string[]; summary: string }[]
  items: { file: string; points: string[]; quote: string | null }[]
  ignored: { file: string; what: string }[]
  not_known: string[]
}
export interface DigestRow extends FileRow { date: string; parsed: Digest | null }
export interface DigestItem extends DigestRow { text: string | null }

/** A strategy, priorities or roadmap file, which may not be there. */
export interface SingleFile<T> { path: string; exists: boolean; error: string | null; parsed: T | null; text: string | null }
export interface Status { status: string; status_kind: 'proposal' | 'decided' | null }
export interface StrategyEntry { title: string; detail: string[]; why: string; sources: string[]; evidence: string[] }
export interface Strategy { goals: StrategyEntry[]; next: StrategyEntry[]; dropped: StrategyEntry[]; not_known: string[] }
export interface Priority { ticket: string; priority: string; release: string; reason: string; source: string }
export interface Roadmap extends SingleFile<never> { written_by_compass: boolean; from_queue: boolean; note: string | null }
export interface StrategyView {
  strategy: SingleFile<Strategy> & Status
  priorities: SingleFile<Priority[]> & Status
  roadmap: Roadmap
}

export type LaunchPart = 'notes' | 'announcement' | 'results'
export interface Draft { title: string; body: string }
export interface DraftFile {
  path: string; error: string | null; parsed: Draft | null; text: string | null; status: string; draft: boolean
}
export interface ResultRow { spec: string; measure: string; result: string; data_source: string; evidence: string }
export interface Results { specs: { title: string; link: string }[]; rows: ResultRow[] }
export interface ResultsFile { path: string; error: string | null; parsed: Results | null; text: string | null }
export interface ReleaseRow {
  id: string
  title: string
  in_queue: boolean
  missing: LaunchPart[]
  counts: Record<string, number> | null
  errors: string[]
}
export interface ReleaseItem extends ReleaseRow {
  notes: DraftFile | null
  announcement: DraftFile | null
  results: ResultsFile | null
}

/** The listing of a picked project. */
export interface Listing {
  picked: true
  key: string
  project: string
  problems: string[]
  paths: Record<string, string>
  reviews: { available: boolean; note: string | null }
  specs: SpecRow[]
  research: ResearchRow[]
  feedback: DigestRow[]
  strategy: StrategyView | null
  launch: { queue: boolean; releases: ReleaseRow[] }
}

export type ListingAnswer = Listing | { picked: false; message: string }
