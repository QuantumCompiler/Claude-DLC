import { createContext, useContext } from 'react'
import type { ProjectRow } from './hub'

/** The projects in Autonomous Mode, for every list of projects to mark. `here`: the server's own project is one. */
export type Marked = { keys: Set<string>; names: Set<string>; paths: Set<string>; here: boolean }

export const NONE: Marked = { keys: new Set(), names: new Set(), paths: new Set(), here: false }

export const MARK = 'Autonomous'

export function markedProjects(projects: ProjectRow[], here: string | null): Marked {
  const on = projects.filter(p => p.autonomous)
  return {
    keys: new Set(on.map(p => p.key)),
    names: new Set(on.map(p => p.name)),
    paths: new Set(on.flatMap(p => p.paths)),
    here: on.some(p => p.key === here),
  }
}

export const Autonomous = createContext<Marked>(NONE)

/** What a list knows of a project: its key when it has one, else its folder or its name. */
export type Ref = { key?: string; path?: string }

/** The mark of a project, for `ProjectName`: null when it is not in the mode. */
export function useMark(): (name: string, ref?: Ref) => string | null {
  const marked = useContext(Autonomous)
  return (name, ref = {}) => {
    const on = ref.key ? marked.keys.has(ref.key) : (!!ref.path && marked.paths.has(ref.path)) || marked.names.has(name)
    return on ? MARK : null
  }
}

/** A project's name in plain text, for pickers, charts and shared lists that take text only. */
export function useProjectWords(): (name: string, ref?: Ref) => string {
  const mark = useMark()
  return (name, ref) => {
    const found = mark(name, ref)
    return found ? `${name} · ${found}` : name
  }
}
