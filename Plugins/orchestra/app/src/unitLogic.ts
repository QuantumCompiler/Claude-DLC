// Pure logic of the API / Usage switch. No imports, so the mod's tests can load it.

export type Unit = 'api' | 'usage'

export const UNITS: Unit[] = ['api', 'usage']

export const asUnit = (v: unknown): Unit => (v === 'usage' ? 'usage' : 'api')

export type Period = 'year' | 'month' | 'day' | 'hour' | 'run'

export const PERIOD_VALUES: Period[] = ['year', 'month', 'day', 'hour', 'run']

/** The chart's time unit from a setting value; anything unknown reads as "day". */
export const asPeriod = (v: unknown): Period => (PERIOD_VALUES.find(p => p === v) ?? 'day')

export type Formats = { usd: (v: unknown) => string; tokens: (v: unknown) => string }

/** One figure in the shown unit: dollars in API, compact tokens in Usage. */
export function formatCostWith(f: Formats, value: unknown, unit: Unit): string {
  return unit === 'usage' ? f.tokens(value) : f.usd(value)
}

/** The word a title, caption or empty text uses for what is measured. */
export const measure = (unit: Unit): string => (unit === 'usage' ? 'tokens' : 'cost')

export type Window = { used_percentage: number; resets_at: number }
export type PlanLimits = {
  available: boolean
  fresh?: boolean
  captured_at?: number
  age_seconds?: number
  five_hour?: Window
  seven_day?: Window
}

/** Past this many seconds the snapshot is called out of date. */
export const STALE_SECONDS = 30 * 60

export function ago(seconds: number): string {
  const s = Math.max(0, Math.round(seconds))
  if (s < 60) return 'under a minute'
  const m = Math.round(s / 60)
  if (m < 60) return `${m} min`
  const h = Math.floor(m / 60)
  const rest = m % 60
  if (h < 24) return rest ? `${h} h ${rest} min` : `${h} h`
  const d = Math.floor(h / 24)
  return `${d} day${d === 1 ? '' : 's'}`
}

/** "as of 3 min ago", or "last seen 2 h ago, may be out of date". Empty when the snapshot has no age. */
export function asOf(age: number | undefined): string {
  if (age === undefined) return ''
  return age > STALE_SECONDS ? `last seen ${ago(age)} ago, may be out of date` : `as of ${age < 60 ? 'under a minute' : ago(age)} ago`
}

/** "resets in 2 h 10 min" within a day, else "resets Mon 9:00 AM". */
export function resetsText(resetsAt: number, now: Date = new Date()): string {
  const left = resetsAt - now.getTime() / 1000
  if (left < 24 * 3600) return `resets in ${ago(Math.max(left, 60))}`
  const d = new Date(resetsAt * 1000)
  const day = d.toLocaleDateString('en-US', { weekday: 'short' })
  const time = d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })
  return `resets ${day} ${time}`
}

export type LimitLine = { key: 'five_hour' | 'seven_day'; label: string; percent: number; text: string }

/** The windows that are present, as the card words them. A missing window is left out. */
export function limitLines(p: PlanLimits | null | undefined, now: Date = new Date()): LimitLine[] {
  if (!p || !p.available) return []
  const out: LimitLine[] = []
  const names: [LimitLine['key'], string][] = [['five_hour', '5-hour limit'], ['seven_day', 'Weekly limit']]
  for (const [key, label] of names) {
    const w = p[key]
    if (!w) continue
    const percent = Math.min(100, Math.max(0, Math.round(w.used_percentage)))
    out.push({ key, label, percent, text: `${label} ${percent}% used, ${resetsText(w.resets_at, now)}` })
  }
  return out
}

export const NO_PLAN_LIMITS =
  'No plan-limit data yet. Claude Code reports your limits only to a status line: add Orchestra’s status line (README, Running cost in your own status line) and it appears after your next reply.'
