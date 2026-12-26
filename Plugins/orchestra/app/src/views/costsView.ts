// relative, not @ink/react: the mod test runner imports this file
import { modelName } from '../../vendor/ink/react/models'
import type { Period, Unit } from '../unitLogic'

export { modelName }

export type Session = {
  session: string
  name?: string
  project?: string
  start?: string
  last?: string
  end?: string
  calls?: number | string
  total_usd?: number | string | null
  /** Calls whose price is an estimate (the ledger leaves the key out when there are none). */
  estimated_calls?: number
  error?: string
  by_model_usd: Record<string, number | string>
  by_agent: Record<string, { usd: number | string; models?: unknown }>
  by_kind_usd: Record<string, number | string>
  tokens_by_kind?: Record<string, number | string>
  /** Per model: input, output, cache_read, cache_write. */
  tokens_by_model_kind?: Record<string, Record<string, number | string>>
}

export type { Unit }

/** The kinds of tokens a count is made of (not web searches), in the order they are listed. */
export const TOKEN_KINDS = ['input', 'output', 'cache_read', 'cache_write'] as const

export type Series = { key: string; label: string }
export type Column = { key: string; label: string; longLabel: string; parts: Record<string, number> }
export type BarRow = { key: string; label: string; value: number; color: number }

const num = (v: unknown): number => {
  const n = Number(v)
  return Number.isFinite(n) ? n : 0
}

/** The session's own cost, or undefined when it has no figure. */
export function figure(s: Session): number | undefined {
  if (s.error || s.total_usd === undefined || s.total_usd === null || s.total_usd === '') return undefined
  const n = Number(s.total_usd)
  return Number.isFinite(n) ? n : undefined
}

export const cost = (s: Session): number => figure(s) ?? 0

/** What follows a dollar figure made of these sessions: " est." when any of it is an estimate. Token counts are
 * never estimates, so Usage mode has no mark. */
export function estMark(sessions: Pick<Session, 'total_usd' | 'estimated_calls' | 'error'>[], unit: Unit = 'api'): string {
  return unit === 'api' && sessions.some(s => !s.error && num(s.estimated_calls) > 0) ? ' est.' : ''
}

export function startOf(s: Session): Date | undefined {
  const t = s.start ?? s.last
  if (!t) return undefined
  const d = new Date(t)
  return isNaN(d.getTime()) ? undefined : d
}

const two = (n: number) => String(n).padStart(2, '0')

