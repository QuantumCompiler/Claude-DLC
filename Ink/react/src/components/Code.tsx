import s from './Code.module.css'

/** Code as lines: with `start` each line carries its number, and the `flagged` numbers are highlighted. Give the
 *  code as `lines` or as one `text`. The text is shown, never run as HTML. */
export function Code({ text, lines, start, flagged = [], label = 'Code' }: {
  text?: string
  lines?: string[]
  /** The number of the first line; the lines are numbered when it is given. */
  start?: number
  /** The line numbers to highlight. */
  flagged?: number[]
  label?: string
}) {
  const rows = lines ?? (text ?? '').replace(/\n$/, '').split('\n')
  const first = start ?? 1
  const width = String(first + rows.length - 1).length
  return (
    <pre className={s.code} role="group" aria-label={label}>
      {rows.map((line, i) => {
        const n = first + i
        return (
          <span key={i} className={[s.line, start !== undefined && flagged.includes(n) && s.hit].filter(Boolean).join(' ')}>
            {start !== undefined && <span className={s.ln}>{String(n).padStart(width, ' ') + ' '}</span>}
            {line || ' '}
          </span>
        )
      })}
    </pre>
  )
}
