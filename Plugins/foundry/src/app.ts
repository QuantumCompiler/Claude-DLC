// The web app's views and what its events carry, as plain values. Pure: no `$`.

/** A view of the app: its hash route without the leading `#/`. */
export type View = string

/** The Routines & Skills view for `/foundry:info routines <args>`: `show <name>` opens that routine. */
export function routinesView(args: string): View {
  const words = args.trim().split(/\s+/).filter(w => w !== '')
  if (words[0] === 'show' && words[1] !== undefined) return `reviews/routines/routine/${encodeURIComponent(words[1])}`
  return 'reviews/routines'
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
