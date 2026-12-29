import { useMemo, useState } from 'react'
import {
  ActionBar, AppShell, Badge, Banner, Button, Card, Code, CollapsibleSection, RunsList, type RunRow, Dialog, Diff, EmptyState, Grid, Icon, IconButton, LevelBadge, LinkCard, Markdown, Mono, PageHeader, Panel,
  BarList, StackedColumns, type ChartSeries, DataTable, formatDay, formatUsd, plural, type DataColumn,
  Progress, QrCode, SearchBar, Section, Segmented, Select, SideNav, Spinner, Stack, StatCard, TabBar, Table, Tabs, TextArea, TextField, Toast, Toggle,
  modelName, ProjectName, useTheme, type Column, type IconName, type Level, type Theme,
} from '@ink/react'
import { tokens } from '@ink/tokens'

const SECTIONS = [
  { id: 'colors', label: 'Colors', icon: 'chart' as const, group: 'Tokens' },
  { id: 'type', label: 'Type', icon: 'list' as const, group: 'Tokens' },
  { id: 'space', label: 'Space and corners', icon: 'list' as const, group: 'Tokens' },
  { id: 'buttons', label: 'Buttons', icon: 'plus' as const, group: 'Components' },
  { id: 'fields', label: 'Fields and search', icon: 'search' as const, group: 'Components' },
  { id: 'cards', label: 'Cards and badges', icon: 'home' as const, group: 'Components' },
  { id: 'more', label: 'Segmented, QR code, footer bar', icon: 'sliders' as const, group: 'Components' },
  { id: 'tables', label: 'Tables', icon: 'list' as const, group: 'Components' },
  { id: 'datatable', label: 'Data table', icon: 'list' as const, group: 'Components' },
  { id: 'runs-list', label: 'Runs list', icon: 'list' as const, group: 'Components' },
  { id: 'charts', label: 'Charts', icon: 'chart' as const, group: 'Components' },
  { id: 'feedback', label: 'Feedback', icon: 'info' as const, group: 'Components' },
  { id: 'dialog', label: 'Dialog', icon: 'clip' as const, group: 'Components' },
  { id: 'icons', label: 'Icons and tab bar', icon: 'sparkle' as const, group: 'Components' },
]

const ICON_NAMES: IconName[] = ['search', 'close', 'check', 'chevron', 'plus', 'info', 'alert', 'home', 'list', 'gear', 'chart', 'doc', 'bolt', 'sliders', 'sparkle', 'bag', 'clip']

export function Gallery() {
  const [theme, setTheme] = useTheme()
  const [current, setCurrent] = useState('colors')
  const go = (id: string) => { setCurrent(id); document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }
  return (
    <AppShell
      name="Ink"
      nav={<SideNav items={SECTIONS} current={current} onSelect={go} />}
      tabs={<TabBar items={SECTIONS.slice(0, 5)} current={current} onSelect={go} />}
      footer={<Select label="Theme" value={theme} onChange={e => setTheme(e.target.value as Theme)}
        options={[{ value: 'system', label: 'Follow the system' }, { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }]} />}
    >
      <PageHeader title="Ink gallery" subtitle="Every token and component in the house style, in light and dark."
        actions={<Badge tone="accent">v0.2.0</Badge>} />
      <Colors />
      <Type />
      <Space />
      <Buttons />
      <Fields />
      <Cards />
      <More />
      <Tables />
      <DataTableDemo />
      <RunsListDemo />
      <Charts />
      <Feedback />
      <DialogDemo />
      <Icons />
    </AppShell>
  )
}

const CHART_SERIES: ChartSeries[] = [
  { key: 'opus', label: modelName('claude-opus-5-5') },
  { key: 'sonnet', label: modelName('claude-sonnet-5-5') },
  { key: 'haiku', label: modelName('claude-haiku-5') },
  { key: 'other', label: 'Other' },
]

