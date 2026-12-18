export type Session = {
  session: string
  name?: string
  project?: string
  start?: string
  last?: string
  end?: string
  calls?: number | string
  total_usd?: number | string | null
  error?: string
  by_model_usd: Record<string, number | string>
  by_agent: Record<string, { usd: number | string; models?: unknown }>
  by_kind_usd: Record<string, number | string>
  tokens_by_kind?: Record<string, number | string>
}

export type Series = { key: string; label: string }
export type Column = { key: string; label: string; longLabel: string; parts: Record<string, number> }
export type BarRow = { key: string; label: string; value: number; color: number }
export type SortKey = 'cost' | 'project' | 'started' | 'model' | 'tokens'
export type SortDir = 'asc' | 'desc'
export type DayGroup = { key: string; heading: string; sessions: Session[]; total: number }

const num = (v: unknown): number => {
  const n = Number(v)
  return Number.isFinite(n) ? n : 0
}

/** One money format everywhere: $1,234.50, <$0.01 for a trace, $0.00 for nothing. */
export function usd(v: unknown): string {
  const n = num(v)
  if (n > 0 && n < 0.005) return '<$0.01'
  return '$' + n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

/** A compact count: 842, 12.4k, 8.2M, 1.3B. */
export function tokens(v: unknown): string {
  const n = num(v)
  const units: [number, string][] = [[1e3, 'k'], [1e6, 'M'], [1e9, 'B']]
  if (Math.abs(n) < 1e3) return String(Math.round(n))
  let i = units.length - 1
  while (i > 0 && Math.abs(n) < units[i][0]) i--
  let text = (n / units[i][0]).toFixed(1)
  if (Math.abs(Number(text)) >= 1000 && i < units.length - 1) {
    i++
    text = (n / units[i][0]).toFixed(1)
  }
  return text + units[i][1]
}

/** The session's own cost, or undefined when it has no figure. */
export function figure(s: Session): number | undefined {
  if (s.error || s.total_usd === undefined || s.total_usd === null || s.total_usd === '') return undefined
  const n = Number(s.total_usd)
  return Number.isFinite(n) ? n : undefined
}

export const cost = (s: Session): number => figure(s) ?? 0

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

export function dayLabel(d: Date, now: Date = new Date()): string {
  const yesterday = new Date(now)
  yesterday.setDate(yesterday.getDate() - 1)
  if (dayKey(d) === dayKey(now)) return 'Today'
  if (dayKey(d) === dayKey(yesterday)) return 'Yesterday'
  return longDay(d)
}

/** "09:20 PM" inside a day group; "Dec 17, 09:20 PM" when the list is flat. */
export function startedAt(d: Date | undefined, withDay: boolean): string {
  if (!d) return ''
  return withDay
    ? d.toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
    : d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })
}

export const modelName = (id: string): string => id.replace(/^claude-/, '')

export function mainModel(s: Session): string | undefined {
  let best: string | undefined
  let top = -Infinity
  for (const [id, v] of Object.entries(s.by_model_usd ?? {})) {
    if (num(v) > top) { top = num(v); best = id }
  }
  return best
}

export const modelCount = (s: Session): number => Object.keys(s.by_model_usd ?? {}).length

export function totalTokens(s: Session): number | undefined {
  if (!s.tokens_by_kind) return undefined
  return Object.values(s.tokens_by_kind).reduce<number>((sum, v) => sum + num(v), 0)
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

function shares(s: Session, by: By): [string, number][] {
  if (s.error) return []
  if (by === 'project') return [[projectName(s), cost(s)]]
  return Object.entries(s.by_model_usd ?? {}).map(([id, v]) => [modelName(id), num(v)])
}

export function totalsBy(sessions: Session[], by: By): Record<string, number> {
  const totals: Record<string, number> = {}
  for (const s of sessions) for (const [name, v] of shares(s, by)) totals[name] = (totals[name] ?? 0) + v
  return totals
}

export function seriesFor(sessions: Session[], by: By): Series[] {
  const totals = totalsBy(sessions, by)
  return stackOrder(Object.keys(totals), totals)
}

/** One column per calendar day, the newest day last. It starts at the first day with spend within the last `days`, and spans at least 7 days. */
export function perDay(sessions: Session[], by: By, days = 14): Column[] {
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
    for (const [name, v] of shares(s, by)) c.parts[name] = (c.parts[name] ?? 0) + v
  }
  const spent = columns.findIndex(c => Object.values(c.parts).some(v => v > 0))
  const first = Math.min(spent < 0 ? days - 1 : spent, days - Math.min(7, days))
  return columns.slice(first)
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

function barRows(sessions: Session[], by: By): BarRow[] {
  const totals = totalsBy(sessions, by)
  const series = stackOrder(Object.keys(totals), totals)
  const position = (name: string) => {
    const i = series.findIndex(s => s.key === name)
    return i >= 0 ? i : series.length - 1
  }
  return Object.keys(totals)
    .filter(name => totals[name] > 0)
    .sort((a, b) => totals[b] - totals[a] || a.localeCompare(b))
    .map(name => ({ key: name, label: name, value: totals[name], color: position(name) }))
}

export const byProject = (sessions: Session[]): BarRow[] => barRows(sessions, 'project')
export const byModel = (sessions: Session[]): BarRow[] => barRows(sessions, 'model')

export function sortSessions(sessions: Session[], key: SortKey, dir: SortDir): Session[] {
  const time = (s: Session) => startOf(s)?.getTime() ?? 0
  const value = (s: Session): number | string => {
    switch (key) {
      case 'cost': return cost(s)
      case 'project': return projectName(s).toLowerCase()
      case 'started': return time(s)
      case 'model': return modelName(mainModel(s) ?? '').toLowerCase()
      case 'tokens': return totalTokens(s) ?? -1
    }
  }
  const sign = dir === 'asc' ? 1 : -1
  return [...sessions].sort((a, b) => {
    const x = value(a)
    const y = value(b)
    if (x < y) return -sign
    if (x > y) return sign
    return time(b) - time(a)
  })
}

export function groupByDay(sessions: Session[], now: Date = new Date()): DayGroup[] {
  const groups: DayGroup[] = []
  const seen: Record<string, DayGroup> = {}
  for (const s of sessions) {
    const d = startOf(s)
    const key = d ? dayKey(d) : 'unknown'
    let g = seen[key]
    if (!g) {
      g = { key, heading: d ? dayLabel(d, now) : 'Unknown date', sessions: [], total: 0 }
      seen[key] = g
      groups.push(g)
    }
    g.sessions.push(s)
    g.total += cost(s)
  }
  return groups
}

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
