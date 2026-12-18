// The runs list's logic, with no React: fold repeats, split recent from previous, group by day, filter, count and word.
// RunsList.tsx only draws what these functions return.
import type { RunRow } from './Runs'

/** A run as `api/runs` lists it: `parent` is the flow run a step belongs to. */
export type Row = RunRow & { parent?: string }

/** One line of the list: the head run, and what folds under it (earlier attempts, or a flow's steps). */
export type Item = {
  key: string
  head: Row
  /** What folded under the head: earlier attempts of the same change (newest first), or a flow's steps (in order). */
  folded: Row[]
  fold: 'attempts' | 'steps' | null
  /** The secondary text under the title ('pass after 2 fails', '3 steps · 1 failed'); '' when nothing folded. */
  note: string
}

export type Tab = 'all' | 'attention' | 'passed'
export const TABS: { id: Tab; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'attention', label: 'Needs attention' },
  { id: 'passed', label: 'Passed' },
]

export type DayGroup = { key: string; heading: string; items: Item[] }

export type Cost = { session: string; last?: string; total_usd?: number }

export const rowKey = (r: Row) => `${r.session}/${r.run}`

/** What a run's result reads as: a run still going is 'running' whatever its last result says. */
const resultOf = (r: Row) => (r.running ? 'running' : r.result)

/** A run needs a look when it failed, was never reviewed, or stopped unfinished; a running one does not yet. */
const needsAttention = (r: Row) => !r.running && ['fail', 'unreviewed', 'unfinished'].includes(r.result)

const isPassed = (r: Row) => !r.running && r.result === 'pass'

/** Scratch runs come from projects named "unknown": their `name` is empty. */
const isScratch = (r: Row) => !r.name

const time = (t: unknown): number => {
  const n = t ? new Date(t as string).getTime() : NaN
  return isNaN(n) ? -Infinity : n
}

const plural = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`

/** "2 fails", "1 unreviewed", "1 unfinished", "3 passes" */
const count = (n: number, result: string) =>
  result === 'fail' ? plural(n, 'fail')
    : result === 'pass' ? plural(n, 'pass', 'passes')
      : `${n} ${result}`

const joined = (parts: string[]) => parts.length < 3 ? parts.join(' and ') : `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}`

/**
 * The words for a change run more than once. `head` is the newest run, `earlier` the others.
 * 'pass after 2 fails', 'pass after 1 fail and 1 unreviewed'; when every attempt ended alike, 'fail ×3'.
 */
function attemptsNote(head: Row, earlier: Row[]): string {
  const h = resultOf(head)
  if (earlier.every(r => resultOf(r) === h)) return `${h} ×${earlier.length + 1}`
  const tally = new Map<string, number>()
  for (const r of earlier) tally.set(resultOf(r), (tally.get(resultOf(r)) ?? 0) + 1)
  return `${h} after ${joined([...tally].map(([result, n]) => count(n, result)))}`
}

/** "3 steps", or "3 steps · 1 failed" when any step failed. */
function stepsNote(steps: Row[]): string {
  const failed = steps.filter(s => !s.running && s.result === 'fail').length
  return plural(steps.length, 'step') + (failed ? ` · ${failed} failed` : '')
}

/** The label of a fold's chevron: "Show 2 earlier attempts of <title>" / "Hide ...". */
export function foldLabel(item: Item, open: boolean): string {
  const what = item.fold === 'steps' ? plural(item.folded.length, 'step') : plural(item.folded.length, 'earlier attempt')
  return `${open ? 'Hide' : 'Show'} ${what} of ${item.head.title}`
}

/**
 * Folds the runs into lines, newest first (by the head's `started`; a run with no usable one goes last).
 *  - A flow's steps (`parent` is the `run` of a flow row in the list) fold under the flow, in the order they ran.
 *    A step whose flow is not in the list stays an ordinary row. A step is never folded further (one level).
 *  - Other runs with the same title, project name and kind are one change: the newest is the head, the others
 *    fold under it. A flow row does not fold with other flows; it only holds its steps.
 */
export function fold(rows: Row[]): Item[] {
  const flows = new Set(rows.filter(r => r.kind === 'flow').map(r => r.run))
  const isStep = (r: Row) => !!r.parent && flows.has(r.parent)
  const newest = [...rows].sort((a, b) => time(b.started) - time(a.started))

  const items: Item[] = []
  const changes = new Map<string, Item>()
  for (const r of newest) {
    if (isStep(r)) continue
    if (r.kind === 'flow') {
      const steps = newest.filter(s => s.parent === r.run).reverse()
      items.push({ key: rowKey(r), head: r, folded: steps, fold: steps.length ? 'steps' : null, note: steps.length ? stepsNote(steps) : '' })
      continue
    }
    const id = JSON.stringify([r.title, r.name, r.kind])
    const same = changes.get(id)
    if (same) {
      same.folded.push(r)
      same.fold = 'attempts'
      same.note = attemptsNote(same.head, same.folded)
    } else {
      const item: Item = { key: rowKey(r), head: r, folded: [], fold: null, note: '' }
      changes.set(id, item)
      items.push(item)
    }
  }
  return items
}

/** Keeps the lines of a tab. A fold belongs to the tab of its head's result; a flow, to its own result. */
export function inTab(items: Item[], tab: Tab): Item[] {
  return tab === 'all' ? items : items.filter(i => tab === 'attention' ? needsAttention(i.head) : isPassed(i.head))
}

/** The scratch lines are left out unless asked for. */
export function withScratch(items: Item[], show: boolean): Item[] {
  return show ? items : items.filter(i => !isScratch(i.head))
}

/**
 * What the tabs show: each tab's count and how many scratch lines the current tab hides.
 * The tab counts follow the scratch switch (they count what would be shown); the hidden count is for `tab`.
 */
export function counts(items: Item[], tab: Tab, showScratch: boolean): { tabs: Record<Tab, number>; scratch: number } {
  const tabs = { all: 0, attention: 0, passed: 0 }
  for (const t of TABS) tabs[t.id] = withScratch(inTab(items, t.id), showScratch).length
  return { tabs, scratch: inTab(items, tab).filter(i => isScratch(i.head)).length }
}

/** The viewer's local calendar day of a time, 'YYYY-M-D'; null when there is no usable time. */
function dayKey(t: unknown): string | null {
  const n = time(t)
  if (n === -Infinity) return null
  const d = new Date(n)
  return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`
}

