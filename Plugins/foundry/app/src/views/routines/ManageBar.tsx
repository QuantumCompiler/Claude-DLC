import { useEffect, useState } from 'react'
import { Banner, Button, Mono, Stack } from '@ink/react'
import { api, apiPost } from '../../api'
import { shortPath } from '../../lib'
import { go } from '../../router'
import { DIM } from './shared'
import type { Managed } from './types'

const MANAGE_NOTE: Record<string, string> = {
  local: 'Yours, in the plugin’s data folder.',
  project: 'The project’s own, in its .claude/foundry folder: change the file there.',
  store: 'Installed from the store. Your edits mark it as edited in the Store, which then asks before an update replaces them.',
}

function Names({ list }: { list: string[] }) {
  return <>{list.map((n, i) => <span key={n}>{i > 0 && ', '}<Mono>{n}</Mono></span>)}</>
}

/** The Edit and Delete row of a routine's or a skill's page. `onEdit(m)` opens the editor. */
export function ManageBar({ kind, name, onEdit }: { kind: 'skill' | 'routine'; name: string; onEdit: (m: Managed) => void }) {
  const [m, setM] = useState<Managed | null>(null)
  const [loadError, setLoadError] = useState('')
  const [asking, setAsking] = useState(false)
  const [failed, setFailed] = useState('')
  const [busy, setBusy] = useState(false)
  const [again, setAgain] = useState(0)

  useEffect(() => {
    setM(null); setLoadError('')
    api<Managed>('api/manage?kind=' + kind + '&name=' + encodeURIComponent(name))
      .then(setM).catch((e: Error) => setLoadError(e.message))
  }, [kind, name, again])

  if (loadError) return <Banner tone="bad">{loadError}</Banner>
  if (!m) return <span style={DIM}>Loading…</span>

  const reset = () => { setAsking(false); setFailed(''); setBusy(false); setAgain(n => n + 1) }
  const remove = () => {
    setBusy(true)
    apiPost<{ how: string; trash?: string }>('api/manage/delete', { kind, name, sha: m.sha }).then(d => {
      sessionStorage.setItem('cr-flash', name + ': ' + d.how + (d.trash ? ' (' + shortPath(d.trash) + ')' : '') + '.')
      go('#/reviews/routines')
    }).catch((e: Error) => { setBusy(false); setFailed(e.message) })
  }
  const users = m.used_by || []

  return (
    <Stack gap={2}>
      <span style={DIM}>{MANAGE_NOTE[m.source]}</span>
      <Stack row gap={2} align="center" wrap>
        {failed ? <Button onClick={reset}>Cancel</Button> : asking ? (
          <>
            <span>
              Delete <Mono>{name}</Mono>?{' '}
              {users.length
                ? <>It’s taken out of <Names list={users} /> (the {users.length === 1 ? 'routine that uses' : 'routines that use'} it), and this </>
                : 'This '}
              {m.delete_means}.
            </span>
            <Button variant="danger" disabled={busy} busy={busy} onClick={remove}>Yes, delete</Button>
            <Button onClick={reset}>Cancel</Button>
          </>
        ) : m.source === 'project' ? null : (
          <>
            <Button variant="primary" onClick={() => onEdit(m)}>Edit</Button>
            <Button onClick={() => setAsking(true)}>Delete</Button>
          </>
        )}
      </Stack>
      {failed && <Banner tone="bad">{failed}</Banner>}
    </Stack>
  )
}
