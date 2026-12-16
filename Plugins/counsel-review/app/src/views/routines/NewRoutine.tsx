import { useState } from 'react'
import { PageHeader, Stack } from '@ink/react'
import { Back } from './shared'
import { RoutineForm } from './RoutineForm'

/** A new routine: the same form as editing one, empty, with the skills picked in the list ticked. */
export function NewRoutine() {
  const [start] = useState<string[]>(() => {
    let s: string[] = []
    try { s = JSON.parse(sessionStorage.getItem('cr-new-routine') || '[]') } catch { /* an unreadable list starts empty */ }
    sessionStorage.removeItem('cr-new-routine')
    return Array.isArray(s) ? s : []
  })
  return (
    <Stack gap={5}>
      <Back />
      <PageHeader title="New routine"
        subtitle="A routine is the review skills a review runs, and how. Pick them here; to make a new skill, use New skill under Review skills." />
      <RoutineForm name="" r={{ skills: start, hunter: true, min_level: 'low', notes: '' }} m={null} />
    </Stack>
  )
}
