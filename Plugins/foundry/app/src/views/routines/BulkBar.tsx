import { useState } from 'react'
import { Button, Mono, Panel, Select, Stack } from '@ink/react'
import { go } from '../../router'
import type { RoutineRow } from './types'

export interface BulkBody { do: 'add' | 'take-out' | 'delete'; names: string[]; routine?: string }

/** What can be done to the selected skills: add them to a routine, take them out of one, or delete them. */
export function BulkBar({ picked, routines, usedBy, onDo, onClear }: {
  picked: string[]
  routines: RoutineRow[]
  usedBy: (skill: string) => string[]
  onDo: (body: BulkBody) => void
  onClear: () => void
}) {
  const [target, setTarget] = useState('')
  const [asking, setAsking] = useState(false)
  const lists = routines.filter(r => r.skills !== 'all')
  const to = lists.some(r => r.name === target) ? target : (lists[0] || { name: '' }).name
  const them = picked.length === 1 ? picked[0] : picked.length + ' skills'

  if (asking) {
    const users: string[] = []
    picked.forEach(n => usedBy(n).forEach(r => {
      if (lists.some(x => x.name === r) && !users.includes(r)) users.push(r)
    }))
    return (
      <Panel>
        <Stack row wrap gap={3} align="center">
          <span style={{ marginRight: 'auto' }}>
            {'Delete '}{picked.length === 1 ? <Mono>{them}</Mono> : them}{'? '}
            {users.length > 0 && <>They’re taken out of {users.map((u, i) => <span key={u}>{i > 0 && ', '}<Mono>{u}</Mono></span>)} first. </>}
            Yours go to the trash folder; ones from the store are removed (install them again any time).
          </span>
          <Button size="s" onClick={() => setAsking(false)}>Cancel</Button>
          <Button size="s" variant="danger" onClick={() => onDo({ do: 'delete', names: picked })}>Yes, delete</Button>
        </Stack>
      </Panel>
    )
  }
  return (
    <Panel>
      <Stack row wrap gap={2} align="center">
        {lists.length > 0 && (
          <>
            <Select aria-label="Routine" value={to} onChange={e => setTarget(e.target.value)}
              options={lists.map(r => ({ value: r.name, label: r.name }))} />
            <Button size="s" onClick={() => onDo({ do: 'add', routine: to, names: picked })}>Add to it</Button>
            <Button size="s" onClick={() => onDo({ do: 'take-out', routine: to, names: picked })}>Take out of it</Button>
          </>
        )}
        <Button size="s" onClick={() => { sessionStorage.setItem('cr-new-routine', JSON.stringify(picked)); go('#/reviews/routines/new') }}>
          {'New routine with ' + (picked.length === 1 ? 'it' : 'them')}
        </Button>
        <span style={{ marginRight: 'auto' }} />
        <Button size="s" variant="quiet" onClick={onClear}>Clear selection</Button>
        <Button size="s" variant="danger" onClick={() => setAsking(true)}>{'Delete ' + them}</Button>
      </Stack>
    </Panel>
  )
}
