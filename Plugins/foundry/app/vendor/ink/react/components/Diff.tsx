import s from './Diff.module.css'

type Kind = 'add' | 'del' | 'hunk' | 'context'

/** What a line of a unified diff is: added (`+`), removed (`-`), a hunk header (`@@`) or context. The `+++` and
 *  `---` file headers are context. */
function kindOf(line: string): Kind {
  if (/^\+(?!\+\+)/.test(line)) return 'add'
  if (/^-(?!--)/.test(line)) return 'del'
  if (/^@@/.test(line)) return 'hunk'
  return 'context'
}

/** A unified diff as lines: added, removed and hunk lines tinted, context plain. The text is shown, never run as HTML. */
export function Diff({ text, label = 'Changes' }: { text: string; label?: string }) {
  const lines = text.replace(/\n$/, '').split('\n')
  return (
    <pre className={s.diff} role="group" aria-label={label}>
      {lines.map((line, i) => {
        const k = kindOf(line)
        return <span key={i} className={[s.line, k !== 'context' && s[k]].filter(Boolean).join(' ')}>{line || ' '}</span>
      })}
    </pre>
  )
}
