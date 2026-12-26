// What the Orchestra button shows on the iPhone, from what `orchestra.py mobile` printed. Pure: no `$`.

/** What `orchestra.py mobile` prints. */
export type MobileState = {
  phone: { on: boolean; port: number; addresses: string[] }
  runs: { running: number; last: { title: string; result: string; started: string }[] }
  cost: { usd: number; estimated_calls?: number }
  error: string | null
}

/** One line of the band: plain text, or a link (`url` is what it opens, `text` what it says). */
export type MobileLine = { kind: 'text'; text: string } | { kind: 'link'; url: string; text: string }

/** The shortest time between two reads of the summary, in milliseconds. */
export const MOBILE_READ_MS = 20_000

/** Whether the summary is read again: never read, or read 20 seconds ago or more. */
export function mobileStale(readAt: number | undefined, now: number): boolean {
  return readAt === undefined || now - readAt >= MOBILE_READ_MS || now < readAt
}

/** A dollar amount: `$1.25`; under a cent but not nothing, `<$0.01`. */
export function dollars(usd: number): string {
  if (usd > 0 && usd < 0.01) return '<$0.01'
  return `$${usd.toFixed(2)}`
}

/** How many runs are going, in words. */
export function runningText(n: number): string {
  return n === 0 ? 'Nothing is running now' : n === 1 ? '1 run is running now' : `${n} runs are running now`
}

/** The summary's wording as lines: the phone's address, the runs, the cost, and why it could not be read. */
export function mobileLines(s: MobileState | undefined, failure: string | undefined): MobileLine[] {
  if (s === undefined) {
    return [{ kind: 'text', text: failure === undefined ? 'Reading the summary…' : `Could not read the summary: ${failure}` }]
  }
  const lines: MobileLine[] = []
  if (!s.phone.on) {
    lines.push({ kind: 'text', text: 'Phone access is off. Turn on "Open on your phone" in /orchestra:create settings.' })
  } else {
    lines.push({ kind: 'text', text: 'On your phone, on the same Wi-Fi:' })
    for (const url of s.phone.addresses) lines.push({ kind: 'link', url, text: url })
    lines.push({ kind: 'text', text: 'The code is on your Mac: /orchestra:info.' })
  }
  lines.push({ kind: 'text', text: `${runningText(s.runs.running)}.` })
  for (const r of s.runs.last) lines.push({ kind: 'text', text: `${r.title}: ${r.result}` })
  lines.push({ kind: 'text', text: `Cost of recent sessions: ${dollars(s.cost.usd)}${s.cost.estimated_calls ? ' est.' : ''}` })
  const why = failure ?? s.error
  if (why !== null && why !== undefined) lines.push({ kind: 'text', text: `Could not read the summary: ${why}` })
  return lines
}
