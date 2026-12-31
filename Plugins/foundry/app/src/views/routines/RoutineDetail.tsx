import { useEffect, useState, type ReactNode } from 'react'
import { Banner, Card, Mono, PageHeader, Stack } from '@ink/react'
import { api, PHONE_RO } from '../../api'
import { shortPath } from '../../lib'
import { ManageBar } from './ManageBar'
import { ReviewRow } from './ReviewRow'
import { RoutineForm } from './RoutineForm'
import { Back, DIM } from './shared'
import type { ListedReviews, Managed, RoutineFull, RunListed } from './types'

function Pair({ k, children }: { k: string; children: ReactNode }) {
  return (
    <>
      <div style={{ ...DIM, fontWeight: 'var(--ink-weight-strong)' }}>{k}</div>
      <div style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{children}</div>
    </>
  )
}

/** One routine: what it runs and how, the Edit and Delete row, and its recent reviews. */
export function RoutineDetail({ name }: { name: string }) {
  const [r, setR] = useState<RoutineFull | null>(null)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<Managed | null>(null)
  const [used, setUsed] = useState<RunListed[]>([])

  useEffect(() => {
    let current = true
    api<RoutineFull>('api/routine?name=' + encodeURIComponent(name)).then(x => {
      if (!current) return
      setR(x)
      return api<ListedReviews>('api/reviews').then(d => {
        if (current) setUsed(d.running.concat(d.reviews).filter(v => v.inputs.routine === name).slice(0, 5))
      })
    }).catch((e: Error) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [name])

  const titled = !!r && !!r.title && r.title !== name
  const stored = !!r && r.source === 'store'
  const mine = !!r && r.source === 'project'
  const lead = r && (titled || stored || mine) ? (
    <>
      {titled && <span style={{ display: 'block' }}>{r.title}</span>}
      {mine && <span style={{ display: 'block' }}>The project’s own, in its .claude/foundry folder.</span>}
      {stored && <span style={{ display: 'block' }}>Installed from the store. <a href={'#/store/routine/' + encodeURIComponent(name)}>Open it in the Store</a></span>}
    </>
  ) : undefined

  return (
    <Stack gap={5}>
      <Back />
      <PageHeader title={<Mono>{name}</Mono>} subtitle={lead} />
      {error && <Banner tone="bad">{error}</Banner>}
      {r && editing && <RoutineForm name={name} r={r} m={editing} />}
      {r && !editing && (
        <Card>
          <Stack gap={4}>
            <div style={{ display: 'grid', gridTemplateColumns: 'max-content 1fr', columnGap: 'var(--ink-space-5)', rowGap: 'var(--ink-space-3)' }}>
              <Pair k="Skills">{r.skills === 'all' ? 'every installed review skill, in name order' : 'the ones listed below, in this order'}</Pair>
              <Pair k="Who picks">{r.hunter ? 'the hunter picks the skills that fit each change' : 'every skill below always runs'}</Pair>
              <Pair k="Reports from">{r.min_level}</Pair>
              {r.notes && <Pair k="Notes">{r.notes}</Pair>}
              {r.attach_items && r.attach_items.length > 0 && (
                <Pair k="Attached">
                  <Stack gap={1}>
                    {r.attach_items.map(a => (
                      <div key={a.path}>
                        <Mono>{shortPath(a.path)}</Mono>
                        {!a.exists && <span style={DIM}> · no longer there; reviews leave it out</span>}
                      </div>
                    ))}
                  </Stack>
                </Pair>
              )}
              <Pair k="Runs">
                <Stack row gap={3} wrap>
                  {(r.pool || []).map((n, i) => (
                    <a key={n} href={'#/reviews/routines/skill/' + encodeURIComponent(n)}>
                      {r.skills === 'all' ? '' : (i + 1) + '. '}<Mono>{n}</Mono>
                    </a>
                  ))}
                </Stack>
              </Pair>
              <Pair k="File"><Mono>{r.path}</Mono></Pair>
            </div>
            {!PHONE_RO && <ManageBar kind="routine" name={name} onEdit={setEditing} />}
          </Stack>
        </Card>
      )}
      {used.length > 0 && (
        <Card flush title={<div style={{ padding: 'var(--ink-space-4) var(--ink-space-4) 0' }}>Recent reviews with this routine</div>}>
          {used.map(x => <ReviewRow key={x.run_id} r={x} showRepo />)}
        </Card>
      )}
    </Stack>
  )
}
