// The web app's views and what its events carry, as plain values. Pure: no `$`.
import type { Setup } from './setup'

/** A view of the app: its hash route without the leading `#/`. */
export type View = string

/** The Routines & Skills view for `/counsel-review:routines <args>`: `show <name>` opens that routine. */
export function routinesView(args: string): View {
  const words = args.trim().split(/\s+/).filter(w => w !== '')
  if (words[0] === 'show' && words[1] !== undefined) return `routines/routine/${encodeURIComponent(words[1])}`
  return 'routines'
}

/** The page's Start review, as the setup that `runArgs` checks and turns into the review skill's arguments. */
export function reviewEvent(e: Record<string, unknown>): Setup & { save: boolean } {
  const text = (k: string): string => (typeof e[k] === 'string' ? (e[k] as string) : '')
  return {
    mode: text('mode') === 'peer' ? 'peer' : 'self',
    target: text('target'),
    routine: text('routine') || 'default',
    base: text('base'),
    repo: text('repo'),
    clone: e['clone'] === true,
    keepClone: e['keep_clone'] === true,
    diff: e['diff'] === true,
    routines: [],
    context: Array.isArray(e['context']) ? (e['context'] as unknown[]).filter((c): c is string => typeof c === 'string') : [],
    from: text('from'),
    skills: Array.isArray(e['skills']) ? (e['skills'] as unknown[]).filter((c): c is string => typeof c === 'string') : [],
    carry: e['carry'] === true,
    others: text('others') === 'read' || text('others') === 'judge' ? (text('others') as 'read' | 'judge') : '',
    note: '',
    save: e['save'] === true,
  }
}

/** The review id a Send event names, or null when it isn't one (the server checks too). */
export function sendId(e: Record<string, unknown>): string | null {
  const id = e['id']
  return typeof id === 'string' && /^\d{8}-\d{6}-[0-9a-f]{4}$/.test(id) ? id : null
}

/** The send skill's arguments for an app event: the review id, and `report` when Claude has comments to write
 * before the report is generated (otherwise it posts the latest report). */
export function sendArgs(e: Record<string, unknown>): string | null {
  const id = sendId(e)
  if (id === null) return null
  return e['what'] === 'report' ? `${id} report` : id
}
