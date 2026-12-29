import { useEffect, useState } from 'react'
import { AppShell, Select, SideNav, TabBar, useTheme, type NavItem, type Theme } from '@ink/react'
import { api } from './api'
import { EMBEDDED, keep, useProject } from './project'
import { go, useRoute } from './router'
import { Designs } from './views/Designs'
import { Drift } from './views/Drift'
import { Flows } from './views/Flows'
import { Reviews } from './views/Reviews'

const NAV: NavItem[] = [
  { id: 'designs', label: 'Designs', icon: 'doc' },
  { id: 'flows', label: 'Flows', icon: 'list' },
  { id: 'drift', label: 'Ink drift', icon: 'alert' },
  { id: 'reviews', label: 'Reviews', icon: 'check' },
]

/** A page open on its own keeps its address: without a sign of it, another session's server may take the port.
    Framed, the hub's server is not the page's to keep. */
function useKeepAlive() {
  useEffect(() => {
    if (EMBEDDED) return
    const timer = setInterval(() => {
      api('api/ping').catch(() => { /* the server is gone: the views say so when they next read */ })
    }, 20000) // under the 30 s after which a newer server may take this one's address
    return () => clearInterval(timer)
  }, [])
}

export function App() {
  useKeepAlive()
  const route = useRoute()
  const [theme, setTheme] = useTheme()
  const [chosen, setChosen] = useState<string | null>(null)
  const project = useProject(chosen)
  const view = NAV.some(n => n.id === route.view) ? route.view : 'designs'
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
      name="Atelier"
      nav={<SideNav items={NAV} current={view} onSelect={select} />}
      tabs={<TabBar items={NAV} current={view} onSelect={select} />}
      footer={pickers}
    >
      {!EMBEDDED && <div className="narrow-pickers">{pickers}</div>}
      {view === 'designs' && <Designs key={at} project={project} selected={route.id} />}
      {view === 'flows' && <Flows key={at} project={project} selected={route.id} />}
      {view === 'reviews' && <Reviews key={at} project={project} selected={route.id} />}
      {view === 'drift' && <Drift key={at} project={project} selected={route.id} />}
    </AppShell>
  )
}
