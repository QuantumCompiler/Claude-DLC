/**
 * Opening the app in the desktop app's browser pane without the model: the hooks module calls the pane's
 * own tools (`tabs_context`, `tabs_select`, `preview_start`) and the app's `show_pane` itself. Pure helpers.
 */

export const BROWSER = {
  tabs: 'mcp__Claude_Browser__tabs_context',
  select: 'mcp__Claude_Browser__tabs_select',
  navigate: 'mcp__Claude_Browser__navigate',
  start: 'mcp__Claude_Browser__preview_start',
  show: 'mcp__ccd_view__show_pane',
} as const

/** The origin of an http(s) address, such as `http://127.0.0.1:4317`; undefined for anything else. */
export function originOf(url: string): string | undefined {
  const m = /^(https?:\/\/[^/?#]+)/i.exec(url.trim())
  return m?.[1]?.toLowerCase()
}

/** The tab already showing this address's origin, read from `tabs_context`'s answer (JSON, then prose). */
export function tabFor(answer: string, url: string): string | undefined {
  const origin = originOf(url)
  const json = /^\s*(\{[\s\S]*?\n\})/.exec(answer)?.[1]
  if (origin === undefined || json === undefined) return undefined
  try {
    const parsed = JSON.parse(json) as { tabs?: { tabId?: unknown; origin?: unknown }[] }
    const tab = (parsed.tabs ?? []).find(t => typeof t.origin === 'string' && originOf(t.origin) === origin)
    return typeof tab?.tabId === 'string' ? tab.tabId : undefined
  } catch {
    return undefined
  }
}

/** The text of a tool's answer, whatever shape the engine gave it. */
export function answerText(r: unknown): string {
  if (r === null || typeof r !== 'object') return ''
  const o = r as { text?: unknown; result?: unknown }
  if (typeof o.text === 'string') return o.text
  if (typeof o.result === 'string') return o.result
  if (Array.isArray(o.result)) {
    return o.result.map(b => (b && typeof b === 'object' && typeof (b as { text?: unknown }).text === 'string') ? (b as { text: string }).text : '').join('\n')
  }
  return ''
}

/** The button's label: how many review requests wait for you, when any do. */
export function buttonLabel(waiting: number): string {
  return waiting > 0 ? `◆ counsel-review · ${waiting}` : '◆ counsel-review'
}