const CHART_DAYS: [string, string, number[]][] = [
  ['Mon', 'Monday, Dec 14', [4.2, 2.1, 0.8, 0.4]],
  ['Tue', 'Tuesday, Dec 15', [6.5, 3.2, 1.1, 0.6]],
  ['Wed', 'Wednesday, Dec 16', [0, 0, 0, 0]],
  ['Thu', 'Thursday, Dec 17', [10.2, 2.4, 0.7, 0.4]],
  ['Fri', 'Friday, Dec 18', [7.1, 4.0, 1.5, 0.9]],
  ['Sat', 'Saturday, Dec 19', [1.2, 0.6, 0.2, 0.1]],
  ['Sun', 'Sunday, Dec 20', [2.8, 1.4, 0.5, 0.3]],
]

function Charts() {
  const money = (n: number) => `$${n.toFixed(2)}`
  const columns = CHART_DAYS.map(([label, longLabel, values]) => ({
    key: label,
    label,
    longLabel,
    parts: Object.fromEntries(CHART_SERIES.map((s, i) => [s.key, values[i]])),
  }))
  return (
    <Section id="charts" title="Charts">
      <Card title="StackedColumns" subtitle="Color is the series' position in the list; values are always text, and a hidden table is there for screen readers.">
        <StackedColumns title="Spend by day" columns={columns} series={CHART_SERIES} format={money} />
      </Card>
      <Card title="BarList">
        <BarList title="Spend by project" format={money} rows={[
          { key: 'a', label: 'claude-dlc', value: 21.4, color: 0 },
          { key: 'b', label: 'counsel-review', value: 12.9, color: 1 },
          { key: 'c', label: 'orchestra', value: 8.3, color: 2 },
          { key: 'd', label: 'a project with a very long name that has to be cut with an ellipsis', value: 4.1, color: 3 },
          { key: 'e', label: 'everything else', value: 1.7, color: 4 },
        ]} />
      </Card>
    </Section>
  )
}

function DialogDemo() {
  const [open, setOpen] = useState(false)
  return (
    <Section id="dialog" title="Dialog">
      <Card title="Dialog" subtitle="A modal on the native dialog element: Escape closes it, focus stays inside and returns to the button, a press on the backdrop closes it.">
        <Button onClick={() => setOpen(true)}>Open the dialog</Button>
        <Dialog open={open} onClose={() => setOpen(false)} title="Run again">
          <Stack gap={3}>
            <span style={{ color: 'var(--ink-text-dim)' }}>Anything you leave as it is runs as it did last time.</span>
            <Stack row gap={2} align="center">
              <span style={{ flex: 1 }} />
              <Button onClick={() => setOpen(false)}>Cancel</Button>
              <Button variant="primary" onClick={() => setOpen(false)}>Start review</Button>
            </Stack>
          </Stack>
        </Dialog>
      </Card>
    </Section>
  )
}

function Icons() {
  return (
    <Section id="icons" title="Icons and tab bar">
      <Card title="Icons" subtitle="16-unit line icons in currentColor">
        <Grid min="120px">
          {ICON_NAMES.map(n => (
            <Stack key={n} row align="center" gap={2}><Icon name={n} /><Mono>{n}</Mono></Stack>
          ))}
        </Grid>
      </Card>
      <Banner tone="info" title="Tab bar">
        On a narrow screen (720 or less) the side navigation gives way to a TabBar fixed at the bottom: icon over label, the count, the current one marked. Narrow this window to see it.
      </Banner>
    </Section>
  )
}

const COLOR_GROUPS: { name: string; keys: string[] }[] = [
  { name: 'Surfaces and text', keys: ['surface-0', 'surface-1', 'surface-2', 'surface-hover', 'text', 'text-dim', 'text-faint', 'line', 'line-strong'] },
  { name: 'Accent', keys: ['accent', 'accent-hover', 'accent-text', 'accent-soft', 'accent-ink', 'focus'] },
  { name: 'Status', keys: ['ok', 'ok-soft', 'warn', 'warn-soft', 'bad', 'bad-soft', 'info', 'info-soft'] },
  { name: 'Review levels', keys: ['level-critical', 'level-critical-soft', 'level-medium', 'level-medium-soft', 'level-low', 'level-low-soft'] },
  { name: 'QR code (the same in light and dark)', keys: ['qr-ink', 'qr-paper'] },
]

