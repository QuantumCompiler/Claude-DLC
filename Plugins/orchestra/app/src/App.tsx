import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { AppShell, Banner, Select, SideNav, Stack, useTheme } from '@ink/react'
import type { IconName, NavItem, Theme } from '@ink/react'
import { get } from './api'
import { Home } from './views/Home'
import { Runs } from './views/Runs'
import { Run } from './views/Run'
import { Costs } from './views/Costs'
import { Measurements } from './views/Measurements'
import { Activity } from './views/Activity'
import { Settings } from './views/Settings'
import { Frame } from './views/Frame'
import { ProjectPage, Projects } from './views/Projects'
import { Project, usePoll } from './lib'
import type { HubData } from './hub'

const NAV: NavItem[] = [
  { id: 'home', label: 'Home', icon: 'home' },
  { id: 'runs', label: 'Runs', icon: 'list' },
  { id: 'costs', label: 'Costs', icon: 'chart' },
  { id: 'measurements', label: 'Measurements', icon: 'chart' },
  { id: 'activity', label: 'Activity', icon: 'list' },
  { id: 'projects', label: 'Projects', icon: 'bag' },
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
    }, 30000)
    return () => clearInterval(timer)
  }, [])
  return down
}

const THEMES: { value: Theme; label: string }[] = [
  { value: 'system', label: 'Follow the system' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
]

const NO_HUB: HubData = { plugins: [], projects: [], here: null }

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
  const known = hub.projects.some(x => x.key === picked)
  const project = known ? picked : ''
  const plugin = hub.plugins.find(x => x.id === p[0])
  // the frame's own part of the address, as written: decoding it here would lose what it encoded
  const route = plugin ? location.hash.replace(/^#\/?[^/]*\/?/, '') : ''
  const current = plugin ? `p/${plugin.id}/${route.split('/')[0]}` : IDS.includes(p[0]) ? p[0] : 'home'

  const items: NavItem[] = [
    ...NAV.map(n => ({ ...n, group: hub.plugins.length ? 'Orchestra' : undefined })),
    ...hub.plugins.flatMap(x => (x.nav.length ? x.nav : [{ route: '', label: 'Open', icon: x.icon }]).map(n => ({
      id: `p/${x.id}/${n.route}`, label: n.label, icon: n.icon as IconName, group: x.ink ? `${x.title} (Ink ${x.ink})` : x.title,
    }))),
  ]
  const select = (id: string) => {
    location.hash = id === 'home' ? '#/' : id.startsWith('p/') ? `#/${id.slice(2)}` : `#/${id}`
  }

  let view: ReactNode
  if (plugin && !plugin.embed) view = <Banner tone="warn">{plugin.title} uses inline script, so it is not shown here. Open it on its own.</Banner>
  else if (plugin) view = <Frame key={plugin.id} plugin={plugin} route={route} project={project} />
  else if (current === 'runs' && p.length === 3) view = <Run key={p[1] + '/' + p[2]} session={p[1]} run={p[2]} />
  else if (current === 'runs') view = <Runs />
  else if (current === 'costs') view = <Costs />
  else if (current === 'measurements') view = <Measurements />
  else if (current === 'activity') view = <Activity />
  else if (current === 'projects' && p[1]) view = <Project.Provider value={p[1]}><ProjectPage hub={hub} id={p[1]} /></Project.Provider>
  else if (current === 'projects') view = <Projects hub={hub} />
  else if (current === 'settings') view = <Settings />
  else view = <Home />

  const picker = [
    { value: '', label: 'All projects' },
    ...hub.projects.filter(x => x.key === hub.here).map(x => ({ value: x.key, label: `This project (${x.name})` })),
    ...hub.projects.filter(x => x.key !== hub.here).map(x => ({ value: x.key, label: x.name })),
  ]
  const framed = !!plugin && plugin.embed

  return (
    <AppShell
      name="Orchestra"
      bare={framed}
      nav={<>
        {hub.projects.length > 0 && <Select label="Project" value={project} onChange={e => pick(e.target.value)} options={picker} />}
        <SideNav items={items} current={current} onSelect={select} />
      </>}
      footer={<Select label="Theme" value={theme} onChange={e => setTheme(e.target.value as Theme)} options={THEMES} />}
    >
      <Project.Provider value={project}>
        {down && <Banner tone="bad">The settings server is not answering. Run /orchestra:info open again.</Banner>}
        {framed ? view : <Stack gap={4}>{view}</Stack>}
      </Project.Provider>
    </AppShell>
  )
}
