import { Badge } from './Badge'
import s from './ProjectName.module.css'

export type ProjectNameProps = { name: string; mark?: string | null }

/** A project's name and, when it has one, its mark in words ("Autonomous"). Inline text: it takes the size and weight
 *  of the table cell, heading or list row it sits in. The space before the badge is real text, so a screen reader reads
 *  the name and the mark as separate words. */
export function ProjectName({ name, mark }: ProjectNameProps) {
  return (
    <span className={s.project}>
      {name}
      {mark ? <>{' '}<Badge tone="accent">{mark}</Badge></> : null}
    </span>
  )
}