const QR_SAMPLE = [
  '1111111000101111111', '1000001010101000001', '1011101001001011101', '1011101110101011101', '1011101001001011101',
  '1000001010101000001', '1111111010101111111', '0000000011100000000', '1011011100110101101', '0100100101001010010',
  '1101111010110111011', '0000000010101010101', '1111111001010101110', '1000001011101001010', '1011101010010111001',
  '1011101100101010110', '1011101011010101001', '1000001010101110100', '1111111001010010111',
]

function Swatch({ name }: { name: string }) {
  const light = (tokens.light as Record<string, string>)[name]
  const dark = (tokens.dark as Record<string, string>)[name]
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--ink-space-3)' }}>
      <div style={{ width: 36, height: 36, borderRadius: 'var(--ink-radius-s)', background: `var(--ink-${name})`, border: '1px solid var(--ink-line)', flex: 'none' }} />
      <div style={{ minWidth: 0 }}>
        <div style={{ fontWeight: 'var(--ink-weight-strong)' as never }}><Mono>--ink-{name}</Mono></div>
        <div style={{ color: 'var(--ink-text-dim)', fontSize: 'var(--ink-text-s)' }}><Mono>{light} · {dark}</Mono></div>
      </div>
    </div>
  )
}

function Colors() {
  return (
    <Section id="colors" title="Colors">
      {COLOR_GROUPS.map(g => (
        <Card key={g.name} title={g.name} subtitle="Light value · dark value">
          <Grid min="230px">{g.keys.map(k => <Swatch key={k} name={k} />)}</Grid>
        </Card>
      ))}
    </Section>
  )
}

function Type() {
  const sizes = ['text-2xl', 'text-xl', 'text-l', 'text-m', 'text-s', 'text-xs'] as const
  return (
    <Section id="type" title="Type">
      <Card title="Interface: the system sans-serif" subtitle={<Mono>--ink-font-ui</Mono>}>
        <Stack gap={2}>
          {sizes.map(s => (
            <div key={s} style={{ display: 'flex', alignItems: 'baseline', gap: 'var(--ink-space-4)' }}>
              <span style={{ width: 110, color: 'var(--ink-text-faint)', flex: 'none' }}><Mono>{s} · {tokens.base[s]}</Mono></span>
              <span style={{ fontSize: `var(--ink-${s})` }}>Review the branch before it merges</span>
            </div>
          ))}
        </Stack>
      </Card>
      <Card title="Code, paths, ids and figures: the system monospace" subtitle={<Mono>--ink-font-mono</Mono>}>
        <Panel><pre style={{ margin: 0 }}>{`orchestra build-start --routine sovereign-item --job 967
src/Engine/Cache.swift:42   run 7f3a9c1   $0.0407`}</pre></Panel>
      </Card>
    </Section>
  )
}

function Space() {
  const steps = [1, 2, 3, 4, 5, 6, 7, 8] as const
  const radii = ['radius-xs', 'radius-s', 'radius-m', 'radius-l'] as const
  return (
    <Section id="space" title="Space and corners">
      <Grid min="300px">
        <Card title="Spacing steps">
          <Stack gap={2}>
            {steps.map(n => (
              <div key={n} style={{ display: 'flex', alignItems: 'center', gap: 'var(--ink-space-3)' }}>
                <span style={{ width: 130, flex: 'none', whiteSpace: 'nowrap', color: 'var(--ink-text-faint)' }}><Mono>space-{n} · {tokens.base[`space-${n}`]}</Mono></span>
                <span style={{ height: 10, width: `var(--ink-space-${n})`, background: 'var(--ink-accent)', borderRadius: 2 }} />
              </div>
            ))}
          </Stack>
        </Card>
        <Card title="Corners" subtitle="Controls 8 px, panels 10 px, cards 12 px">
          <Grid min="80px">
            {radii.map(r => (
              <Stack key={r} gap={1} align="center">
                <div style={{ width: 64, height: 48, background: 'var(--ink-accent-soft)', border: '1px solid var(--ink-accent)', borderRadius: `var(--ink-${r})` }} />
                <span style={{ whiteSpace: 'nowrap', color: 'var(--ink-text-faint)' }}><Mono>{tokens.base[r]}</Mono></span>
              </Stack>
            ))}
          </Grid>
        </Card>
      </Grid>
    </Section>
  )
}

