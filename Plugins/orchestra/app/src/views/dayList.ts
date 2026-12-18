const two = (n: number) => String(n).padStart(2, '0')

/** "YYYY-MM-DD" in local time. */
export function dayKey(d: Date): string {
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`
}

/** The date of `t`, or undefined when it is missing or not a date. */
export function dateOf(t: unknown): Date | undefined {
  if (t === undefined || t === null || t === '') return undefined
  const d = new Date(t as string)
  return isNaN(d.getTime()) ? undefined : d
}

/** Local midnight of `d`'s day. */
export function startOfDay(d: Date): Date {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate())
}

/** The items, newest first by `when`; undated items go last. Equal dates keep their order. */
export function newestFirst<T>(items: T[], when: (t: T) => Date | undefined): T[] {
  return items
    .map((item, i) => ({ item, i, t: when(item)?.getTime() }))
    .sort((a, b) => (a.t === undefined ? (b.t === undefined ? 0 : 1) : b.t === undefined ? -1 : b.t - a.t) || a.i - b.i)
    .map(x => x.item)
}

/** The newest of the dates `when` gives, or undefined when none has one. */
export function newest<T>(items: T[], when: (t: T) => Date | undefined): Date | undefined {
  return newestFirst(items, when).map(when).find(d => d !== undefined)
}

/** Today's items are `recent`; every other item, undated ones included, is `previous`. Order is kept. */
export function splitToday<T>(items: T[], when: (t: T) => Date | undefined, now: Date = new Date()): { recent: T[]; previous: T[] } {
  const today = dayKey(now)
  const recent: T[] = []
  const previous: T[] = []
  for (const item of items) {
    const d = when(item)
    ;(d && !isNaN(d.getTime()) && dayKey(d) === today ? recent : previous).push(item)
  }
  return { recent, previous }
}
