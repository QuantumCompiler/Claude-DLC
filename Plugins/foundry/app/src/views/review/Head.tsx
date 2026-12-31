import { useState } from 'react'
import { Banner, Button, PageHeader, Stack } from '@ink/react'
import { apiPost, PHONE_RO } from '../../api'
import { go } from '../../router'
import { MetaCard } from './MetaCard'
import { RunAgainDialog } from './next'
import { ERR } from './shared'
import type { Review } from './types'

/** The title, Run again and Delete (with its confirmation), and the review's metadata. */
export function Head({ r, confirming, setConfirming, onReload }: {
  r: Review
  confirming: boolean
  setConfirming: (on: boolean) => void
  onReload: () => void
}) {
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [again, setAgain] = useState(false)
  const remove = () => {
    setBusy(true)
    apiPost('api/review/delete', { id: r.run_id }).then(() => go('#/reviews'))
      .catch((e: Error) => { setMsg('Not deleted: ' + e.message); setBusy(false) })
  }
  const actions = PHONE_RO || r.status === 'running' ? undefined : (
    <Stack row gap={2} align="center" wrap>
      {/* A finished review's one primary button is Generate report, in the finish card. */}
      <Button variant={r.status === 'done' ? 'secondary' : 'primary'} onClick={() => setAgain(true)}>Run again…</Button>
      {!confirming
        ? <Button onClick={() => { setMsg(''); setConfirming(true) }}>Delete</Button>
        : (
          <>
            <Button variant="danger" disabled={busy} onClick={remove}>Delete for good</Button>
            <Button onClick={() => setConfirming(false)}>Keep it</Button>
          </>
        )}
    </Stack>
  )
  return (
    <Stack gap={3}>
      <PageHeader title={r.what.title} subtitle={r.what.subtitle} actions={actions} />
      {msg && <span style={ERR}>{msg}</span>}
      <MetaCard r={r} onReload={onReload} />
      {confirming && <Banner>Deleting removes this review’s findings, plan and report from this machine. It cannot be undone.</Banner>}
      {!PHONE_RO && <RunAgainDialog r={r} open={again} onClose={() => setAgain(false)} />}
    </Stack>
  )
}
