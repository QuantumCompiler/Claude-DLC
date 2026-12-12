// `/counsel-review` arguments: what the person typed, read into inputs. Pure: no `$`.

export type Mode = 'self' | 'peer'
export type Output = 'session' | 'md' | 'pr'

export type Inputs = {
  mode?: Mode
  target?: string
  routine?: string
  output?: Output
  base?: string
  /** The repository to review, when not the conversation's own (a folder; quoted when it has spaces). */
  repo?: string
  /** Peer mode with no local copy: review a clone of the PR/MR link's repository. */
  clone?: true
  /** Peer mode with no local copy: review only the PR/MR's diff, fetched from the forge. */
  diffOnly?: true
  /** `/counsel-review routines …` hands the rest to the routines skill. */
  routines?: string
  /** `/counsel-review pane` opens the latest review of this repository. */
  pane?: true
  /** `/counsel-review setup` opens the setup pane. */
  setup?: true
  /** `/counsel-review settings` opens the settings pane. */
  settings?: true
  /** `/counsel-review create [what]` opens the creator's side chat. */
  create?: string
  errors: string[]
}

const OUTPUTS: Record<string, Output> = {
  session: 'session', chat: 'session', md: 'md', markdown: 'md', file: 'md', pr: 'pr', mr: 'pr',
}

const TARGET = /^([#!]?\d+|https?:\/\/\S+)$/

export function parseArgs(text: string): Inputs {
  const out: Inputs = { errors: [] }
  // Words, with "double quoted" ones kept whole (a folder with spaces in it).
  const words = (text.trim().match(/"[^"]*"|\S+/g) ?? []).map(w => (w.length > 1 && w.startsWith('"') && w.endsWith('"') ? w.slice(1, -1) : w))
  if (words[0] === 'routines') {
    out.routines = words.slice(1).join(' ')
    return out
  }
  if (words[0] === 'setup') {
    out.setup = true
    return out
  }
  if (words[0] === 'create') {
    out.create = words.slice(1).join(' ')
    return out
  }
  if (words[0] === 'settings') {
    out.settings = true
    return out
  }
  if (words[0] === 'pane') {
    out.pane = true
    return out
  }
  const positional: string[] = []
  for (let i = 0; i < words.length; i++) {
    const w = words[i] as string
    if (w === '--clone') {
      out.clone = true
      continue
    }
    if (w === '--diff-only') {
      out.diffOnly = true
      continue
    }
    if (w.startsWith('--')) {
      const eq = w.indexOf('=')
      const flag = eq === -1 ? w.slice(2) : w.slice(2, eq)
      let value = eq === -1 ? words[i + 1] : w.slice(eq + 1)
      if (eq === -1) i++
      if (value === undefined || value === '' || value.startsWith('--')) {
        out.errors.push(`--${flag} needs a value`)
        continue
      }
      if (flag === 'routine') out.routine = value
      else if (flag === 'base') out.base = value
      else if (flag === 'repo') out.repo = value
      else if (flag === 'output') {
        const o = OUTPUTS[value.toLowerCase()]
        if (o === undefined) out.errors.push(`--output must be session, md or pr, not ${value}`)
        else out.output = o
      } else if (flag === 'mode') positional.unshift(value)
      else if (flag === 'target') positional.push(value)
      else out.errors.push(`unknown option --${flag}`)
      continue
    }
    positional.push(w)
  }
  for (const p of positional) {
    const low = p.toLowerCase()
    if ((low === 'self' || low === 'peer') && out.mode === undefined) out.mode = low
    else if (TARGET.test(p) && out.target === undefined) {
      out.target = p
      out.mode ??= 'peer'
    } else out.errors.push(`don't know what "${p}" means here`)
  }
  if (out.mode === 'self' && out.target !== undefined) out.errors.push('self mode reviews your branch; a PR/MR number needs peer mode')
  if (out.clone === true && out.repo !== undefined) out.errors.push('--clone is for reviewing without a local copy; leave out --repo')
  if (out.clone === true && out.mode !== 'peer') out.errors.push('--clone needs a PR/MR link (peer mode)')
  if (out.diffOnly === true && (out.mode !== 'peer' || out.repo !== undefined || out.clone === true)) out.errors.push('--diff-only is for a PR/MR link with no local copy; leave out --repo and --clone')
  return out
}

/** The arguments of `/counsel-review:review` for resolved inputs. */
export function toReviewArgs(i: Inputs): string {
  const parts: string[] = [i.mode ?? 'self']
  if (i.target !== undefined) parts.push(i.target)
  if (i.routine !== undefined) parts.push('--routine', i.routine)
  if (i.output !== undefined) parts.push('--output', i.output)
  if (i.base !== undefined) parts.push('--base', i.base)
  if (i.repo !== undefined) parts.push('--repo', /[\s"]/.test(i.repo) ? `"${i.repo.replace(/"/g, '')}"` : i.repo)
  if (i.clone === true) parts.push('--clone')
  if (i.diffOnly === true) parts.push('--diff-only')
  return parts.join(' ')
}