function Buttons() {
  const [busy, setBusy] = useState(false)
  return (
    <Section id="buttons" title="Buttons">
      <Card subtitle="One primary per view; the rest secondary or quiet. Danger only for what deletes or stops.">
        <Stack gap={4}>
          <Stack row gap={2} wrap align="center">
            <Button variant="primary" icon="check">Approve</Button>
            <Button>Open in pane</Button>
            <Button variant="quiet">Skip</Button>
            <Button variant="danger">Stop build</Button>
            <Button busy={busy} onClick={() => { setBusy(true); setTimeout(() => setBusy(false), 1500) }}>{busy ? 'Running…' : 'Run check'}</Button>
          </Stack>
          <Stack row gap={2} wrap align="center">
            <Button size="s" variant="primary">Post</Button>
            <Button size="s">Copy</Button>
            <Button size="s" variant="quiet">Hide</Button>
            <IconButton icon="gear" label="Settings" />
            <IconButton icon="close" label="Close" size="s" />
            <IconButton icon="plus" label="New routine" variant="secondary" />
          </Stack>
        </Stack>
      </Card>
    </Section>
  )
}

const MARKDOWN_SAMPLE = `# A review skill

## Investigate

- Read **every** changed file, and the \`tests\` beside it
  - Start with the diff
  - Then the callers
    - Across layers too
- Follow *each* call across layers; see [the docs](https://example.com/docs)
- A link like [this](javascript:alert) stays text

| Level | Means |
| --- | --- |
| Critical | Data is lost |
| Low | A nit |

\`\`\`
swift test --filter CacheTests
\`\`\``

const DIFF_SAMPLE = `--- a/bugs.md
+++ b/bugs.md
@@ -3,4 +3,5 @@
 Look for logic errors.
-Read the changed files.
+Read every changed file,
+and the tests beside it.
 Report only what you can show.`

const CODE_SAMPLE = [
  'func load(id: String) throws -> Review {',
  '  let data = cache[id]',
  '  return try decode(data!)',
  '}',
]

function Fields() {
  const [q, setQ] = useState('')
  const [name, setName] = useState('sovereign-item')
  const [on, setOn] = useState(true)
  const [notes, setNotes] = useState('')
  return (
    <Section id="fields" title="Fields and search">
      <Card subtitle="Press / anywhere to focus the search bar; Escape clears it.">
        <Stack gap={4}>
          <SearchBar value={q} onChange={setQ} placeholder="Search runs, routines and findings" />
          <Grid min="240px" gap={4}>
            <TextField label="Routine name" value={name} onChange={e => setName(e.target.value)} mono
              hint="Letters, numbers and hyphens." error={/^[a-z0-9-]+$/.test(name) ? undefined : 'Use letters, numbers and hyphens only.'} />
            <Select label="Model" defaultValue="sonnet" options={[{ value: 'haiku', label: 'Haiku 5.5' }, { value: 'sonnet', label: 'Sonnet 5.5' }, { value: 'opus', label: 'Opus 5.5' }, { value: 'sonnet-next', label: 'Next model (not yet)', disabled: true }]} />
          </Grid>
          <TextArea label="Notes" rows={3} value={notes} onChange={e => setNotes(e.target.value)}
            hint="Anything the reviewers should keep in mind." error={notes.length > 200 ? 'Keep it under 200 characters.' : undefined} />
          <Toggle checked={on} onChange={setOn} label="Review each build with counsel-review" />
        </Stack>
      </Card>
      <Card title="Markdown" subtitle="A small subset, drawn as elements: headings, lists, tables, code, bold, code, emphasis and http(s) links. Never HTML.">
        <Markdown text={MARKDOWN_SAMPLE} />
      </Card>
      <Card title="Diff" subtitle="A unified diff: added, removed and hunk lines tinted, context plain. Text only, never HTML.">
        <Diff text={DIFF_SAMPLE} />
      </Card>
      <Card title="Code" subtitle="Code lines, numbered from `start` with the flagged ones highlighted, or plain text. Text only, never HTML.">
        <Stack gap={3}>
          <Code start={40} flagged={[41, 42]} lines={CODE_SAMPLE} label="Numbered code, two lines flagged" />
          <Code text={'swift test --filter CacheTests'} label="A command" />
        </Stack>
      </Card>
    </Section>
  )
}

