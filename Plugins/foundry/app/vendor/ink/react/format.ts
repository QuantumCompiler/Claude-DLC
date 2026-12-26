const num = (v: unknown): number => {
  const n = Number(v)
  return Number.isFinite(n) ? n : 0
}

/** One money format everywhere: $1,234.50, <$0.01 for a trace, $0.00 for nothing. */
export function formatUsd(v: unknown): string {
  const n = num(v)
  if (n > 0 && n < 0.005) return '<$0.01'
  return '$' + n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

/** A compact count: 842, 12.4k, 8.2M, 1.3B. */
export function formatTokens(v: unknown): string {
  const n = num(v)
  const divs = [1e3, 1e6, 1e9]
  const marks = ['k', 'M', 'B']
  if (Math.abs(n) < 1e3) return String(Math.round(n))
  let i = divs.length - 1
  while (i > 0 && Math.abs(n) < (divs[i] as number)) i--
  let text = (n / (divs[i] as number)).toFixed(1)
  if (Math.abs(Number(text)) >= 1000 && i < divs.length - 1) {
    i++
    text = (n / (divs[i] as number)).toFixed(1)
  }
  return text + marks[i]
}

const two = (n: number) => String(n).padStart(2, '0')
const dayKey = (d: Date) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`

/** "Today", "Yesterday", else "Thu, Dec 17". */
export function formatDay(d: Date, now: Date = new Date()): string {
  const yesterday = new Date(now)
  yesterday.setDate(yesterday.getDate() - 1)
  if (dayKey(d) === dayKey(now)) return 'Today'
  if (dayKey(d) === dayKey(yesterday)) return 'Yesterday'
  return d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })
}

/** "1 session", "2 sessions": `many` defaults to `one` plus "s". */
export function plural(n: number, one: string, many: string = one + 's'): string {
  return `${n} ${n === 1 ? one : many}`
}
