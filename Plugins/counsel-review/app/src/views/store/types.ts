/** What the store routes answer (`/api/store*`). */

export interface StoreItem {
  kind: string
  name: string
  title?: string
  summary?: string
  author?: string
  version: string
  min_plugin: string
  requires?: string[]
  state: string
  installed?: boolean
  installed_version?: string
  with?: string
  edited?: boolean
  update?: boolean
  too_new?: boolean
  gone?: boolean
}

export interface StoreList {
  commit: string | null
  fetched_at: string | null
  offline: boolean
  error: string | null
  kinds: string[]
  items: StoreItem[]
}

/** What a file says about itself: a skill's title and what it applies to, or a routine's settings. */
export interface About {
  title?: string
  applies?: string
  skills?: 'all' | string[]
  hunter?: boolean
  min_level?: string
  notes?: string
}

/** One file an install or update would write (or the file in the store, shown on its own). */
export interface FileEntry {
  kind: string
  name: string
  version: string
  author?: string
  text: string
  about?: About
  action?: string
  replaces?: string
  from_version?: string
}

export interface Removal { used_by: string[]; came_with: string[] }

export interface ItemAnswer {
  item: StoreItem
  commit: string
  text: string
  about?: About
  diff?: string
  plan?: FileEntry[]
  kept?: string[]
  refused?: string
  removal?: Removal
}

export interface MissingAnswer {
  plan: FileEntry[]
  commit: string
  why: string
  routine?: string
}

export interface InstallAnswer { trashed?: string[]; default_routine?: boolean }
export interface UpdateAnswer { updated: boolean; refused?: string[] }
export interface CopyAnswer { to: string }
export interface DeleteAnswer { how: string }
