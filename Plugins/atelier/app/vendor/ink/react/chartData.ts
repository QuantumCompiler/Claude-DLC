import type { ChartSeries, StackedColumn, BarListRow } from './components/Charts'

const two = (n: number) => String(n).padStart(2, '0')
const dayKey = (d: Date) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`
const longDay = (d: Date) => d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })

function totalsOf<T>(items: T[], key: (t: T) => string, value: (t: T) => number): Map<string, number> {
  const totals = new Map<string, number>()
  for (const t of items) {
    const v = value(t)
    totals.set(key(t), (totals.get(key(t)) ?? 0) + (Number.isFinite(v) ? v : 0))
  }
  return totals
}

/** A series list for a chart: the `limit` (default 3) keys with the largest total, in that order (ties by key name), then one 'other' series if more exist. */
export function topSeries<T>(
  items: T[],
  key: (t: T) => string,
  value: (t: T) => number = () => 1,
  limit = 3,
  label: (k: string) => string = k => k,
): ChartSeries[] {
  const totals = totalsOf(items, key, value)
  const ranked = [...totals.keys()].sort((a, b) => (totals.get(b) ?? 0) - (totals.get(a) ?? 0) || a.localeCompare(b))
  const series: ChartSeries[] = ranked.slice(0, limit).map(k => ({ key: k, label: label(k) }))
  if (ranked.length > limit) series.push({ key: 'other', label: 'Other' })
  return series
}

/** The series key an item belongs to once folded: its own key when it is among the top series, else 'other'. */
export function seriesKeyOf(series: ChartSeries[], key: string): string {
  return series.some(s => s.key === key) ? key : 'other'
}

/**
 * One column per calendar day (local time) ending at the newest item's day (or `now` when there are none), `days` (default 14) at most.
 * It starts no earlier than the first day that has an item but shows at least `minDays` (default 7) ending at the newest day.
 * `key` = "YYYY-MM-DD", `label` = day of month, `longLabel` = "Thu, Dec 17", `parts` = the summed `value` per folded series key.
 * Items whose `when` is undefined are skipped.
 */
export function dayColumns<T>(o: {
  items: T[]
  when: (t: T) => Date | undefined
  series: ChartSeries[]
  key: (t: T) => string
  value?: (t: T) => number
  days?: number
  minDays?: number
  now?: Date
}): StackedColumn[] {
  const days = Math.max(1, Math.floor(o.days ?? 14))
  const minDays = Math.min(days, Math.max(1, Math.floor(o.minDays ?? 7)))
  const value = o.value ?? (() => 1)
  const dated: { t: T; d: Date }[] = []
  for (const t of o.items) {
    const d = o.when(t)
    if (d && !isNaN(d.getTime())) dated.push({ t, d })
  }
  const newest = dated.length > 0 ? new Date(Math.max(...dated.map(x => x.d.getTime()))) : (o.now ?? new Date())
  const columns: StackedColumn[] = []
  const index = new Map<string, StackedColumn>()
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(newest.getFullYear(), newest.getMonth(), newest.getDate() - i)
    const c: StackedColumn = { key: dayKey(d), label: String(d.getDate()), longLabel: longDay(d), parts: {} }
    columns.push(c)
    index.set(c.key, c)
  }
  const used = new Set<string>()
  for (const { t, d } of dated) {
    const c = index.get(dayKey(d))
    if (!c) continue
    used.add(c.key)
    const k = seriesKeyOf(o.series, o.key(t))
    const v = value(t)
    c.parts[k] = (c.parts[k] ?? 0) + (Number.isFinite(v) ? v : 0)
  }
  const spent = columns.findIndex(c => used.has(c.key))
  const first = Math.min(spent < 0 ? days - 1 : spent, days - minDays)
  return columns.slice(first)
}

/** BarList rows: totals per key sorted high to low (ties by key), `color` = the series position (top series 0..2, the rest 3 = 'other' when `series` is from `topSeries` with its default limit; a key outside `series` with no 'other' entry gets `series.length`). */
export function barRows<T>(o: {
  items: T[]
  key: (t: T) => string
  value?: (t: T) => number
  series: ChartSeries[]
  label?: (k: string) => string
}): BarListRow[] {
  const totals = totalsOf(o.items, o.key, o.value ?? (() => 1))
  const label = o.label ?? ((k: string) => k)
  const position = (k: string) => {
    const i = o.series.findIndex(s => s.key === seriesKeyOf(o.series, k))
    return i >= 0 ? i : o.series.length
  }
  return [...totals.keys()]
    .sort((a, b) => (totals.get(b) ?? 0) - (totals.get(a) ?? 0) || a.localeCompare(b))
    .map(k => ({ key: k, label: label(k), value: totals.get(k) ?? 0, color: position(k) }))
}