const PROJECTS: { name: string; mark?: string | null; open: number }[] = [
  { name: 'sample-app', mark: 'Autonomous', open: 4 },
  { name: 'paper-kite', open: 2 },
  { name: 'harbor-lights-quarterly-inventory-reconciliation-for-the-northern-warehouses', mark: 'Autonomous · 4 stops', open: 11 },
]

function Cards() {
  return (
    <Section id="cards" title="Cards and badges">
      <Grid min="180px">
        <StatCard label="Builds this week" value="14" note="12 passed first time" />
        <StatCard label="Spent" value="$3.82" note="$0.27 a build" />
        <StatCard label="Open findings" value="5" note="1 critical" />
      </Grid>
      <Grid min="300px">
        <Card interactive title="Cache eviction drops dirty pages" subtitle={<Mono>src/Engine/Cache.swift:42</Mono>} aside={<LevelBadge level="critical" />}>
          <Stack gap={3}>
            <p style={{ color: 'var(--ink-text-dim)' }}>Eviction runs before the write-back finishes, so a page changed during the flush is lost.</p>
            <Panel><Mono>if page.isDirty {'{'} flush(page) {'}'}  // flush is async; evict waits for nothing</Mono></Panel>
            <Stack row gap={2}><Button size="s" variant="primary">Post comment</Button><Button size="s" variant="quiet">Dismiss</Button></Stack>
          </Stack>
        </Card>
        <Card title="sovereign-item" subtitle="Build routine · 6 skills" aside={<Badge tone="ok" dot>Passing</Badge>}>
          <Stack gap={3}>
            <Stack row gap={1} wrap>
              {['layer-law', 'exactness', 'swift-style', 'hermetic-tests', 'consent', 'docs-duties'].map(s => <Badge key={s}>{s}</Badge>)}
            </Stack>
            <Progress label="Last build: review" value={0.8} />
          </Stack>
        </Card>
      </Grid>
      <Grid min="200px">
        <LinkCard href="#" title="Atlas" subtitle="The whole card is one link">
          <p style={{ color: 'var(--ink-text-dim)' }}>Hover or tab to it.</p>
        </LinkCard>
        <LinkCard href="#" title="Roadmap" subtitle="Another link card" aside={<Badge tone="accent">New</Badge>} />
      </Grid>
      <Card title="Every badge">
        <Stack row gap={2} wrap>
          <Badge>Neutral</Badge><Badge tone="accent">Accent</Badge><Badge tone="ok" dot>Passed</Badge>
          <Badge tone="warn" dot>Waiting</Badge><Badge tone="bad" dot>Failed</Badge><Badge tone="info">Info</Badge>
          <LevelBadge level="critical" count={1} /><LevelBadge level="medium" count={3} /><LevelBadge level="low" count={7} />
        </Stack>
      </Card>
      <Card title="ProjectName" subtitle="A project's name with its mark in words; it takes the size of the text around it.">
        <Stack gap={4}>
          <h2 style={{ margin: 0 }}><ProjectName name="sample-app" mark="Autonomous · 4 stops" /></h2>
          <Table rows={PROJECTS} rowKey={p => p.name} columns={[
            { key: 'name', header: 'Project', cell: p => <ProjectName name={p.name} mark={p.mark} /> },
            { key: 'open', header: 'Open tickets', cell: p => <Mono>{p.open}</Mono>, numeric: true },
          ]} />
          <ul style={{ margin: 0, paddingLeft: 'var(--ink-space-5)' }}>
            {PROJECTS.map(p => <li key={p.name}><ProjectName name={p.name} mark={p.mark} /></li>)}
          </ul>
        </Stack>
      </Card>
    </Section>
  )
}

