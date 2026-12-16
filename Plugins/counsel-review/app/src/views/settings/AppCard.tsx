import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Button, Card, Mono, Stack } from '@ink/react'
import { api, apiPost } from '../../api'

interface UpdateAnswer { restarting?: boolean; updated?: boolean; from?: string; to?: string; folder?: string }

const dim = { color: 'var(--ink-text-dim)' }

/** Counsel Review itself: its version, Check for updates (install a newer one, then restart into it) and
 *  Refresh (restart from the files it runs from). Either way the page reloads once the server is back. */
export function AppCard() {
  const [version, setVersion] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [say, setSay] = useState<ReactNode>('')
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  useEffect(() => {
    let current = true
    api<{ version?: string }>('/api/ping').then(d => { if (current) setVersion(d.version || 'unknown') }).catch(() => {})
    return () => { current = false; clearTimeout(timer.current) }
  }, [])

  // Waits for the server to come back (1.2 s, then every 0.5 s, 40 tries), then reloads.
  const backThenReload = (text: string) => {
    setSay(text)
    let tries = 0
    const wait = () => {
      timer.current = setTimeout(() => {
        api('/api/ping').then(() => location.reload()).catch(() => {
          if (++tries < 40) wait()
          else {
            setBusy(false)
            setSay(<>The app didn’t come back. Run <Mono>counsel-review start</Mono> in a terminal.</>)
          }
        })
      }, tries ? 500 : 1200)
    }
    wait()
  }

  const update = () => {
    setBusy(true)
    setSay('Checking for a newer version…')
    apiPost<UpdateAnswer>('/api/app/update', {}).then(d => {
      if (d.restarting) {
        backThenReload(d.updated ? 'Updated ' + d.from + ' → ' + d.to + '. Restarting the app…' : 'Up to date (' + d.to + '). Restarting the app…')
        return
      }
      setBusy(false)
      setSay(d.folder
        ? <>Up to date: Counsel Review is read from <Mono>{d.folder}</Mono>, so its files are already the newest. Refresh picks up edits.</>
        : <>Up to date: version <Mono>{d.to}</Mono>.</>)
    }).catch((e: Error) => { setBusy(false); setSay('Not updated: ' + e.message) })
  }

  const refresh = () => {
    setBusy(true)
    apiPost('/api/app/refresh', {}).then(() => backThenReload('Restarting the app…'))
      .catch((e: Error) => { setBusy(false); setSay('Not refreshed: ' + e.message) })
  }

  return (
    <Card title="Counsel Review" data-key="app">
      <Stack gap={3}>
        <span style={dim}>{version === null ? 'Version …' : <>Version <Mono>{version}</Mono>.</>}</span>
        <span style={dim}>
          Check for updates installs a newer version, as <Mono>claude plugin update</Mono> does, and restarts the app into it. Refresh restarts the app from the files it runs from and reloads this page. A Claude Code session that is open uses a new version’s commands and skills after <Mono>/reload-plugins</Mono> or a restart.
        </span>
        <Stack row gap={2} wrap align="center">
          <Button size="s" disabled={busy} onClick={update}>Check for updates</Button>
          <Button size="s" disabled={busy} onClick={refresh}>Refresh</Button>
          <span style={dim} role="status">{say}</span>
        </Stack>
      </Stack>
    </Card>
  )
}
