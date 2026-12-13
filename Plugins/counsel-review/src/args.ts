// `/counsel-review` arguments: what the person typed, read into inputs. Pure: no `$`.

export type Mode = 'self' | 'peer'

export type Inputs = {
  mode?: Mode
  target?: string
  routine?: string
  base?: string
  /** The repository to review, when not the conversation's own (a folder; quoted when it has spaces). */
  repo?: string
  /** Extra folders and files the reviewers read as context (`--context <path>`, repeatable; quoted with spaces). */
  context?: string[]
  /** Run again: the review this one starts from. */
  from?: string
  /** The skills to run, picked by hand, in place of the routine's. */
  skills?: string[]
  /** Run again: give the reviewers the earlier review's findings, your calls and its posts. */
  carry?: true
  /** Other people's PR/MR comments: read them as context, or also judge each one. */
  others?: 'read' | 'judge'
  /** Peer mode with no local copy: review a clone of the PR/MR link's repository. */
  clone?: true
  /** With --clone: keep the clone after the review instead of deleting it. */
  keepClone?: true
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
  /** `/counsel-review store` opens the Store view. */
  store?: true
  /** `/counsel-review create [what]` opens the creator's side chat. */
  create?: string
  errors: string[]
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
  if (words[0] === 'store') {
    out.store = true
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
    if (w === '--keep-clone') {
      out.keepClone = true
      continue
    }
    if (w === '--diff-only') {
      out.diffOnly = true
      continue
    }
    if (w === '--carry') {
      out.carry = true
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
      else if (flag === 'context') (out.context ??= []).push(value)
      else if (flag === 'from') {
        if (/^\d{8}-\d{6}-[0-9a-f]{4}$/.test(value)) out.from = value
        else out.errors.push(`--from needs a review id, like 20261212-144747-5e1d`)
      } else if (flag === 'skills') out.skills = value.split(',').map(x => x.trim()).filter(x => x !== '')
      else if (flag === 'others') {
        if (value === 'read' || value === 'judge') out.others = value
        else out.errors.push('--others is read or judge')
      }
      else if (flag === 'output') continue // gone: every review opens in the app, where you post, save or export it
      else if (flag === 'mode') positional.unshift(value)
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
  if (out.keepClone === true && out.clone !== true) out.errors.push('--keep-clone goes with --clone')
  if (out.carry === true && out.from === undefined) out.errors.push('--carry needs --from: the review to carry over')
  if (out.diffOnly === true && (out.mode !== 'peer' || out.repo !== undefined || out.clone === true)) out.errors.push('--diff-only is for a PR/MR link with no local copy; leave out --repo and --clone')
  return out
}

/** The arguments of `/counsel-review:review` for resolved inputs. */
export function toReviewArgs(i: Inputs): string {
  const parts: string[] = [i.mode ?? 'self']
  if (i.target !== undefined) parts.push(i.target)
  if (i.routine !== undefined) parts.push('--routine', i.routine)
  if (i.base !== undefined) parts.push('--base', i.base)
  if (i.repo !== undefined) parts.push('--repo', quoted(i.repo))
  if (i.clone === true) parts.push('--clone')
  if (i.clone === true && i.keepClone === true) parts.push('--keep-clone')
  if (i.diffOnly === true) parts.push('--diff-only')
  for (const c of i.context ?? []) parts.push('--context', quoted(c))
  if (i.skills !== undefined && i.skills.length > 0) parts.push('--skills', i.skills.join(','))
  if (i.from !== undefined) parts.push('--from', i.from)
  if (i.carry === true) parts.push('--carry')
  if (i.others !== undefined) parts.push('--others', i.others)
  return parts.join(' ')
}

/** A path as one argument: quoted when it has spaces (a quote can't be inside one, so none is kept). */
function quoted(p: string): string {
  return /[\s"]/.test(p) ? `"${p.replace(/"/g, '')}"` : p
}
