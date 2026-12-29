import { Badge } from '@ink/react'

export type ProjectNameProps = { name: string; mark?: string | null }

/** A project's name, then its mark when it has one. */
export function ProjectName({ name, mark }: ProjectNameProps) {
  return (
    <>
      {name}
      {mark ? <> <Badge tone="accent">{mark}</Badge></> : null}
    </>
  )
}
