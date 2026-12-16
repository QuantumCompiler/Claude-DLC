/** Which project's reviews the app shows: its key, 'here' (the session's own) or '' (all).
 *  Framed in the Orchestra hub, the hub picks and says so in the address (`#/reviews?project=<key>`); alone, the app's
 *  own picker does, and the choice is kept. */
export const EMBEDDED = window.name === 'ink-embedded'

const inHash = (): string => {
  const m = location.hash.match(/[?&]project=([^&]*)/)
  try { return m ? decodeURIComponent(m[1]) : '' } catch { return '' }
}

export function picked(): string {
  if (EMBEDDED) return inHash()
  return localStorage.getItem('cr-project') ?? 'here'
}

export function pick(key: string): void {
  localStorage.setItem('cr-project', key)
  window.dispatchEvent(new Event('hashchange'))  // shows the view again, filtered
}

/** A hash the app goes to, keeping the hub's project. */
export function keeping(hash: string): string {
  const key = EMBEDDED ? inHash() : ''
  return key && !hash.includes('project=') ? `${hash}?project=${encodeURIComponent(key)}` : hash
}

/** An API path, asking for the picked project's reviews only. */
export function withProject(path: string): string {
  const key = picked()
  return key ? `${path}${path.includes('?') ? '&' : '?'}project=${encodeURIComponent(key)}` : path
}
