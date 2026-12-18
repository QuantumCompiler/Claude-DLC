import { useRef, useState, type KeyboardEvent } from 'react'
import { Card, EmptyState, Mono, RunResult, Section, Stack, Table, Toggle, type Column } from '@ink/react'
import { money } from './lib'
import {
  TABS, clock, counts, dayCost, fold, foldLabel, groupByDay, inTab, rowKey, summary, withScratch,
  type Cost, type DayGroup, type Item, type Row, type Tab,
} from './runsView'
import s from './RunsList.module.css'

/** One table line: a head (with its fold) or one of the runs folded under it. */
type Line = { row: Row; item: Item; under: boolean }

const panelId = 'runs-panel'
const tabId = (t: Tab) => `runs-tab-${t}`
const foldId = (r: Row) => `runs-fold-${r.session}-${r.run}`

/** The lines of a day: each head, then (when its fold is open) the runs folded under it. */
function lines(group: DayGroup, open: Set<string>): Line[] {
  return group.items.flatMap(item => [
    { row: item.head, item, under: false },
    ...(open.has(item.key) ? item.folded.map(row => ({ row, item, under: true })) : []),
  ])
}

function Title({ line, open, toggle }: { line: Line; open: boolean; toggle: (key: string) => void }) {
  const { row, item, under } = line
  if (under) {
    return <span className={`${s.title} ${s.step}`} id={foldId(row)}><span aria-hidden="true">↳</span> {row.title}</span>
  }
  const controls = item.folded.map(foldId).join(' ')
  return (
    <span className={s.title}>
      {item.fold && (
        <button type="button" className={s.chevron} aria-expanded={open} aria-controls={controls}
          aria-label={foldLabel(item, open)}
          onClick={e => { e.stopPropagation(); toggle(item.key) }}>
          <span aria-hidden="true">{open ? '▾' : '▸'}</span>
        </button>
      )}
      <span>
        {row.title}
        {item.note && <span className={s.note}>{item.note}</span>}
      </span>
    </span>
  )
}

/** One day: its heading, its summary line and its runs. */
function Day({ group, costs, open, toggle, onOpen }: {
  group: DayGroup; costs: Cost[] | null; open: Set<string>; toggle: (key: string) => void; onOpen: (r: Row) => void
}) {
  const cost = dayCost(group, costs)
  const columns: Column<Line>[] = [
    { key: 'title', header: 'Run', cell: l => <Title line={l} open={open.has(l.item.key)} toggle={toggle} /> },
    { key: 'result', header: 'Result', cell: l => <RunResult result={l.row.result} running={l.row.running} /> },
    { key: 'kind', header: 'Kind', cell: l => l.row.kind },
    { key: 'project', header: 'Project', cell: l => <Mono>{l.row.name || 'unknown'}</Mono> },
    { key: 'started', header: 'Started', cell: l => <span className={s.time}>{clock(l.row.started)}</span> },
  ]
  return (
    <Section title={group.heading}>
      <p className={s.summary}>{summary(group)}{cost !== null && <> · <Mono>{money(cost)}</Mono></>}</p>
      <Card flush>
        <Table rows={lines(group, open)} columns={columns} rowKey={l => (l.under ? 'under/' : '') + rowKey(l.row)}
          onRowClick={l => onOpen(l.row)} />
      </Card>
    </Section>
  )
}

const NOTHING: Record<Tab, string> = {
  all: 'No runs to show.',
  attention: 'No runs need attention.',
  passed: 'No runs have passed.',
}

/**
 * The Runs page's list: folded repeats and flows, grouped by day, with filter tabs (the ARIA tab pattern)
 * and a switch for scratch runs. `costs` is `api/costs`' sessions, or null when they are not in.
 */
export function RunsList({ rows, costs, onOpen }: { rows: Row[]; costs: Cost[] | null; onOpen: (r: Row) => void }) {
  const [tab, setTab] = useState<Tab>('all')
  const [scratch, setScratch] = useState(false)
  const [open, setOpen] = useState<Set<string>>(new Set())
  const tabs = useRef<Partial<Record<Tab, HTMLButtonElement | null>>>({})

  const items = fold(rows)
  const n = counts(items, tab, scratch)
  const shown = groupByDay(withScratch(inTab(items, tab), scratch))
  const toggle = (key: string) => setOpen(o => {
    const next = new Set(o)
    if (!next.delete(key)) next.add(key)
    return next
  })

  // Left and Right wrap round; Home and End go to the ends. Focus and selection move together.
  const move = (e: KeyboardEvent, at: number) => {
    const to = e.key === 'ArrowRight' ? (at + 1) % TABS.length
      : e.key === 'ArrowLeft' ? (at + TABS.length - 1) % TABS.length
        : e.key === 'Home' ? 0 : e.key === 'End' ? TABS.length - 1 : -1
    if (to < 0) return
    e.preventDefault()
    setTab(TABS[to].id)
    tabs.current[TABS[to].id]?.focus()
  }

  return (
    <Stack gap={3}>
      <div role="tablist" aria-label="Filter runs" className={s.tabs}>
        {TABS.map((t, i) => (
          <button key={t.id} type="button" role="tab" id={tabId(t.id)} className={s.tab}
            ref={el => { tabs.current[t.id] = el }}
            aria-selected={tab === t.id} aria-controls={panelId} tabIndex={tab === t.id ? 0 : -1}
            onClick={() => setTab(t.id)} onKeyDown={e => move(e, i)}>
            {t.label}<span className={s.count}>{n.tabs[t.id]}</span>
          </button>
        ))}
      </div>
      <Toggle checked={scratch} onChange={setScratch} label={`Show scratch runs (${n.scratch})`} />
      <div role="tabpanel" id={panelId} aria-labelledby={tabId(tab)}>
        {shown.length === 0 ? (
          <EmptyState title={n.tabs.all === 0 && n.scratch > 0 && tab === 'all'
            ? 'Only scratch runs so far.' : NOTHING[tab]}>
            {!scratch && n.scratch > 0 ? 'Turn on “Show scratch runs” to see the rest.' : undefined}
          </EmptyState>
        ) : shown.map(g => <Day key={g.key} group={g} costs={costs} open={open} toggle={toggle} onOpen={onOpen} />)}
      </div>
    </Stack>
  )
}
