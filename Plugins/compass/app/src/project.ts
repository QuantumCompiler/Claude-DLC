/** Which project's files the page shows. Framed in the Orchestra hub, the hub picks and says so in the address
 *  (`#/specs?project=<key>`); its "All projects" passes none, which is "no project picked". Alone, the page's own
 *  picker picks, and the choice is kept. */
import { useEffect } from 'react'
import { LINKED, useLoad } from './api'

export const EMBEDDED = window.name === 'ink-embedded'
const STORE = 'compass-project'

export function inHash(): string {
  const m = location.hash.match(/[?&]project=([^&]*)/)
  try { return m ? decodeURIComponent(m[1]) : '' } catch { return '' }
}

export interface ProjectEntry { key: string; name: string }

export interface Project {
  /** The project's key; '' for none; null while the projects are read. */
  key: string | null
  list: ProjectEntry[]
  error?: string
  retry: () => void
}

function stored(): string {
  try { return localStorage.getItem(STORE) ?? '' } catch { return '' }
}

export function keep(key: string): void {
  try { localStorage.setItem(STORE, key) } catch { /* storage refused: the choice lasts until a reload */ }
}

/** `chosen` is what the picker was set to since the page loaded, else null. */
export function useProject(chosen: string | null): Project {
  const load = useLoad<{ projects: ProjectEntry[] }>(EMBEDDED ? null : 'api/projects')
  // The stored choice outlives the server, so a session's link could show another project: it shows its own.
  const opened = !EMBEDDED && LINKED && chosen === null && !!load.data?.projects.some(p => p.key === 'here')
  useEffect(() => { if (opened) keep('here') }, [opened])
  if (EMBEDDED) return { key: inHash(), list: [], retry: load.retry }
  if (!load.data) return { key: null, list: [], error: load.error, retry: load.retry }
  const list = load.data.projects
  const has = (k: string) => list.some(p => p.key === k)
  const wanted = chosen ?? (opened ? 'here' : stored())
  const key = wanted && has(wanted) ? wanted : has('here') ? 'here' : list.length === 1 ? list[0].key : ''
  return { key, list, retry: load.retry }
}
