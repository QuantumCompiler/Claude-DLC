import { useState } from 'react'
import { Badge, Banner, Button, Card, EmptyState, Mono, Select, Stack } from '@ink/react'
import { api, apiPost, PHONE_RO } from '../../api'
import { go } from '../../router'
import { DIM, RULE } from './shared'
import type { RoutinesAnswer, SearchHit } from './types'

interface Msg { tone: 'ok' | 'bad'; text: string }

/** The routines: the default one, a way to make a new one, and a row for each. */
export function RoutinesCard({ data, hits, setData }: {
  data: RoutinesAnswer
  hits: Record<string, SearchHit> | null
  setData: (d: RoutinesAnswer) => void
}) {
  const [msg, setMsg] = useState<Msg | null>(null)
  const def = data.default_routine
  const options = data.routines.map(r => ({ value: r.name, label: 'Default: ' + r.name }))
  if (!data.routines.some(r => r.name === def)) options.unshift({ value: def, label: 'Default: ' + def + ' (missing)' })
  const shown = data.routines.filter(r => !hits || hits['routine:' + r.name])

  // Saves the default and reads the routines again; the select shows what was saved.
  const choose = (v: string) => {
    apiPost('api/settings', { set: { routine: v }, reset: [] })
      .then(() => api<RoutinesAnswer>('api/routines'))
      .then(d => { setData(d); setMsg({ tone: 'ok', text: 'New reviews now start with ' + v + '.' }) })
      .catch((e: Error) => setMsg({ tone: 'bad', text: 'Not saved: ' + e.message }))
  }

  return (
    <Card title="Review routines" aside={PHONE_RO ? undefined :
      <Stack row gap={2} align="center" wrap style={{ justifyContent: 'flex-end' }}>
        <Select aria-label="Default review routine" title="The default review routine: what a bare /foundry:run self and New Review start with" value={def} options={options}
          onChange={e => choose(e.target.value)} />
        <Button variant="primary" onClick={() => go('#/reviews/routines/new')}>New routine</Button>
      </Stack>
    }>
      <Stack gap={3}>
        {msg && <Banner tone={msg.tone}>{msg.text}</Banner>}
        {!data.routines.length && <EmptyState title={PHONE_RO ? 'No routine yet.' : 'No routine yet. Install one from the Store, or make one with New routine.'} />}
        {data.routines.length > 0 && !shown.length && <EmptyState title="No routine matches." />}
        {shown.map(r => (
          <a key={r.name} href={'#/reviews/routines/routine/' + encodeURIComponent(r.name)}
            style={{ ...RULE, display: 'flex', alignItems: 'center', gap: 'var(--ink-space-3)', paddingTop: 'var(--ink-space-3)', color: 'inherit', textDecoration: 'none' }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontWeight: 'var(--ink-weight-strong)' }}>
                <Mono>{r.name}</Mono>
                {r.title && r.title !== r.name && <span style={{ ...DIM, fontWeight: 'normal' }}>{' ' + r.title}</span>}
              </div>
              <div style={DIM}>
                {r.skills === 'all'
                  ? 'every installed skill'
                  : <>{r.skills.length + ' skill' + (r.skills.length === 1 ? '' : 's') + ': '}<Mono>{r.skills.join(', ')}</Mono></>}
                {' · ' + (r.hunter ? 'hunter picks' : 'all run') + ' · from ' + r.min_level}
              </div>
            </div>
            <Stack row gap={2} align="center">
              {r.name === def && <Badge tone="ok">default</Badge>}
              <Badge>{r.source === 'local' ? 'yours' : r.source === 'project' ? 'project' : 'store'}</Badge>
            </Stack>
          </a>
        ))}
      </Stack>
    </Card>
  )
}