export function dayKey(d: Date): string {
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`
}

const longDay = (d: Date) => d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })

/** "09:20 PM" inside a day group; "Dec 17, 09:20 PM" when the list is flat. */
export function startedAt(d: Date | undefined, withDay: boolean): string {
  if (!d) return ''
  return withDay
    ? d.toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
    : d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })
}

/** Values per model id summed by the model's name (a dated and an undated id are one model). */
export function byModelName(map: Record<string, number | string>): Record<string, number> {
  const out: Record<string, number> = {}
  for (const [id, v] of Object.entries(map)) out[modelName(id)] = (out[modelName(id)] ?? 0) + num(v)
  return out
}

/** Tokens per model id and kind, summed by the model's name. */
export function kindsByModelName(map: Record<string, Record<string, number | string>>): Record<string, Record<string, number>> {
  const out: Record<string, Record<string, number>> = {}
  for (const [id, kinds] of Object.entries(map)) {
    const sum = (out[modelName(id)] ??= {})
    for (const [kind, v] of Object.entries(kinds)) sum[kind] = (sum[kind] ?? 0) + num(v)
  }
  return out
}

/** The first id of the name with the largest total (first wins ties). */
function topModel(values: [string, number][]): string | undefined {
  const totals: Record<string, { id: string; total: number }> = {}
  for (const [id, v] of values) (totals[modelName(id)] ??= { id, total: 0 }).total += v
  let best: string | undefined
  let top = -Infinity
  for (const { id, total } of Object.values(totals)) if (total > top) { top = total; best = id }
  return best
}

export function mainModel(s: Session): string | undefined {
  return topModel(Object.entries(s.by_model_usd ?? {}).map(([id, v]) => [id, num(v)]))
}

/** How many models the session used, by name, in the shown unit. */
export const modelCount = (s: Session, unit: Unit = 'api'): number =>
  new Set(Object.keys((unit === 'usage' ? s.tokens_by_model_kind : s.by_model_usd) ?? {}).map(modelName)).size

/** The model with the most of the shown unit: dollars in API, tokens in Usage (first wins ties). */
export function mainModelIn(s: Session, unit: Unit): string | undefined {
  if (unit === 'api') return mainModel(s)
  return topModel(Object.entries(s.tokens_by_model_kind ?? {}).map(([id, kinds]) => [id, modelTokens(kinds)]))
}

export function totalTokens(s: Session): number | undefined {
  if (!s.tokens_by_kind) return undefined
  return Object.values(s.tokens_by_kind).reduce<number>((sum, v) => sum + num(v), 0)
}

/** The tokens the ledger counted for the session (web searches are not tokens), or undefined when it could not count. */
export function usageTokens(s: Session): number | undefined {
  if (!s.tokens_by_kind) return undefined
  return Object.entries(s.tokens_by_kind).reduce<number>((sum, [k, v]) => (k === 'web_searches' ? sum : sum + num(v)), 0)
}

/** The session's figure in the shown unit, or undefined when it has none (an error with nothing counted). */
export function figureIn(s: Session, unit: Unit): number | undefined {
  return unit === 'usage' ? usageTokens(s) : figure(s)
}

export const costIn = (s: Session, unit: Unit): number => figureIn(s, unit) ?? 0

/** One model's tokens of any kind. */
const modelTokens = (kinds: Record<string, number | string>): number => Object.values(kinds).reduce<number>((sum, v) => sum + num(v), 0)

/** The model with the most tokens (or dollars), first wins ties. */
export function busiestModel(sessions: Session[], unit: Unit): string | undefined {
  const totals: Record<string, number> = {}
  for (const s of sessions) for (const [name, v] of shares(s, 'model', unit)) totals[name] = (totals[name] ?? 0) + v
  let best: string | undefined
  let top = 0
  for (const [name, v] of Object.entries(totals)) if (v > top) { top = v; best = name }
  return best
}

/** The day with the most tokens (or dollars): its key and total. */
export function busiestDay(sessions: Session[], unit: Unit): { key: string; total: number } | undefined {
  const totals: Record<string, number> = {}
  for (const s of sessions) {
    const d = startOf(s)
    if (d) totals[dayKey(d)] = (totals[dayKey(d)] ?? 0) + costIn(s, unit)
  }
  let best: { key: string; total: number } | undefined
  for (const [key, total] of Object.entries(totals)) if (total > (best?.total ?? 0)) best = { key, total }
  return best
}

/** Token totals over the sessions, per kind (input, output, cache read, cache write). */
export function kindTotals(sessions: Session[]): Record<string, number> {
  const out = { input: 0, output: 0, cache_read: 0, cache_write: 0 }
  for (const s of sessions) {
    const k = s.tokens_by_kind
    if (!k) continue
    out.input += num(k.input)
    out.output += num(k.output)
    out.cache_read += num(k.cache_read)
    out.cache_write += num(k.cache_write_5m) + num(k.cache_write_1h)
  }
  return out
}

/** The project's label everywhere: its name, else the last folder of its path, else "unknown project". */
export const projectName = (s: Session): string => {
  if (s.name) return s.name
  const folder = (s.project ?? '').replace(/[\\/]+$/, '').split(/[\\/]/).pop()
  return folder || 'unknown project'
}

/** The top 3 names by total, the rest folded into "Other". Colors come from position. */
export function stackOrder(names: string[], totals: Record<string, number>): Series[] {
  const ranked = [...new Set(names)].sort((a, b) => (totals[b] ?? 0) - (totals[a] ?? 0) || a.localeCompare(b))
  const series: Series[] = ranked.slice(0, 3).map(n => ({ key: n, label: n }))
  if (ranked.length > 3) series.push({ key: 'other', label: 'Other' })
  return series
}

type By = 'model' | 'project'

function shares(s: Session, by: By, unit: Unit = 'api'): [string, number][] {
  if (unit === 'usage') {
    // what the ledger could count; an error row with nothing counted has no share
    if (by === 'project') return s.tokens_by_kind ? [[projectName(s), costIn(s, unit)]] : []
    return Object.entries(s.tokens_by_model_kind ?? {}).map(([id, kinds]) => [modelName(id), modelTokens(kinds)])
  }
  if (s.error) return []
  if (by === 'project') return [[projectName(s), cost(s)]]
  return Object.entries(s.by_model_usd ?? {}).map(([id, v]) => [modelName(id), num(v)])
}

export function totalsBy(sessions: Session[], by: By, unit: Unit = 'api'): Record<string, number> {
  const totals: Record<string, number> = {}
  for (const s of sessions) for (const [name, v] of shares(s, by, unit)) totals[name] = (totals[name] ?? 0) + v
  return totals
}

export function seriesFor(sessions: Session[], by: By, unit: Unit = 'api'): Series[] {
  const totals = totalsBy(sessions, by, unit)
  return stackOrder(Object.keys(totals), totals)
}

/** One column per calendar day, the newest day last. It starts at the first day with spend within the last `days`, and spans at least 7 days. */
export function perDay(sessions: Session[], by: By, days = 14, unit: Unit = 'api'): Column[] {
  const dated = sessions.map(startOf).filter((d): d is Date => d !== undefined)
  if (dated.length === 0) return []
  const newest = new Date(Math.max(...dated.map(d => d.getTime())))
  const columns: Column[] = []
  const index: Record<string, Column> = {}
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(newest.getFullYear(), newest.getMonth(), newest.getDate() - i)
    const c = { key: dayKey(d), label: String(d.getDate()), longLabel: longDay(d), parts: {} }
    columns.push(c)
    index[c.key] = c
  }
  for (const s of sessions) {
    const d = startOf(s)
    const c = d && index[dayKey(d)]
    if (!c) continue
    for (const [name, v] of shares(s, by, unit)) c.parts[name] = (c.parts[name] ?? 0) + v
  }
  const spent = columns.findIndex(c => Object.values(c.parts).some(v => v > 0))
  const first = Math.min(spent < 0 ? days - 1 : spent, days - Math.min(7, days))
  return columns.slice(first)
}

export type { Period }

/** The chart's time units, with how many bars each shows at most (the newest ones). */
export const PERIODS: { value: Period; label: string; cap: number; noun: string; per: string }[] = [
  { value: 'year', label: 'Years', cap: 5, noun: 'years', per: 'year' },
  { value: 'month', label: 'Months', cap: 12, noun: 'months', per: 'month' },
  { value: 'day', label: 'Days', cap: 14, noun: 'days', per: 'day' },
  { value: 'hour', label: 'Hours', cap: 24, noun: 'hours', per: 'hour' },
  { value: 'run', label: 'Per run', cap: 30, noun: 'runs', per: 'run' },
]

const periodInfo = (period: Period) => PERIODS.find(p => p.value === period) ?? PERIODS[2]!

/** The chart title: "Cost per day", "Tokens per hour", "Cost per run". */
export function periodTitle(period: Period, unit: Unit): string {
  return `${unit === 'usage' ? 'Tokens' : 'Cost'} per ${periodInfo(period).per}`
}

/** The note under the chart: "Showing the latest 14 days." */
export function periodNote(period: Period): string {
  const p = periodInfo(period)
  return `Showing the latest ${p.cap} ${p.noun}.`
}

const clock = (d: Date) => d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })
const longHour = (d: Date) => `${longDay(d)}, ${clock(d)}`
const runWhen = (d: Date) => `${d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}, ${clock(d)}`

/** The chart's columns for one time unit, the newest last. Year, month and hour end at the newest session and keep empty periods; run is one column per session. */
export function periodColumns(sessions: Session[], by: By, period: Period, unit: Unit = 'api', _now?: Date): Column[] {
  const cap = periodInfo(period).cap
  if (period === 'day') return perDay(sessions, by, cap, unit)
  const dated = sessions.map(s => ({ s, d: startOf(s) })).filter((x): x is { s: Session; d: Date } => x.d !== undefined)
  if (dated.length === 0) return []
  if (period === 'run') {
    return dated
      .map((x, i) => ({ ...x, i }))
      .sort((a, b) => a.d.getTime() - b.d.getTime() || a.i - b.i)
      .filter(x => costIn(x.s, unit) > 0)
      .slice(-cap)
      .map((x, n) => {
        const parts: Record<string, number> = {}
        for (const [name, v] of shares(x.s, by, unit)) parts[name] = (parts[name] ?? 0) + v
        return { key: `${x.s.session}#${x.i}`, label: String(n + 1), longLabel: `${projectName(x.s)} · ${runWhen(x.d)}`, parts }
      })
  }
  const newest = new Date(Math.max(...dated.map(x => x.d.getTime())))
  const at = (back: number): Date => {
    if (period === 'year') return new Date(newest.getFullYear() - back, 0, 1)
    if (period === 'month') return new Date(newest.getFullYear(), newest.getMonth() - back, 1)
    return new Date(newest.getFullYear(), newest.getMonth(), newest.getDate(), newest.getHours() - back)
  }
  const keyOf = (d: Date): string => {
    if (period === 'year') return String(d.getFullYear())
    if (period === 'month') return `${d.getFullYear()}-${two(d.getMonth() + 1)}`
    return `${dayKey(d)}T${two(d.getHours())}`
  }
  const columns: Column[] = []
  const index: Record<string, Column> = {}
  for (let i = cap - 1; i >= 0; i--) {
    const d = at(i)
    const c: Column = period === 'year'
      ? { key: keyOf(d), label: String(d.getFullYear()), longLabel: String(d.getFullYear()), parts: {} }
      : period === 'month'
        ? { key: keyOf(d), label: d.toLocaleDateString('en-US', { month: 'short' }), longLabel: d.toLocaleDateString('en-US', { month: 'short', year: 'numeric' }), parts: {} }
        : { key: keyOf(d), label: String(d.getHours()), longLabel: longHour(d), parts: {} }
    columns.push(c)
    index[c.key] = c
  }
  for (const { s, d } of dated) {
    const c = index[keyOf(d)]
    if (!c) continue
    for (const [name, v] of shares(s, by, unit)) c.parts[name] = (c.parts[name] ?? 0) + v
  }
  return columns
}

