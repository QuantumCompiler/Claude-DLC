import { Code } from '@ink/react'
import type { SnippetData } from './types'

/** Code lines with their numbers, the flagged ones (or from..to) highlighted. Nothing when there are no lines. */
export function Snippet({ sn, from, to, label = 'Code' }: { sn?: SnippetData | null; from?: number; to?: number; label?: string }) {
  if (!sn || !sn.lines || !sn.lines.length) return null
  const flagged: number[] = []
  if (from) { for (let n = from; n <= (to || from); n++) flagged.push(n) } else (sn.flagged || []).forEach(n => flagged.push(n))
  return <Code lines={sn.lines} start={sn.start} flagged={flagged} label={label} />
}