/** "Today", "Yesterday", else "Dec 16" (with the year when it is not this year). */
function dayHeading(t: unknown, now: Date): string {
  const key = dayKey(t)
  if (key === null) return 'Earlier'
  if (key === dayKey(now)) return 'Today'
  if (key === dayKey(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1))) return 'Yesterday'
  const d = new Date(time(t))
  return d.toLocaleDateString([], { month: 'short', day: 'numeric', year: d.getFullYear() === now.getFullYear() ? undefined : 'numeric' })
}

/**
 * Splits the lines in two: Recent holds those whose head started today (the viewer's local day) or is running;
 * Previous holds the rest, and the lines with no usable time.
 */
export function splitRecent(items: Item[], now = new Date()): { recent: Item[]; previous: Item[] } {
  const today = dayKey(now)
  const isRecent = (i: Item) => !!i.head.running || dayKey(i.head.started) === today
  return { recent: items.filter(isRecent), previous: items.filter(i => !isRecent(i)) }
}

/**
 * The lines (already newest first) in one group per local day of the head's `started`; "Earlier" is last.
 * With `asToday` (the Recent section) every line is in one group headed "Today", a running run from an earlier day too.
 */
export function groupByDay(items: Item[], now = new Date(), asToday = false): DayGroup[] {
  const groups: DayGroup[] = []
  for (const item of items) {
    const at = asToday ? now : item.head.started
    const key = dayKey(at) ?? 'earlier'
    let g = groups.find(x => x.key === key)
    if (!g) groups.push(g = { key, heading: dayHeading(at, now), items: [] })
    g.items.push(item)
  }
  return groups.sort((a, b) => Number(a.key === 'earlier') - Number(b.key === 'earlier'))
}

/**
 * "Today: 12 runs · 9 pass · 2 fail" (the cost follows it, drawn apart in Mono). Runs are the lines after folding:
 * a fold counts as its head, a flow's steps count under the flow. 'unreviewed' and 'unfinished' only when above zero.
 */
export function summary(group: DayGroup): string {
  const n = (result: string) => group.items.filter(i => i.head.result === result && !i.head.running).length
  const parts = [plural(group.items.length, 'run'), `${n('pass')} pass`, `${n('fail')} fail`]
  if (n('unreviewed')) parts.push(`${n('unreviewed')} unreviewed`)
  if (n('unfinished')) parts.push(`${n('unfinished')} unfinished`)
  return `${group.heading}: ${parts.join(' · ')}`
}

/** The cost of the sessions whose `last` falls on the group's day; null when `costs` has not loaded. */
export function dayCost(group: DayGroup, costs: Cost[] | null | undefined): number | null {
  if (!costs) return null
  const key = group.key === 'earlier' ? null : group.key
  return costs.filter(c => dayKey(c.last) === key).reduce((sum, c) => sum + (Number(c.total_usd) || 0), 0)
}

/** The Started column under a day heading: only the time, 'hh:mm'. */
export function clock(t: unknown): string {
  const n = time(t)
  if (n === -Infinity) return ''
  const d = new Date(n)
  // 24-hour, zero padded, whatever the viewer's locale.
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}
