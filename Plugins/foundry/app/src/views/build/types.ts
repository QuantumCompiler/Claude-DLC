/** GET /api/library: what an implementation can use (orchestra_core/appdata.py). */
export interface LibraryItem {
  name: string
  source: string
  path: string
  text: string
  problem: string
  description?: string
  title?: string
  kind?: string
  /** A project's own file: the project's name. */
  project?: string
  /** The default its project keeps with its files. */
  project_default?: boolean
}

export interface Library { routines: LibraryItem[]; skills: LibraryItem[]; rules: LibraryItem[]; default: string; default_from?: 'project' | 'yours' }
