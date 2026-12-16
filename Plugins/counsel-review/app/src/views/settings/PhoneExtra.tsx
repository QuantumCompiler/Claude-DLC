import { useEffect, useState, useSyncExternalStore } from 'react'
import { Button, Mono, Panel, QrCode, Stack } from '@ink/react'
import { api, PHONE } from '../../api'
import type { PhoneCard } from './types'

type Qr = { url: string; rows: string[]; until: number } | { loading: true } | { error: string }

// The QR code is kept between redraws of Settings, so typing elsewhere doesn't make new ones.
let kept: Qr | null = null
const listeners = new Set<() => void>()
const keep = (q: Qr) => { kept = q; listeners.forEach(l => l()) }
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l) } }

function fresh() {
  keep({ loading: true })
  api<{ url: string; rows: string[]; seconds: number }>('/api/phone/qr')
    .then(r => keep({ url: r.url, rows: r.rows, until: Date.now() + r.seconds * 1000 }))
    .catch((e: Error) => keep({ error: e.message }))
}

const dim = { color: 'var(--ink-text-dim)' }

/** The QR code that opens Counsel Review on a phone, signed in: its link works once, for ten minutes. */
function PhoneQr() {
  const qr = useSyncExternalStore(subscribe, () => kept)
  const [, redraw] = useState(0)
  useEffect(() => { if (!kept) fresh() }, [])
  const rows = qr && 'rows' in qr ? qr : null
  const live = !!rows && Date.now() < rows.until
  // Redrawn as spent when its time runs out.
  useEffect(() => {
    if (!rows || !live) return
    const id = setTimeout(() => redraw(n => n + 1), rows.until - Date.now() + 50)
    return () => clearTimeout(id)
  }, [rows, live])
  const note = qr && 'error' in qr ? 'Could not make a QR code: ' + qr.error
    : live ? 'It opens Counsel Review there, signed in: no code to type. It works once, within ten minutes, on the same Wi-Fi.'
    : qr && 'loading' in qr ? 'Making a QR code…'
    : 'This QR code has run out. Show a new one.'
  return (
    <Panel>
      <Stack row gap={4} wrap align="center">
        <div style={{ width: 'calc(var(--ink-space-8) * 5)', maxWidth: '100%', opacity: live ? undefined : 0.25 }}>
          {rows && <QrCode rows={rows.rows} label="QR code that opens Counsel Review on your phone" />}
        </div>
        <Stack gap={2} style={{ flex: '1 1 calc(var(--ink-space-8) * 6)' }}>
          <strong>Or scan this with your phone’s camera</strong>
          <span style={dim}>{note}</span>
          <div><Button size="s" onClick={fresh}>New QR code</Button></div>
        </Stack>
      </Stack>
    </Panel>
  )
}

/** The Phone group's extra: the address and the code, and (on the Mac) the QR code. */
export function PhoneExtra({ phone }: { phone?: PhoneCard | null }) {
  if (!phone) return null
  return (
    <Stack gap={2}>
      <span style={dim}>
        On the same Wi-Fi, open one of these on your phone, then type the code <Mono>{phone.code}</Mono>.
        {phone.up ? '' : ' (Starting: it opens within a few seconds while the app’s server runs.)'}
      </span>
      {phone.urls.map(u => <div key={u}><Mono>{u}</Mono></div>)}
      {!PHONE && <PhoneQr />}
    </Stack>
  )
}