function More() {
  const [mode, setMode] = useState('self')
  const [tone, setTone] = useState('ask')
  return (
    <Section id="more" title="Segmented, QR code, footer bar">
      <Grid min="300px">
        <Card title="Segmented" subtitle="A radiogroup of a few options; more than three: use Select.">
          <Stack gap={3}>
            <Segmented label="Mode" value={mode} onChange={setMode}
              options={[{ value: 'self', label: 'Self: my branch' }, { value: 'peer', label: 'Peer: someone’s PR/MR' }]} />
            <Segmented label="With tones" value={tone} onChange={setTone}
              options={[{ value: 'off', label: 'Off' }, { value: 'warn', label: 'Warn', tone: 'warn' },
                { value: 'ask', label: 'Ask', tone: 'accent' }, { value: 'block', label: 'Block', tone: 'bad' }]} />
            <Segmented label="Disabled" value="off" onChange={() => {}} disabled
              options={[{ value: 'off', label: 'Look only' }, { value: 'on', label: 'Look and change' }]} />
          </Stack>
        </Card>
        <Card title="QR code" subtitle="Dark on light in both themes, with a four-module quiet zone.">
          <QrCode rows={QR_SAMPLE} label="Sample QR code" />
        </Card>
      </Grid>
    </Section>
  )
}

type Run = { id: string; job: string; routine: string; status: 'passed' | 'failed' | 'running'; cost: number; findings: { level: Level; n: number }[] }
const RUNS: Run[] = [
  { id: '7f3a9c1', job: '#967 Cache eviction', routine: 'sovereign-item', status: 'passed', cost: 0.41, findings: [{ level: 'low', n: 2 }] },
  { id: 'b21e004', job: '#971 Release notes', routine: 'sovereign-releases', status: 'running', cost: 0.12, findings: [] },
  { id: 'c9d0e17', job: '#958 Sync tokens', routine: 'sovereign-item', status: 'failed', cost: 0.63, findings: [{ level: 'critical', n: 1 }, { level: 'medium', n: 2 }] },
  { id: '0aa41f2', job: '#944 Settings page', routine: 'sovereign-item', status: 'passed', cost: 0.27, findings: [] },
]
const STATUS = { passed: <Badge tone="ok" dot>Passed</Badge>, failed: <Badge tone="bad" dot>Failed</Badge>, running: <Badge tone="info"><Spinner label="Running" /> Running</Badge> }

const HOUR = 3600_000
const ago = (ms: number) => new Date(Date.now() - ms).toISOString()
type SampleRow = RunRow & { parent?: string }
const run = (id: string, title: string, kind: string, result: string, ms: number, extra: Partial<SampleRow> = {}): SampleRow =>
  ({ session: 's1', run: id, title, kind, started: ago(ms), project: '/work/atlas', name: 'atlas', result, ...extra })
const SAMPLE_RUNS: SampleRow[] = [
  run('r1', 'Fix cache eviction', 'change', 'pass', 0.5 * HOUR),
  run('r2', 'Fix cache eviction', 'change', 'fail', 1 * HOUR),
  run('r3', 'Fix cache eviction', 'change', 'fail', 2 * HOUR),
  run('f1', 'Release 0.9', 'flow', 'fail', 3 * HOUR),
  run('f1a', 'Write notes', 'change', 'pass', 3 * HOUR - 60_000, { parent: 'f1' }),
  run('f1b', 'Publish', 'change', 'fail', 3 * HOUR - 120_000, { parent: 'f1' }),
  run('r4', 'Sync tokens', 'change', 'unfinished', 0.1 * HOUR, { running: true }),
  run('r5', 'Quick try', 'change', 'pass', 4 * HOUR, { name: '', project: '' }),
  run('r6', 'Settings page', 'change', 'pass', 26 * HOUR),
  run('r7', 'Release notes', 'change', 'unreviewed', 24 * 7 * HOUR),
]
const SAMPLE_COSTS = [{ session: 's1', last: ago(HOUR), total_usd: 1.37 }, { session: 's2', last: ago(26 * HOUR), total_usd: 0.4123 }]

