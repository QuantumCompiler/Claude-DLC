/**
 * Charter's Atlas button: pure helpers for the hooks module (hooks/register.tsx), which keeps every use of `$`.
 * The status line comes from `atlas.py status`; the preview address from `atlas.py serve --background`.
 */

export const CONFIG = '.claude/charter/atlas.json'
export const LABEL = '◆ Atlas'
export const STALE_LABEL = '◆ Atlas · stale'

/** The browser pane's own tools, called by the module with no model in the way (the same as Orchestra's). */
export const BROWSER = {
  tabs: 'mcp__Claude_Browser__tabs_context',
  select: 'mcp__Claude_Browser__tabs_select',
  navigate: 'mcp__Claude_Browser__navigate',
  start: 'mcp__Claude_Browser__preview_start',
  show: 'mcp__ccd_view__show_pane',
} as const

/** The button's label from what `atlas.py status` printed: stale when a line starts with "stale". */
export function labelFor(statusOutput: string): string {
  return statusOutput.split('\n').some(line => line.startsWith('stale')) ? STALE_LABEL : LABEL
}

/** The settings file of a project, from its folder. */
export function configPath(cwd: string): string {
  return `${cwd.replace(/\/+$/, '')}/${CONFIG}`
}

/** The arguments of `atlas.py status` (after the script's path). */
export function statusArgs(cwd: string, data: string): string[] {
  return ['status', '--config', configPath(cwd), '--root', cwd, '--data', data]
}

/** The arguments of `atlas.py serve --background` (after the script's path). */
export function serveArgs(cwd: string, data: string): string[] {
  return ['serve', '--background', '--data', data, '--config', configPath(cwd), '--root', cwd]
}

/** The first http://127.0.0.1 address in what `serve --background` printed; undefined when there is none. */
export function addressOf(stdout: string): string | undefined {
  return stdout.split('\n').map(l => l.trim()).find(l => /^http:\/\/127\.0\.0\.1[:/]\S*$/.test(l))
}

/** The reason for a toast when the command failed: its last stderr line, else its stdout, else the exit code. */
export function failureReason(exitCode: number, stdout: string, stderr: string): string {
  const last = (s: string): string => s.split('\n').map(l => l.trim()).filter(l => l !== '').pop() ?? ''
  return last(stderr) || last(stdout) || `atlas.py exited ${exitCode}`
}

/** The toast text for a failed press. */
export function failureToast(reason: string): string {
  return `Could not open the Atlas: ${reason}`
}

/** The toast text when there is no browser pane: the address, to open by hand. */
export function addressToast(url: string): string {
  return `Atlas preview: ${url}`
}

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
