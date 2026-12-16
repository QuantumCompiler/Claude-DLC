import { useState } from 'react'
import { Badge, Button, Markdown, Mono, Stack } from '@ink/react'
import type { FileEntry } from './types'
import { kindNoun } from './meta'
import { Dots, Rows } from './parts'

/** A store file as a row: its name, title and what it's for; opened, the skill as it reads on its own page (or a
 *  routine's settings), with the file exactly as written one click away. */
export function FileRow({ p, open, onToggle }: { p: FileEntry; open: boolean; onToggle: (open: boolean) => void }) {
  const [raw, setRaw] = useState(false)
  const a = p.about || {}
  const what = p.kind === 'skill' ? a.applies
    : (a.skills === 'all' ? 'every installed skill' : (a.skills || []).length + ' skills') + ' · ' + (a.hunter === false ? 'all run' : 'hunter picks') + ' · from ' + (a.min_level || 'low')
  return (
    <details open={open} onToggle={e => { if (e.currentTarget.open !== open) onToggle(e.currentTarget.open) }}>
      <summary style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 'var(--ink-space-3)', padding: 'var(--ink-space-3) var(--ink-space-4)', cursor: 'pointer' }}>
        <span style={{ display: 'inline-flex', flexDirection: 'column', gap: 'var(--ink-space-1)', minWidth: 0 }}>
          <span>
            <Mono>{p.name}</Mono>
            {a.title && a.title !== p.name && <span style={{ color: 'var(--ink-text-dim)' }}>{' ' + a.title}</span>}
          </span>
          <span style={{ fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }}>
            <Dots items={[kindNoun(p.kind), what, p.version && <Mono key="v">{p.version}</Mono>, p.author ? 'by ' + p.author : '']} />
          </span>
        </span>
        <span style={{ display: 'inline-flex', gap: 'var(--ink-space-2)', flexShrink: 0 }}>
          {p.action === 'install' && <Badge tone="ok">new</Badge>}
          {p.action === 'update' && <Badge tone="accent">updates <Mono>{p.from_version}</Mono> → <Mono>{p.version}</Mono></Badge>}
          {p.action === 'replace' && <Badge tone="warn">replaces your <Mono>{p.replaces}</Mono></Badge>}
        </span>
      </summary>
      <div style={{ padding: 'var(--ink-space-2) var(--ink-space-4) var(--ink-space-4)' }}>
        <Stack gap={3}>
          {p.kind === 'skill' ? <Markdown text={p.text} skipTitle /> : (
            <Rows rows={[
              ['Skills', (
                <Stack row gap={1} wrap>
                  {a.skills === 'all' ? <Badge>every installed skill</Badge>
                    : (a.skills || []).map(n => <Badge key={n}><Mono>{n}</Mono></Badge>)}
                </Stack>
              )],
              ['Who picks', a.hunter === false ? 'every skill always runs' : 'the hunter picks the skills that fit each change'],
              ['Reports from', a.min_level || 'low'],
              ...(a.notes ? [['Notes', a.notes] as [string, string]] : []),
            ]} />
          )}
          <div>
            <Button variant="quiet" size="s" onClick={() => setRaw(!raw)}>{raw ? 'Hide the file' : 'Show the file as written'}</Button>
          </div>
          {raw && (
            <pre style={{ margin: 0, padding: 'var(--ink-space-3)', overflowX: 'auto', fontFamily: 'var(--ink-font-mono)', fontSize: 'var(--ink-text-s)', background: 'var(--ink-surface-2)', borderRadius: 'var(--ink-radius-m)' }}>{p.text}</pre>
          )}
        </Stack>
      </div>
    </details>
  )
}
