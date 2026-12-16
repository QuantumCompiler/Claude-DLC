import { useEffect, useState } from 'react'
import { Banner, Button, Card, Mono, Stack } from '@ink/react'
import { api, apiPost } from '../../api'
import { go } from '../../router'
import { FileSection } from './FileSection'
import { StoreAt } from './meta'
import { DIM, Status, type Msg } from './parts'
import type { MissingAnswer } from './types'

/** The skills the default routine names but aren't installed, read and installed in one step. */
export function StoreMissing() {
  const [d, setD] = useState<MissingAnswer | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<Msg | null>(null)

  useEffect(() => {
    let current = true
    api<MissingAnswer>('api/store/missing').then(x => { if (current) setD(x) }).catch((e: Error) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [])

  const install = () => {
    if (!d) return
    const names = d.plan.map(p => p.name)
    setBusy(true); setMsg({ text: 'Installing…', tone: 'work' })
    apiPost('api/store/install-skills', { names, commit: d.commit })
      .then(() => { sessionStorage.setItem('cr-flash', 'Installed ' + names.join(', ') + '.'); go('#/reviews/routines') })
      .catch((e: Error) => { setBusy(false); setMsg({ text: e.message, tone: 'bad' }) })
  }

  const n = d ? d.plan.length : 0
  return (
    <Stack gap={5}>
      <div><a href="#/store">← Store</a></div>
      <h1>Install the missing skills</h1>
      <Card>
        {error ? <Banner tone="bad">{error}</Banner>
          : !d ? <span style={DIM}>Reading them from the store…</span>
          : !n ? <span style={DIM}>Nothing is missing: {d.routine ? <Mono>{d.routine}</Mono> : 'the default routine'} has every skill it names.</span>
          : <span style={DIM}>{d.why + ' Read what will be installed: ' + n + ' file' + (n === 1 ? '' : 's') + ', from '}<StoreAt commit={d.commit} />, each checked against its <Mono>sha256</Mono>.</span>}
      </Card>
      {d && n > 0 && (
        <>
          <FileSection title="What installing writes" plan={d.plan} />
          <Stack gap={2}>
            <div>
              <Button variant="primary" disabled={busy} busy={busy} onClick={install}>
                {'I’ve read them: install ' + n + ' skill' + (n === 1 ? '' : 's')}
              </Button>
            </div>
            <Status msg={msg} />
          </Stack>
        </>
      )}
    </Stack>
  )
}
