import { useEffect, useState } from 'react'
import { AppShell, Select, SideNav, TabBar, useTheme, type NavItem, type Theme } from '@ink/react'
import { api } from './api'
import { EMBEDDED, keep, useProject } from './project'
import { go, useRoute } from './router'
import { Feedback } from './views/Feedback'
import { Launch } from './views/Launch'
import { Research } from './views/Research'
import { Specs } from './views/Specs'
import { Strategy } from './views/Strategy'

const NAV: NavItem[] = [
  { id: 'specs', label: 'Specs', icon: 'doc' },
  { id: 'research', label: 'Research', icon: 'search' },
  { id: 'feedback', label: 'Feedback', icon: 'list' },
  { id: 'strategy', label: 'Strategy', icon: 'chart' },
  { id: 'launch', label: 'Launch', icon: 'bolt' },
]

export function App() {
  const route = useRoute()
  const [theme, setTheme] = useTheme()
  const [chosen, setChosen] = useState<string | null>(null)
  const project = useProject(chosen)
  // Open on its own, the page keeps asking: a server no page has asked for 30 seconds may lose its address to another
  // session's. Never framed: the hub's server would not stop for idleness. (App is drawn only with a key.)
  useEffect(() => {
    if (EMBEDDED) return
    const ctl = new AbortController()
    const timer = setInterval(() => { api('api/projects', ctl.signal).catch(() => {}) }, 10_000)
    return () => { clearInterval(timer); ctl.abort() }
  }, [])
  const view = NAV.some(n => n.id === route.view) ? route.view : 'specs'
  const select = (id: string) => go(id)

  // In the narrow layout the side navigation is hidden, so the pickers are drawn above the page too.
  const pickers = (
    <>
      {project.list.length > 0 && (
        <Select label="Project" value={project.key ?? ''}
          onChange={e => { keep(e.target.value); setChosen(e.target.value); go(view) }}
          options={[{ value: '', label: 'No project', disabled: true },
            ...project.list.map(p => ({ value: p.key, label: p.name }))]} />
      )}
      <Select label="Theme" value={theme} onChange={e => setTheme(e.target.value as Theme)}
        options={[{ value: 'system', label: 'System' }, { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }]} />
    </>
  )

  // a new project starts the view afresh
  const at = `${view} ${project.key}`
  return (
    <AppShell
      name="Compass"
      nav={<SideNav items={NAV} current={view} onSelect={select} />}
      tabs={<TabBar items={NAV} current={view} onSelect={select} />}
      footer={pickers}
    >
      {!EMBEDDED && <div className="narrow-pickers">{pickers}</div>}
      {view === 'specs' && <Specs key={at} project={project} selected={route.id} />}
      {view === 'research' && <Research key={at} project={project} selected={route.id} />}
      {view === 'feedback' && <Feedback key={at} project={project} selected={route.id} />}
      {view === 'strategy' && <Strategy key={at} project={project} selected={route.id} />}
      {view === 'launch' && <Launch key={at} project={project} />}
    </AppShell>
  )
}
