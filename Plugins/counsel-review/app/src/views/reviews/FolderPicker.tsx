import { useEffect, useState } from 'react'
import { Badge, Banner, Button, IconButton, Mono, Panel, Stack } from '@ink/react'
import { api } from '../../api'
import { shortPath } from '../../lib'
import { DIM, RULE } from '../routines/shared'
import type { FolderListing } from './types'

/** A folder browser: open folders, and Use a git repository. `onPick(null)` closes it. */
export function FolderPicker({ start, onPick }: { start: string; onPick: (path: string | null) => void }) {
  const [at, setAt] = useState(start)
  const [d, setD] = useState<FolderListing | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let current = true
    setD(null); setError('')
    api<FolderListing>('/api/folders' + (at ? '?path=' + encodeURIComponent(at) : ''))
      .then(x => { if (current) setD(x) }).catch((e: Error) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [at])

  if (error) {
    return (
      <Stack gap={2} align="start">
        <Banner tone="bad">{error}</Banner>
        <Button onClick={() => onPick(null)}>Close</Button>
      </Stack>
    )
  }
  if (!d) return <span style={DIM}>Loading…</span>
  return (
    <Panel>
      <Stack gap={3}>
        <Stack row gap={2} align="center" wrap>
          <IconButton icon="chevron" label="Up one folder" size="s" disabled={!d.parent}
            style={{ transform: 'rotate(180deg)' }} onClick={() => d.parent && setAt(d.parent)} />
          <Mono>{shortPath(d.path)}</Mono>
          <span style={{ marginRight: 'auto' }} />
          {d.repo && <Button size="s" onClick={() => onPick(d.path)}>Use this repository</Button>}
          <Button size="s" onClick={() => onPick(null)}>Close</Button>
        </Stack>
        <div>
          {!d.folders.length && <span style={DIM}>No folders here.</span>}
          {d.folders.map(x => (
            <Stack key={x.path} row gap={3} align="center" style={{ ...RULE, padding: 'var(--ink-space-2) 0' }}>
              <Button size="s" variant="quiet" title={'Open ' + x.name} onClick={() => setAt(x.path)}><Mono>{x.name}</Mono></Button>
              {x.repo && <Badge>git</Badge>}
              {x.repo && <Button size="s" onClick={() => onPick(x.path)}>Use</Button>}
            </Stack>
          ))}
        </div>
      </Stack>
    </Panel>
  )
}
