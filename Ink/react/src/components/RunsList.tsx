import { useId, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { Card } from './Card'
import { CollapsibleSection } from './Collapsible'
import { EmptyState } from './Feedback'
import { Toggle } from './Field'
import { Mono, Stack } from './Layout'
import { RunResult, type RunRow } from './Runs'
import { Table, type Column } from './Table'
import {
  TABS, clock, counts, dayCost, fold, foldLabel, groupByDay, inTab, rowKey, splitRecent, summary, withScratch,
  type Cost, type DayGroup, type Item, type Row, type Tab,
} from './runsView'
import s from './RunsList.module.css'

/** One table line: a head (with its fold) or one of the runs folded under it. */
type Line = { row: Row; item: Item; under: boolean }

/** `$` and 2 decimals from 1 dollar up, 4 under. */
const money = (v: number) => '$' + v.toFixed(Math.abs(v) >= 1 ? 2 : 4)

/** The lines of a day: each head, then (when its fold is open) the runs folded under it. */
function lines(group: DayGroup, open: Set<string>): Line[] {
  return group.items.flatMap(item => [
    { row: item.head, item, under: false },
    ...(open.has(item.key) ? item.folded.map(row => ({ row, item, under: true })) : []),
  ])
}

function Title({ line, open, toggle, uid }: { line: Line; open: boolean; toggle: (key: string) => void; uid: string }) {
  const { row, item, under } = line
  const foldId = (r: Row) => `${uid}-fold-${r.session}-${r.run}`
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
function Day({ group, costs, open, toggle, onOpen, uid }: {
  group: DayGroup; costs?: Cost[] | null; open: Set<string>; toggle: (key: string) => void; onOpen: (r: Row) => void; uid: string
}) {
  const cost = dayCost(group, costs)
  const columns: Column<Line>[] = [
    { key: 'title', header: 'Run', cell: l => <Title line={l} open={open.has(l.item.key)} toggle={toggle} uid={uid} /> },
    { key: 'result', header: 'Result', cell: l => <RunResult result={l.row.result} running={l.row.running} /> },
    { key: 'kind', header: 'Kind', cell: l => l.row.kind },
    { key: 'project', header: 'Project', cell: l => <Mono>{l.row.name || 'unknown'}</Mono> },
    { key: 'started', header: 'Started', cell: l => <span className={s.time}>{clock(l.row.started)}</span> },
  ]
  return (
    <div className={s.day}>
      <h3 className={s.dayHeading}>{group.heading}</h3>
      <p className={s.summary}>{summary(group)}{cost !== null && <> · <Mono>{money(cost)}</Mono></>}</p>
      <Card flush>
        <Table rows={lines(group, open)} columns={columns} rowKey={l => (l.under ? 'under/' : '') + rowKey(l.row)}
          onRowClick={l => onOpen(l.row)} />
      </Card>
    </div>
  )
}

const NOTHING: Record<Tab, string> = {
  all: 'No runs to show.',
  attention: 'No runs need attention.',
  passed: 'No runs have passed.',
}

/**
 * The runs as a list: folded repeats and flows, split into "Recent runs" (started today, or running) and
 * "Previous runs", each grouped by day, with filter tabs (the ARIA tab pattern) and a switch for scratch runs.
 * `costs` is the sessions' costs, or null when they are not in. `storageKey` names the page for the sections'
 * remembered state; `tabs={false}` leaves the tabs and the scratch switch out.
 */
export function RunsList({ rows, onOpen, costs, empty, storageKey, previousOpen = false, tabs: withTabs = true, label = 'Filter runs' }: {
  rows: (RunRow & { parent?: string })[]
  onOpen: (row: RunRow & { parent?: string }) => void
  costs?: { session: string; last?: string; total_usd?: number }[] | null
  empty: string
  storageKey: string
  previousOpen?: boolean
  tabs?: boolean
  label?: string
}) {
  const uid = useId()
  const panelId = `${uid}-panel`
  const tabId = (t: Tab) => `${uid}-tab-${t}`
  const [tab, setTab] = useState<Tab>('all')
  const [scratch, setScratch] = useState(false)
  const [open, setOpen] = useState<Set<string>>(new Set())
  const tabRefs = useRef<Partial<Record<Tab, HTMLButtonElement | null>>>({})

  const items = useMemo(() => fold(rows), [rows])
  const activeTab: Tab = withTabs ? tab : 'all'
  const showScratch = withTabs ? scratch : true
  const n = counts(items, activeTab, showScratch)
  const { recent, previous } = splitRecent(withScratch(inTab(items, activeTab), showScratch))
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
    const target = TABS[to]
    if (!target) return
    setTab(target.id)
    tabRefs.current[target.id]?.focus()
  }

  const sections = [
    { id: 'recent', title: 'Recent runs', list: recent, asToday: true, defaultOpen: true },
    { id: 'previous', title: 'Previous runs', list: previous, asToday: false, defaultOpen: previousOpen },
  ]

  const body = rows.length === 0 ? <EmptyState title={empty} /> : (
    recent.length + previous.length === 0 ? (
      <EmptyState title={n.tabs.all === 0 && n.scratch > 0 && activeTab === 'all'
        ? 'Only scratch runs so far.' : NOTHING[activeTab]}>
        {!showScratch && n.scratch > 0 ? 'Turn on “Show scratch runs” to see the rest.' : undefined}
      </EmptyState>
    ) : (
      <>
        {sections.filter(x => x.list.length > 0).map(x => (
          <CollapsibleSection key={x.id} title={x.title} count={x.list.length}
            storageKey={`${storageKey}:${x.id}`} defaultOpen={x.defaultOpen}>
            {groupByDay(x.list, new Date(), x.asToday).map(g => (
              <Day key={g.key} group={g} costs={costs} open={open} toggle={toggle} onOpen={onOpen} uid={uid} />
            ))}
          </CollapsibleSection>
        ))}
      </>
    )
  )

  if (rows.length === 0) return body

  return (
    <Stack gap={3}>
      {withTabs && (
        <>
          <div role="tablist" aria-label={label} className={s.tabs}>
            {TABS.map((t, i) => (
              <button key={t.id} type="button" role="tab" id={tabId(t.id)} className={s.tab}
                ref={el => { tabRefs.current[t.id] = el }}
                aria-selected={tab === t.id} aria-controls={panelId} tabIndex={tab === t.id ? 0 : -1}
                onClick={() => setTab(t.id)} onKeyDown={e => move(e, i)}>
                {t.label}<span className={s.count}>{n.tabs[t.id]}</span>
              </button>
            ))}
          </div>
          <Toggle checked={scratch} onChange={setScratch} label={`Show scratch runs (${n.scratch})`} />
        </>
      )}
      {withTabs
        ? <div role="tabpanel" id={panelId} aria-labelledby={tabId(tab)}>{body}</div>
        : <div>{body}</div>}
    </Stack>
  )
}
