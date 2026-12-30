import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { AppShell, Badge, Banner, Button, Select, SideNav, Stack, SubNav, useTheme } from '@ink/react'
import type { IconName, NavItem, Theme } from '@ink/react'
import { get, LOCAL } from './api'
import { Home } from './views/Home'
import { Runs } from './views/Runs'
import { Run } from './views/Run'
import { Costs } from './views/Costs'
import { Measurements } from './views/Measurements'
import { Activity } from './views/Activity'
import { Flavor } from './views/Flavor'
import { Gates } from './views/Gates'
import { Settings } from './views/Settings'
import { Frame } from './views/Frame'
import { Linked } from './views/Linked'
import { PluginPage } from './views/Plugin'
import { ProjectPage, Projects } from './views/Projects'
import { AutonomousPage } from './views/Autonomous'
import { Autonomous, markedProjects } from './marked'
import { Project, usePoll } from './lib'
import { UnitProvider } from './unit'
import type { HubData } from './hub'

// Home first, the rest by label
const NAV: NavItem[] = [
  { id: 'home', label: 'Home', icon: 'home' },
  { id: 'activity', label: 'Activity', icon: 'list' },
  { id: 'autonomous', label: 'Autonomous', icon: 'bolt' },
  { id: 'costs', label: 'Costs', icon: 'chart' },
  { id: 'flavor', label: 'Flavor', icon: 'sparkle' },
  { id: 'gates', label: 'Gates', icon: 'alert' },
  { id: 'measurements', label: 'Measurements', icon: 'chart' },
  { id: 'projects', label: 'Projects', icon: 'bag' },
  { id: 'runs', label: 'Runs', icon: 'list' },
  { id: 'settings', label: 'Settings', icon: 'gear' },
]
const IDS = NAV.map(n => n.id)

