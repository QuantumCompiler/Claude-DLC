import { useEffect, useState } from 'react'
import { Badge, Banner, Button, IconButton, Mono, Panel, Stack, TextField } from '@ink/react'
import { api } from '../api'
import { shortPath } from '../lib'
import { CHECK, DIM, RULE } from '../views/routines/shared'
import type { AttachItem } from '../views/routines/types'

interface Listing {
  path: string
  parent?: string | null
  folders: { name: string; path: string }[]
  files?: { name: string; path: string; size: number }[]
}

const MAX = 20
const sizeText = (n: number) => (n < 1024 ? n + ' B' : n < 1048576 ? Math.round(n / 1024) + ' KB' : (n / 1048576).toFixed(1) + ' MB')
const TICK_HINT = 'Tick folders and files, in any folder, then attach them.'

/** Browses the folders and files of this computer; what is ticked is attached on request. */
function Picker({ start, taken, onAttach, onAttachSelected }: {
  start: string
  taken: string[]
  onAttach: (path: string, kind: string) => void
  onAttachSelected: (sel: Record<string, string>) => void
}) {
  const [at, setAt] = useState(start)
  const [d, setD] = useState<Listing | null>(null)
  const [error, setError] = useState('')
  const [sel, setSel] = useState<Record<string, string>>({})

  useEffect(() => {
    let current = true
    setD(null); setError('')
    api<Listing>('api/folders?files=1' + (at ? '&path=' + encodeURIComponent(at) : ''))
      .then(x => { if (current) setD(x) }).catch((e: Error) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [at])

  if (error) return <Banner tone="bad">{error}</Banner>
  if (!d) return <span style={DIM}>Loading…</span>
  const n = Object.keys(sel).length
  const rows = d.folders.map(x => ({ name: x.name, path: x.path, kind: 'folder', size: 0 }))
    .concat((d.files || []).map(x => ({ name: x.name, path: x.path, kind: 'file', size: x.size })))
  const tick = (path: string, kind: string, on: boolean) => {
    const next = { ...sel }
    if (on) next[path] = kind; else delete next[path]
    setSel(next)
  }

  return (
    <Panel>
      <Stack gap={3}>
        <Stack row gap={2} align="center">
          <IconButton icon="chevron" label="Up one folder" size="s" disabled={!d.parent}
            style={{ transform: 'rotate(180deg)' }} onClick={() => d.parent && setAt(d.parent)} />
          <span title={d.path}><Mono>{shortPath(d.path)}</Mono></span>
        </Stack>
        <Stack row gap={2} align="center" wrap>
          <span style={{ ...DIM, marginRight: 'auto' }}>{n ? n + ' ticked' : TICK_HINT}</span>
          <Button size="s" onClick={() => onAttach(d.path, 'folder')}>Attach this folder</Button>
          <Button size="s" disabled={!n} onClick={() => onAttachSelected(sel)}>{n ? 'Attach ' + n + ' selected' : 'Attach selected'}</Button>
        </Stack>
        <div>
          {!rows.length && <span style={DIM}>Nothing here.</span>}
          {rows.map(x => (
            <Stack key={x.path} row gap={3} align="center" style={{ ...RULE, padding: 'var(--ink-space-2) 0' }}>
              <input type="checkbox" style={CHECK} aria-label={'Select ' + x.name} checked={!!sel[x.path]}
                disabled={taken.includes(x.path)} onChange={e => tick(x.path, x.kind, e.target.checked)} />
              {x.kind === 'folder'
                ? (
                  <>
                    <a href="#/reviews/routines" title={'Open ' + x.name} onClick={e => { e.preventDefault(); setAt(x.path) }}><Mono>{x.name}</Mono></a>
                    <span style={DIM}>folder · open ›</span>
                  </>
                )
                : (
                  <>
                    <Mono>{x.name}</Mono>
                    <span style={DIM}>{sizeText(x.size)}</span>
                  </>
                )}
            </Stack>
          ))}
        </div>
      </Stack>
    </Panel>
  )
}

/** Folders and files that go with every review a routine runs, with a Create message, or with a New Review. `items` is what
 *  is attached; `onChange` gets the new list. Compact (the default) is one button that opens the browser, closed again once
 *  something is attached; `compact={false}` is the field of New Review (the path field and Browse… always there, paths in
 *  full, a note when nothing is attached). `start` is the folder the browser opens on; `locked` stops removing and adding. */
export function AttachField({ items, onChange, label = 'Attach a file or folder', compact = true, start = '', locked }: {
  items: AttachItem[]
  onChange: (items: AttachItem[]) => void
  label?: string
  compact?: boolean
  start?: string
  locked?: boolean
}) {
  const [browsing, setBrowsing] = useState(false)
  const [typed, setTyped] = useState('')
  const [error, setError] = useState('')
  const taken = items.map(i => i.path)

  const add = (path: string, kind: string) => {
    setError('')
    if (taken.includes(path)) return
    if (items.length >= MAX) { setError('At most ' + MAX + ' folders and files.'); return }
    if (compact) setBrowsing(false)
    setTyped('')
    onChange(items.concat({ path, kind }))
  }
  const addSelected = (sel: Record<string, string>) => {
    const next = items.slice()
    Object.keys(sel).forEach(p => { if (!next.some(c => c.path === p) && next.length < MAX) next.push({ path: p, kind: sel[p] }) })
    setBrowsing(false)
    onChange(next)
  }
  const addTyped = () => {
    const v = typed.trim()
    if (!v) return
    api('api/folders?path=' + encodeURIComponent(v)).then(() => add(v, 'folder')).catch(() => {
      const dir = v.replace(/\/[^/]*$/, '') || '/'
      api<Listing>('api/folders?files=1&path=' + encodeURIComponent(dir)).then(d => {
        const hit = (d.files || []).filter(x => x.path === v || x.name === v.split('/').pop())[0]
        if (hit) add(hit.path, 'file'); else setError(v + ' isn’t a folder or file here.')
      }).catch((e: Error) => setError(e.message))
    })
  }

  const showPath = compact ? browsing : true
  return (
    <Stack gap={2}>
      {(items.length > 0 || !browsing) && (compact || items.length > 0) && (
        <Stack row gap={2} align="center" wrap>
          {items.map((c, i) => (
            <span key={c.path} title={c.path}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--ink-space-1)', border: 'var(--ink-border) solid var(--ink-line)', borderRadius: 'var(--ink-radius-s)', paddingLeft: 'var(--ink-space-2)' }}>
              <Badge>{c.kind === 'file' ? 'file' : 'folder'}</Badge>
              <Mono>{compact ? c.path.replace(/\/+$/, '').split('/').pop() || c.path : shortPath(c.path)}</Mono>
              <IconButton icon="close" label="Remove" size="s" disabled={locked} onClick={() => onChange(items.filter((_, j) => j !== i))} />
            </span>
          ))}
          {compact && !browsing && <Button size="s" disabled={locked} onClick={() => setBrowsing(true)}>{label}</Button>}
        </Stack>
      )}
      {!compact && items.length === 0 && <span style={DIM}>None. Attach folders or files the reviewers should read, like a spec or design notes.</span>}
      {showPath && (
        <>
          <Stack row gap={2} align="center">
            <div style={{ flex: 1 }}>
              <TextField mono value={typed} placeholder="Paste a full path, or browse" aria-label="A full path to attach"
                onChange={e => setTyped(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); addTyped() } }} />
            </div>
            <Button onClick={addTyped}>Add</Button>
            <Button onClick={() => { setBrowsing(compact ? false : !browsing); setError('') }}>
              {compact ? 'Done' : browsing ? 'Close browser' : 'Browse…'}
            </Button>
          </Stack>
          {error && <span style={{ fontSize: 'var(--ink-text-s)', color: 'var(--ink-bad)' }}>{error}</span>}
        </>
      )}
      {browsing && <Picker start={start} taken={taken} onAttach={add} onAttachSelected={addSelected} />}
      {!showPath && error && <span style={{ fontSize: 'var(--ink-text-s)', color: 'var(--ink-bad)' }}>{error}</span>}
    </Stack>
  )
}
