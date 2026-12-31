import { useEffect, useState } from 'react'
import { Banner, Card, Markdown, Mono, PageHeader, Stack } from '@ink/react'
import { api, PHONE_RO } from '../../api'
import { ManageBar } from './ManageBar'
import { Back } from './shared'
import { SkillEditor } from './SkillEditor'
import type { Managed, RoutinesAnswer, SkillFull } from './types'

/** Who runs a skill: "No routine uses it." or "Used by a, b and c.", each name a link. */
function UsedBy({ by }: { by: string[] }) {
  if (!by.length) return <> No routine uses it.</>
  return (
    <>
      {' Used by '}
      {by.map((n, i) => (
        <span key={n}>
          {i > 0 && (i === by.length - 1 ? ' and ' : ', ')}
          <a href={'#/reviews/routines/routine/' + encodeURIComponent(n)}><Mono>{n}</Mono></a>
        </span>
      ))}
      .
    </>
  )
}

/** One review skill: its text, the Edit and Delete row, and the routines that run it. */
export function SkillDetail({ name }: { name: string }) {
  const [k, setK] = useState<SkillFull | null>(null)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<Managed | null>(null)
  const [by, setBy] = useState<string[] | null>(null)

  useEffect(() => {
    let current = true
    api<SkillFull>('api/skill?name=' + encodeURIComponent(name)).then(x => {
      if (!current) return
      setK(x)
      api<RoutinesAnswer>('api/routines').then(d => {
        if (current) setBy(d.routines.filter(r => r.skills === 'all' || r.skills.indexOf(name) >= 0).map(r => r.name))
      }).catch(() => {})
    }).catch((e: Error) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [name])

  const lead = k && (
    <>
      {k.source === 'store'
        ? <>Installed from the store. <a href={'#/store/skill/' + encodeURIComponent(name)}>Open it in the Store</a>.</>
        : k.source === 'project' ? 'The project’s own, in its .claude/foundry folder.' : 'Yours, kept in the plugin’s data folder.'}
      {by && <UsedBy by={by} />}
    </>
  )

  return (
    <Stack gap={5}>
      <Back />
      <PageHeader title={<Mono>{name}</Mono>} subtitle={lead || undefined} />
      {error && <Banner tone="bad">{error}</Banner>}
      {k && editing && <SkillEditor name={name} m={editing} />}
      {k && !editing && (
        <Card>
          <Stack gap={4}>
            <Markdown text={k.text} />
            {!PHONE_RO && <ManageBar kind="skill" name={name} onEdit={setEditing} />}
          </Stack>
        </Card>
      )}
    </Stack>
  )
}