/** The hash, split into decoded parts: "#/runs/a/b" is ["runs", "a", "b"]. */
function parts(): string[] {
  return location.hash.replace(/^#\/?/, '').split('/').map(p => { try { return decodeURIComponent(p) } catch { return p } })
}

function useHash(): string[] {
  const [hash, setHash] = useState(location.hash)
  useEffect(() => {
    const on = () => setHash(location.hash)
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  void hash
  return parts()
}

/** The open page keeps its server alive; closed, the server stops itself. */
function useKeepAlive(): boolean {
  const [down, setDown] = useState(false)
  useEffect(() => {
    const timer = setInterval(() => {
      get('api/ping').then(() => setDown(false), () => setDown(true))
    }, 20000) // under the 30 s after which a newer server may take this one's address
    return () => clearInterval(timer)
  }, [])
  return down
}

const THEMES: { value: Theme; label: string }[] = [
  { value: 'system', label: 'Follow the system' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
]

const NO_HUB: HubData = { plugins: [], projects: [], here: null, frame: '' }

/** The picked project, kept between visits. */
function usePicked(): [string, (k: string) => void] {
  const [key, setKey] = useState(() => localStorage.getItem('orchestra-project') ?? '')
  return [key, k => { localStorage.setItem('orchestra-project', k); setKey(k) }]
}

export function App() {
  const p = useHash()
  const [theme, setTheme] = useTheme()
  const down = useKeepAlive()
  const hub = usePoll<HubData>('api/hub', 30000).data ?? NO_HUB
  const [picked, pick] = usePicked()
  const listed = hub.projects.filter(x => !x.hidden)
  const project = listed.some(x => x.key === picked) ? picked : ''
  const plugin = hub.plugins.find(x => x.id === p[0])
  // the frame's own part of the address, as written: decoding it here would lose what it encoded
  const route = plugin ? location.hash.replace(/^#\/?[^/]*\/?/, '') : ''
  const current = IDS.includes(p[0]) ? p[0] : 'home'

  // one entry per plugin, Orchestra first, the rest in the hub's order (by title); a plugin's own pages are tabs
  // above its page
  const items: NavItem[] = [
    { id: 'orchestra', label: 'Orchestra', icon: 'home' },
    ...hub.plugins.map(x => ({ id: x.id, label: x.title, icon: x.icon as IconName })),
  ]
  const go = (id: string) => { location.hash = id === 'home' || id === 'orchestra' ? '#/' : `#/${id}` }
  const tabs = plugin
    ? plugin.nav.map(n => ({ id: n.route, label: n.label }))
    : NAV.map(n => ({ id: n.id, label: n.label }))

  let view: ReactNode
  // the phone only reads: a typed create address shows this line, not the plugin's page
  if (plugin && !LOCAL && route.split(/[/?]/)[0] === 'create') view = <Banner tone="info">Changes are made on your Mac.</Banner>
  else if (plugin?.page) view = <PluginPage key={plugin.id} hub={hub} plugin={plugin} project={project} />
  else if (plugin?.note) view = <Linked hub={hub} plugin={plugin} project={project} route={route} />
  else if (plugin && !plugin.embed) view = <Banner tone="warn">{plugin.title} uses inline script, so it is not shown here. Open it on its own.</Banner>
  // a new server has a new frame key: the frame is loaded again with it
  else if (plugin) view = <Frame key={`${plugin.id} ${hub.frame}`} plugin={plugin} frameKey={hub.frame} route={route} project={project} />
  else if (current === 'runs' && p.length === 3) view = <Run key={p[1] + '/' + p[2]} session={p[1]} run={p[2]} />
  else if (current === 'runs') view = <Runs />
  else if (current === 'costs') view = <Costs />
  else if (current === 'measurements') view = <Measurements />
  else if (current === 'activity') view = <Activity />
  else if (current === 'autonomous') view = <AutonomousPage />
  else if (current === 'projects' && p[1]) view = <Project.Provider value={p[1]}><ProjectPage hub={hub} id={p[1]} /></Project.Provider>
  else if (current === 'projects') view = <Projects hub={hub} />
  else if (current === 'flavor') view = <Flavor />
  else if (current === 'gates') view = <Gates />
  else if (current === 'settings') view = <Settings />
  else view = <Home />

  const marked = markedProjects(hub.projects, hub.here)
  const running = hub.projects.filter(x => x.autonomous && (!project || x.key === project))
  const nameIn = (x: { name: string; autonomous?: string[] }) => (x.autonomous ? `${x.name} · Autonomous` : x.name)
  const picker = [
    { value: '', label: 'All projects' },
    ...listed.filter(x => x.key === hub.here).map(x => ({ value: x.key, label: `This project (${nameIn(x)})` })),
    ...listed.filter(x => x.key !== hub.here).map(x => ({ value: x.key, label: nameIn(x) })),
  ]
  const strip = current !== 'autonomous' && !plugin && running.length > 0 && (
    <Banner tone="info" action={<Button size="s" onClick={() => { location.hash = '#/autonomous' }}>Open</Button>}>
      {running.length === 1
        ? `${running[0].name} runs on its own. ${running[0].waiting ?? 0} waiting.`
        : `${running.length} projects run on their own. ${running.reduce((n, x) => n + (x.waiting ?? 0), 0)} waiting.`}
    </Banner>
  )
  const framed = !!plugin && plugin.embed
  const bar = tabs.length > 0 && (
    <div style={{ padding: framed ? '0 var(--ink-space-4)' : 0 }}>
      <SubNav label={`${plugin?.title ?? 'Orchestra'} pages`} items={tabs} current={plugin ? route.split('/')[0] || tabs[0].id : current}
        onSelect={id => { location.hash = plugin ? `#/${plugin.id}/${id}` : id === 'home' ? '#/' : `#/${id}` }} />
    </div>
  )

  return (
    <AppShell
      name="Orchestra"
      bare={framed}
      nav={<>
        {listed.length > 0 && <Select label="Project" value={project} onChange={e => pick(e.target.value)} options={picker} />}
        {/* a closed picker cuts a long name short, so the picked project's mark is shown under it */}
        {listed.some(x => x.key === project && x.autonomous) && <div><Badge tone="accent">Autonomous</Badge></div>}
        <SideNav items={items} current={plugin ? plugin.id : 'orchestra'} onSelect={go} />
      </>}
      footer={<Select label="Theme" value={theme} onChange={e => setTheme(e.target.value as Theme)} options={THEMES} />}
    >
      <Autonomous.Provider value={marked}>
        <Project.Provider value={project}>
          <UnitProvider>
            {down && <Banner tone="bad">The settings server is not answering. Run /orchestra:info open again.</Banner>}
            {framed ? <div style={{ display: 'flex', flexDirection: 'column', height: '100vh' }}>{bar}{view}</div>
              : <Stack gap={4}>{plugin?.note ? null : bar}{strip}{view}</Stack>}
          </UnitProvider>
        </Project.Provider>
      </Autonomous.Provider>
    </AppShell>
  )
}
