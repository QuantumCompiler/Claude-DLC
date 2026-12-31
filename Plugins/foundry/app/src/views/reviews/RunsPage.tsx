import { useEffect, useState } from 'react'
import { Badge, Banner, Card, PageHeader, Stack } from '@ink/react'
import { api, apiPost, PHONE_RO } from '../../api'
import { took, usePoll, when } from '../../lib'
import { go } from '../../router'
import { CHECK, DIM } from '../routines/shared'
import { RunRow } from './RunRow'
import { DELETE_WARNING, PickHead, SelectBar, type DoneMsg } from './SelectBar'
import type { ReviewsData } from './types'

/** Every run of one branch or PR/MR, newest first: open one, or select several and delete them. */
export function RunsPage({ groupKey }: { groupKey: string }) {
  const [data, setData] = useState<ReviewsData | null>(null)
  const [error, setError] = useState('')
  const [pick, setPick] = useState<Record<string, true>>({})
  const [confirming, setConfirming] = useState(false)
  const [msg, setMsg] = useState<DoneMsg | null>(null)

  const load = () => {
    api<ReviewsData>('api/reviews').then(d => { setData(d); setError('') }).catch((e: Error) => setError(e.message))
  }
  usePoll(load, 3000)

  const runs = data ? data.running.concat(data.reviews).filter(r => r.group === groupKey).sort((x, y) => (y.started_at || 0) - (x.started_at || 0)) : []
  const none = data !== null && runs.length === 0
  useEffect(() => { if (none) go('#/reviews') }, [none])

  // A running one can't be selected.
  const ids = runs.filter(x => x.status !== 'running').map(x => x.run_id)
  const idList = ids.join('\n')
  useEffect(() => {
    setPick(p => {
      const kept = Object.keys(p).filter(id => ids.includes(id))
      return kept.length === Object.keys(p).length ? p : Object.fromEntries(kept.map(k => [k, true as const]))
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idList])
  const picked = ids.filter(id => pick[id])
  const num: Record<string, number> = {}
  runs.forEach((x, i) => { num[x.run_id] = runs.length - i })

  const names = picked.map(id => 'Run ' + num[id])
  const them = picked.length === 1 ? names[0] : picked.length + ' runs'
  const remove = () => {
    setMsg({ text: 'Deleting…', tone: 'info' })
    apiPost('api/review/delete-many', { ids: picked }).then(() => {
      setPick({}); setConfirming(false)
      setMsg({ text: 'Deleted ' + (picked.length === 1 ? names[0] : names.join(', ')) + '.', tone: 'ok' })
      load()
    }).catch((e: Error) => { setConfirming(false); setMsg({ text: 'Nothing deleted: ' + e.message, tone: 'bad' }) })
  }
  const toggle = (id: string, on: boolean) => {
    setPick(p => {
      const next = { ...p }
      if (on) next[id] = true; else delete next[id]
      return next
    })
    setConfirming(false)
  }

  const r = runs[0]
  const peer = !!r && r.inputs.mode === 'peer'
  return (
    <Stack gap={4}>
      <div><a href="#/reviews">← Reviews</a></div>
      {error && <Banner tone="bad">{'Could not read the reviews: ' + error}</Banner>}
      {r && (
        <>
          <PageHeader title={r.what.title + (peer && r.what.subtitle ? ' ' + r.what.subtitle : '')}
            subtitle={[r.repo, runs.length + (runs.length === 1 ? ' run' : ' runs'), 'latest ' + when(r.started_at)].join(' · ')} />
          {msg && (msg.tone === 'info' ? <span style={DIM}>{msg.text}</span> : <Banner tone={msg.tone}>{msg.text}</Banner>)}
          <Card flush>
            {!PHONE_RO && ids.length > 0 && (
              <PickHead label="Select every run" all={picked.length === ids.length} some={picked.length > 0}
                onToggle={on => { setPick(on ? Object.fromEntries(ids.map(id => [id, true as const])) : {}); setConfirming(false) }}>
                {picked.length ? picked.length + ' of ' + runs.length + ' runs selected' : runs.length + ' runs · select some to act on them'}
              </PickHead>
            )}
            {picked.length > 0 && (
              <SelectBar confirming={confirming}
                confirmText={'Delete ' + them + '? ' + DELETE_WARNING + (picked.length === runs.length ? ' That is every run, so this review goes from the list.' : '')}
                openLabel={picked.length === 1 ? 'Open it' : undefined} onOpen={() => go('#/reviews/' + picked[0])}
                deleteLabel={'Delete ' + them}
                onAsk={() => setConfirming(true)} onCancel={() => setConfirming(false)} onConfirm={remove}
                onClear={() => setPick({})} />
            )}
            {runs.map((x, i) => {
              const bits = [when(x.started_at), 'routine ' + x.inputs.routine]
              if (took(x)) bits.push(took(x))
              return (
                <RunRow key={x.run_id} r={x} href={'#/reviews/' + x.run_id} title={'Run ' + (runs.length - i)}
                  subtitle={peer ? undefined : x.what.subtitle} bits={bits}
                  lead={PHONE_RO ? undefined : <input type="checkbox" style={CHECK} aria-label={'Select run ' + (runs.length - i)} checked={!!pick[x.run_id]}
                    disabled={x.status === 'running'} title={x.status === 'running' ? 'Still running' : undefined}
                    onChange={e => toggle(x.run_id, e.target.checked)} />}
                  chips={i === 0 && <Badge tone="info">latest</Badge>} />
              )
            })}
          </Card>
        </>
      )}
    </Stack>
  )
}