function RunsListDemo() {
  return (
    <Section id="runs-list" title="Runs list">
      <Stack gap={4}>
        <RunsList rows={SAMPLE_RUNS} costs={SAMPLE_COSTS} empty="No runs yet." storageKey="gallery-runs" previousOpen onOpen={() => {}} />
        <CollapsibleSection title="Collapsible section" count={3} aside={<Badge>aside</Badge>} storageKey="gallery-collapsible">
          <Card>Opens and closes with Enter or Space; the choice is remembered on this page.</Card>
        </CollapsibleSection>
      </Stack>
    </Section>
  )
}

function Tables() {
  const [tab, setTab] = useState('all')
  const [q, setQ] = useState('')
  const rows = useMemo(() => RUNS.filter(r => (tab === 'all' || r.status === tab) && (r.job + r.routine + r.id).toLowerCase().includes(q.toLowerCase())), [tab, q])
  const columns: Column<Run>[] = [
    { key: 'id', header: 'Run', cell: r => <Mono>{r.id}</Mono>, width: '96px' },
    { key: 'job', header: 'Job', cell: r => r.job, sortBy: r => r.job },
    { key: 'routine', header: 'Routine', cell: r => <Mono>{r.routine}</Mono>, sortBy: r => r.routine },
    { key: 'findings', header: 'Findings', cell: r => r.findings.length ? <Stack row gap={1}>{r.findings.map(f => <LevelBadge key={f.level} level={f.level} count={f.n} />)}</Stack> : <span style={{ color: 'var(--ink-text-faint)' }}>None</span> },
    { key: 'status', header: 'Status', cell: r => STATUS[r.status], sortBy: r => r.status },
    { key: 'cost', header: 'Cost', cell: r => <Mono>${r.cost.toFixed(2)}</Mono>, sortBy: r => r.cost, numeric: true },
  ]
  return (
    <Section id="tables" title="Tables">
      <Stack gap={3}>
        <Tabs current={tab} onSelect={setTab} tabs={[{ id: 'all', label: `All ${RUNS.length}` }, { id: 'running', label: 'Running' }, { id: 'passed', label: 'Passed' }, { id: 'failed', label: 'Failed' }]} />
        <SearchBar value={q} onChange={setQ} placeholder="Filter runs" slashToFocus={false} />
        <Card flush>
          <Table rows={rows} columns={columns} rowKey={r => r.id} onRowClick={() => {}}
            empty={<EmptyState title="No runs match">Try another filter, or clear the search.</EmptyState>} />
        </Card>
      </Stack>
    </Section>
  )
}

type Job = { id: string; name: string; cost: number; started: Date; model: string }

const NOW = new Date()
const at = (daysAgo: number, hour: number, minute: number) => new Date(NOW.getFullYear(), NOW.getMonth(), NOW.getDate() - daysAgo, hour, minute)
const JOBS: Job[] = [
  { id: 'j1', name: 'resume', cost: 1.42, started: at(0, 9, 49), model: 'claude-opus-5-5' },
  { id: 'j2', name: 'review-gate', cost: 0.37, started: at(0, 8, 12), model: 'claude-sonnet-5-5' },
  { id: 'j3', name: 'build-playbook', cost: 12.8, started: at(1, 16, 30), model: 'claude-opus-5-5' },
  { id: 'j4', name: 'plan-queue', cost: 0.004, started: at(1, 11, 5), model: 'claude-haiku-5' },
  { id: 'j5', name: 'atlas-publish', cost: 2.15, started: at(1, 9, 20), model: 'claude-sonnet-5-5' },
  { id: 'j6', name: 'fixtures', cost: 0.88, started: at(3, 14, 2), model: 'claude-sonnet-5-5' },
  { id: 'j7', name: 'contrast-check', cost: 0.09, started: at(3, 10, 40), model: 'claude-haiku-5' },
  { id: 'j8', name: 'release-notes', cost: 3.6, started: at(5, 17, 15), model: 'claude-opus-5-5' },
]

