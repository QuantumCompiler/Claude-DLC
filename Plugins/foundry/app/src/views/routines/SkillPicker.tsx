import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent } from 'react'
import { Badge, Banner, Card, EmptyState, Markdown, Mono, Stack } from '@ink/react'
import { api } from '../../api'
import { CHECK, DIM } from './shared'
import type { RoutinesAnswer, SkillFull, SkillRow } from './types'

const NOT_INSTALLED = 'Not installed: install it from the Store, or take it out.'

/** What a skill checks, read from its file when its row is opened. */
function Body({ name, cache }: { name: string; cache: Record<string, string> }) {
  const [text, setText] = useState<string | null>(cache[name] ?? null)
  const [error, setError] = useState('')
  useEffect(() => {
    if (text !== null) return
    let current = true
    api<SkillFull>('api/skill?name=' + encodeURIComponent(name))
      .then(x => { cache[name] = x.text; if (current) setText(x.text) })
      .catch((e: Error) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [name, text, cache])
  if (error) return <span style={{ color: 'var(--ink-bad)', fontSize: 'var(--ink-text-s)' }}>{error}</span>
  if (text === null) return <span style={DIM}>Reading it…</span>
  return (
    <Stack gap={2}>
      <Markdown text={text} skipTitle />
      <div><a href={'#/reviews/routines/skill/' + encodeURIComponent(name)}>Open its page</a></div>
    </Stack>
  )
}

interface Mark { name: string; after: boolean }

/** The skills of a routine, in the order they run (dragged, or moved with the arrow keys), then every other
 *  installed skill. Each row opens, like a finding, to what the skill checks. */
export function SkillPicker({ skills, onChange }: { skills: string[]; onChange: (skills: string[]) => void }) {
  const [known, setKnown] = useState<Record<string, SkillRow> | null>(null)
  const [error, setError] = useState('')
  const [opened, setOpened] = useState<Record<string, boolean>>({})
  const [armed, setArmed] = useState<string | null>(null)  // the row whose handle is held: only it may be dragged
  const [dragging, setDragging] = useState<string | null>(null)
  const [mark, setMark] = useState<Mark | null>(null)
  const drag = useRef<string | null>(null)
  const cache = useRef<Record<string, string>>({})
  const focus = useRef<string | null>(null)

  useEffect(() => {
    api<RoutinesAnswer>('api/routines').then(d => {
      const k: Record<string, SkillRow> = {}
      d.skills.forEach(s => { k[s.name] = s })
      setKnown(k)
    }).catch((e: Error) => setError(e.message))
  }, [])

  // After a move with the keys, the handle keeps the focus.
  useEffect(() => {
    if (!focus.current) return
    const g = Array.from(document.querySelectorAll<HTMLElement>('[data-grip]')).find(x => x.dataset.grip === focus.current)
    focus.current = null
    if (g) g.focus()
  }, [skills])

  if (error) return <Banner tone="bad">{error}</Banner>
  if (!known) return <span style={DIM}>Reading the installed skills…</span>

  const rest = Object.keys(known).filter(n => !skills.includes(n)).sort()
  const move = (name: string, to: number) => {
    const list = skills.filter(n => n !== name)
    list.splice(Math.max(0, Math.min(to, list.length)), 0, name)
    onChange(list)
  }

  const row = (n: string, i: number) => {
    const k = known[n]
    const inIt = i >= 0
    const onKey = (e: KeyboardEvent<HTMLButtonElement>) => {
      const to = e.key === 'ArrowUp' ? i - 1 : e.key === 'ArrowDown' ? i + 1 : e.key === 'Home' ? 0 : e.key === 'End' ? skills.length - 1 : null
      if (to === null) return
      e.preventDefault()
      if (to < 0 || to >= skills.length || to === i) return
      focus.current = n
      move(n, to)
    }
    const onDragOver = (e: DragEvent<HTMLDetailsElement>) => {
      if (!drag.current) return
      e.preventDefault()
      e.dataTransfer.dropEffect = 'move'
      const sum = e.currentTarget.querySelector('summary')
      const r = (sum || e.currentTarget).getBoundingClientRect()
      setMark({ name: n, after: e.clientY > r.top + r.height / 2 })
    }
    const onDrop = (e: DragEvent<HTMLDetailsElement>) => {
      const name = drag.current
      if (!name) return
      e.preventDefault()
      if (name !== n) {
        let to = skills.indexOf(n) + (mark && mark.name === n && mark.after ? 1 : 0)
        if (skills.indexOf(name) < to) to -= 1
        move(name, to)
      }
      drag.current = null; setDragging(null); setArmed(null); setMark(null)
    }
    const dropBefore = !!mark && mark.name === n && !mark.after
    const dropAfter = !!mark && mark.name === n && mark.after
    return (
      <details key={n} open={!!opened[n]} onToggle={e => { const o = e.currentTarget.open; setOpened(p => (p[n] === o ? p : { ...p, [n]: o })) }}
        draggable={inIt && armed === n}
        onDragStart={inIt ? (e => { drag.current = n; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', n); setTimeout(() => setDragging(n)) }) : undefined}
        onDragEnd={inIt ? (() => { drag.current = null; setDragging(null); setArmed(null); setMark(null) }) : undefined}
        onDragOver={inIt ? onDragOver : undefined} onDrop={inIt ? onDrop : undefined}
        style={{
          opacity: dragging === n ? 0.5 : undefined,
          borderTop: 'var(--ink-border) solid ' + (dropBefore ? 'var(--ink-accent)' : 'var(--ink-line)'),
          borderBottom: 'var(--ink-border) solid ' + (dropAfter ? 'var(--ink-accent)' : 'transparent'),
        }}>
        <summary style={{ display: 'flex', alignItems: 'center', gap: 'var(--ink-space-3)', padding: 'var(--ink-space-3) var(--ink-space-4)', cursor: 'pointer' }}>
          {inIt && (
            <button type="button" data-grip={n} onClick={e => e.preventDefault()} onKeyDown={onKey}
              onMouseDown={() => setArmed(n)} onMouseUp={() => setArmed(null)}
              aria-label={'Move ' + n + ', now number ' + (i + 1) + ' of ' + skills.length + '. Drag it, or use the arrow keys.'}
              style={{ cursor: 'grab', border: 0, background: 'transparent', color: 'var(--ink-text-faint)', font: 'inherit', padding: 0 }}>⠿</button>
          )}
          <input type="checkbox" style={CHECK} checked={inIt} onClick={e => e.stopPropagation()}
            aria-label={(inIt ? 'Take ' + n + ' out of' : 'Add ' + n + ' to') + ' this routine'}
            onChange={e => onChange(e.target.checked ? skills.concat(n) : skills.filter(x => x !== n))} />
          <span style={{ flex: 1, minWidth: 0 }}>
            <span style={{ fontWeight: 'var(--ink-weight-strong)' }}>
              {inIt && <span style={DIM}>{(i + 1) + '. '}</span>}
              <Mono>{n}</Mono>
            </span>
            <span style={{ ...DIM, display: 'block' }}>{k ? k.applies : NOT_INSTALLED}</span>
          </span>
          <Badge tone={k ? 'neutral' : 'warn'}>{k ? (k.source === 'project' ? 'project' : k.local ? 'yours' : 'store') : 'not installed'}</Badge>
        </summary>
        {opened[n] && k && <div style={{ padding: '0 var(--ink-space-4) var(--ink-space-4)' }}><Body name={n} cache={cache.current} /></div>}
      </details>
    )
  }

  return (
    <Stack gap={2}>
      <strong>{skills.length ? 'In this routine (' + skills.length + ')' : 'In this routine'}</strong>
      <span style={DIM}>Drag a skill by its handle, or focus the handle and use the arrow keys, to set the order. Reviewers are started in it, and findings of the same level are listed in it.</span>
      <Card flush>
        {!skills.length && <EmptyState title="No skill yet: tick the ones it should run below." />}
        {skills.map((n, i) => row(n, i))}
      </Card>
      {rest.length > 0 && (
        <>
          <strong>{'Other installed skills (' + rest.length + ')'}</strong>
          <Card flush>{rest.map(n => row(n, -1))}</Card>
        </>
      )}
    </Stack>
  )
}