/** Fold every part that is not a named series into "Other". */
export function foldColumns(columns: Column[], series: Series[]): Column[] {
  const known = new Set(series.map(s => s.key))
  return columns.map(c => {
    const parts: Record<string, number> = {}
    for (const [name, v] of Object.entries(c.parts)) {
      const key = known.has(name) ? name : 'other'
      parts[key] = (parts[key] ?? 0) + v
    }
    return { ...c, parts }
  })
}

function barRows(sessions: Session[], by: By, unit: Unit): BarRow[] {
  const totals = totalsBy(sessions, by, unit)
  const series = stackOrder(Object.keys(totals), totals)
  const value = (name: string) => totals[name] ?? 0
  const position = (name: string) => {
    const i = series.findIndex(s => s.key === name)
    return i >= 0 ? i : series.length - 1
  }
  return Object.keys(totals)
    .filter(name => value(name) > 0)
    .sort((a, b) => value(b) - value(a) || a.localeCompare(b))
    .map(name => ({ key: name, label: name, value: value(name), color: position(name) }))
}

export const byProject = (sessions: Session[], unit: Unit = 'api'): BarRow[] => barRows(sessions, 'project', unit)
export const byModel = (sessions: Session[], unit: Unit = 'api'): BarRow[] => barRows(sessions, 'model', unit)

/** Today's sessions are Recent; every other is Previous. */
export function splitRecent(sessions: Session[], now: Date = new Date()): { recent: Session[]; previous: Session[] } {
  const today = dayKey(now)
  const recent: Session[] = []
  const previous: Session[] = []
  for (const s of sessions) {
    const d = startOf(s)
    ;(d && dayKey(d) === today ? recent : previous).push(s)
  }
  return { recent, previous }
}