function DataTableDemo() {
  const columns: DataColumn<Job>[] = [
    { key: 'name', header: 'Name', cell: j => <span title={j.name}>{j.name}</span>, sortBy: j => j.name, ellipsis: true },
    { key: 'cost', header: 'Cost', cell: j => <Mono>{formatUsd(j.cost)}</Mono>, sortBy: j => j.cost, firstDir: 'desc', numeric: true },
    { key: 'started', header: 'Started', cell: j => j.started.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' }), sortBy: j => j.started.getTime(), firstDir: 'desc' },
    { key: 'model', header: 'Main model', cell: j => <Mono>{modelName(j.model)}</Mono>, sortBy: j => modelName(j.model), narrowHide: true },
  ]
  const [open, setOpen] = useState('')
  const groupBy = (j: Job) => {
    const day = j.started.toDateString()
    const same = JOBS.filter(x => x.started.toDateString() === day)
    return {
      key: day,
      heading: `${formatDay(j.started)} · ${plural(same.length, 'job')}`,
      aside: <Mono>{formatUsd(same.reduce((sum, x) => sum + x.cost, 0))}</Mono>,
    }
  }
  return (
    <Section id="datatable" title="Data table">
      <Stack gap={3}>
        <Card flush>
          <DataTable rows={JOBS} columns={columns} rowKey={j => j.id} caption="Recent jobs"
            defaultSort={{ key: 'started', dir: 'desc' }} groupBy={groupBy}
            detail={j => <span>Job <Mono>{j.id}</Mono> ran on <Mono>{modelName(j.model)}</Mono> and cost <Mono>{formatUsd(j.cost)}</Mono>.</span>}
            detailLabel={j => `Show the breakdown of ${j.name}`}
            onRowClick={j => setOpen(j.id)}
            empty={<EmptyState title="No jobs yet" />} />
        </Card>
        <span style={{ color: 'var(--ink-text-dim)' }}>{open ? `Last row clicked: ${open}` : 'Click a row, a header or a chevron.'}</span>
      </Stack>
    </Section>
  )
}

function Feedback() {
  return (
    <Section id="feedback" title="Feedback">
      <Stack gap={3}>
        <Banner tone="info" title="A newer Ink is available">Run the sync script to move this plugin to 0.2.0.</Banner>
        <Banner tone="ok">All 183 tests passed.</Banner>
        <Banner tone="warn" title="The review is waiting" action={<Button size="s">Open</Button>}>counsel-review has 3 findings for you to answer.</Banner>
        <Banner tone="bad" title="The check failed">swift test exited 1 in Engine/CacheTests. The build is paused.</Banner>
        <Grid min="280px">
          <Card><Stack gap={4}><Progress label="Drafting" value={0.45} /><Progress label="Waiting for the reviewer" /></Stack></Card>
          <Card><Toast action={<Button size="s" variant="quiet">Undo</Button>}>Routine saved</Toast></Card>
        </Grid>
        <ActionBar status="2 changes, not saved">
          <Button variant="quiet">Discard changes</Button>
          <Button variant="primary">Save 2 changes</Button>
        </ActionBar>
        <ActionBar status="Saved 2 changes for all projects." tone="ok">
          <Button variant="quiet" disabled>Discard changes</Button>
          <Button disabled>Save</Button>
        </ActionBar>
        <Card><EmptyState title="Start your first routine" action={<Button variant="primary" icon="plus">Create routine</Button>}>A routine is a build recipe Orchestra reuses for every ticket of one kind.</EmptyState></Card>
      </Stack>
    </Section>
  )
}
