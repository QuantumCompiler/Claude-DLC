import { useEffect, useRef, useState } from 'react'
import { AppShell, Banner, Button, Select, SideNav, TabBar, useTheme, type NavItem, type Theme } from '@ink/react'
import { api, BUILD, PHONE, PHONE_RO, TOKEN } from './api'
import { EMBEDDED, pick, picked } from './project'
import { usePoll } from './lib'
import { go, useRoute } from './router'
import { Automation } from './views/Automation'
import { Builds } from './views/Builds'
import { BuildLibrary } from './views/Library'
import { Create } from './views/Create'
import type { ModState } from './views/create/types'
import { Home } from './views/Home'
import { Projects, type ProjectsAnswer } from './views/Projects'
import { Reviews } from './views/Reviews'
import { Routines } from './views/Routines'
import { Settings } from './views/Settings'
import { Store } from './views/Store'

/** The views this app draws: every view, every reviews route included (the list, New Review, the latest review, the
 *  runs pages and a review page with its finding links). An unknown view shows Home. */
const VIEWS = ['home', 'builds', 'library', 'reviews', 'automation', 'routines', 'create', 'store', 'projects', 'settings']

interface InboxCount { on: boolean; items: unknown[] }
interface PingAnswer { build?: string; session?: boolean }
interface StateAnswer { version: number; state?: ModState }

interface NavDef { id: string; label: string; hash: string; icon: NavItem['icon']; tab?: string; group?: string }

const NAV: NavDef[] = [
  { id: 'home', label: 'Home', hash: '#/', icon: 'home' },
  { id: 'builds', label: 'Runs', hash: '#/builds', icon: 'bolt', group: 'Build' },
  { id: 'library', label: 'Routines & Skills', hash: '#/library', icon: 'list', tab: 'Skills', group: 'Build' },
  { id: 'reviews', label: 'Reviews', hash: '#/reviews', icon: 'doc', group: 'Counsel Review' },
  { id: 'automation', label: 'Automation', hash: '#/automation', icon: 'bolt', group: 'Counsel Review' },
  { id: 'routines', label: 'Routines & Skills', hash: '#/routines', icon: 'list', tab: 'Skills', group: 'Counsel Review' },
  { id: 'create', label: 'Create', hash: '#/create', icon: 'sparkle', group: 'Shared' },
  { id: 'store', label: 'Store', hash: '#/store', icon: 'bag', group: 'Shared' },
  { id: 'projects', label: 'Projects', hash: '#/projects', icon: 'bag', group: 'Shared' },
  { id: 'settings', label: 'Settings', hash: '#/settings', icon: 'sliders', group: 'Shared' },
]
// On a narrow phone screen: five tabs; the other pages open from Home.
const TAB_IDS = ['home', 'builds', 'reviews', 'routines', 'settings']

const PHONE_NOTE = PHONE_RO
  ? 'On your phone: look only. Run reviews, decide findings, post and change settings on your Mac.'
  : 'On your phone. Builds are started, and Git tokens and the Phone settings changed, on your Mac.'

/** True while a field is being edited, so a reload would lose what was typed. */
function editing(): boolean {
  const a = document.activeElement
  if (a instanceof HTMLTextAreaElement || a instanceof HTMLSelectElement) return true
  if (a instanceof HTMLInputElement && !/^(button|checkbox|radio|range|submit)$/.test(a.type)) return true
  return document.querySelector('[data-editing]') !== null  // an open policy form, routine form or skill editor
}

function followNav(state: StateAnswer['state']): boolean {
  if (PHONE) return false
  const nav = state?.nav
  const seen = Number(sessionStorage.getItem('cr-nav-seq') || 0)
  if (nav && typeof nav.seq === 'number' && nav.seq > seen) {
    sessionStorage.setItem('cr-nav-seq', String(nav.seq))
    // A tab opened on a page's own address keeps it: only what a command says after that moves it.
    if (!seen && location.hash.replace(/^#\/?/, '')) return false
    go('#/' + nav.view)
    return true
  }
  return false
}

export function App() {
  const route = useRoute()
  const [theme, setTheme] = useTheme()
  const [waiting, setWaiting] = useState(0)
  const [updated, setUpdated] = useState(false)
  const [alone, setAlone] = useState(false)  // the hub started this server: no session behind it
  const [projects, setProjects] = useState<ProjectsAnswer | null>(null)
  const [modState, setModState] = useState<ModState>({})  // what the mod last wrote; the Create chat draws it

  // Every show of a view (even of the same hash) starts it afresh, as the old page's show() did.
  const shown = useRef({ route, n: 0 })
  if (shown.current.route !== route) shown.current = { route, n: shown.current.n + 1 }

  const view = VIEWS.includes(route.view) ? route.view : 'home'

  // The number of review requests waiting, at start and every minute.
  usePoll(() => {
    api<InboxCount>('api/inbox').then(d => setWaiting(d && d.on ? d.items.length : 0)).catch(() => {})
  }, 60000)

  // The mod's state, by long poll, with the old page's back-off.
  useEffect(() => {
    const ctl = new AbortController()
    let version = 0
    let failures = 0
    let timer: ReturnType<typeof setTimeout> | undefined
    const poll = () => {
      api<StateAnswer>('api/state?since=' + version, { signal: ctl.signal }).then(r => {
        failures = 0
        if (r.version !== version) {
          version = r.version
          setModState(r.state || {})
          followNav(r.state)
        }
        poll()
      }).catch(() => {
        if (ctl.signal.aborted) return
        failures++
        timer = setTimeout(poll, Math.min(10000, 1000 * failures))
      })
    }
    poll()
    return () => { ctl.abort(); clearTimeout(timer) }
  }, [])

  // Another build of the page: reload, or say so when something is being typed.
  useEffect(() => {
    const id = setInterval(() => {
      api<PingAnswer>('api/ping').then(body => {
        if (body) setAlone(body.session === false)
        if (!body || !body.build || body.build === BUILD || !/^[0-9a-f]{12}$/.test(BUILD)) return
        if (!editing()) location.reload()
        else setUpdated(true)
      }).catch(() => {})
    }, 2000)
    return () => clearInterval(id)
  }, [])

  // The page is closing: it is open no longer.
  useEffect(() => {
    if (PHONE) return
    const bye = () => { fetch('api/bye', { keepalive: true, headers: { 'X-Token': TOKEN } }).catch(() => {}) }
    window.addEventListener('pagehide', bye)
    return () => window.removeEventListener('pagehide', bye)
  }, [])

  // The projects for the picker; in the hub, the hub's own picker is used.
  useEffect(() => {
    if (!EMBEDDED) api<ProjectsAnswer>('api/projects').then(setProjects).catch(() => {})
  }, [route])
  const chosen = picked()
  const list = projects?.projects ?? []
  const mine = list.find(p => p.key === projects?.here)
  const shownProject = chosen === 'here' ? (mine ? mine.key : '') : chosen

  const hashOf = (id: string) => NAV.find(n => n.id === id)?.hash ?? '#/'
  const count = waiting > 0 ? waiting : undefined
  const waitingTitle = waiting + ' review request' + (waiting === 1 ? '' : 's') + ' waiting for you'
  const labelOf = (id: string, text: string) =>
    id === 'reviews' && count !== undefined ? <span title={waitingTitle}>{text}</span> : text
  const side: NavItem[] = NAV.filter(n => !(PHONE_RO && n.id === 'create')).map(n => ({
    id: n.id, label: labelOf(n.id, n.label), icon: n.icon, group: n.group, count: n.id === 'reviews' ? count : undefined,
  }))
  const tabs: NavItem[] = NAV.filter(n => TAB_IDS.includes(n.id)).map(n => ({
    id: n.id, label: labelOf(n.id, n.tab ?? n.label), icon: n.icon, count: n.id === 'reviews' ? count : undefined,
  }))
  const select = (id: string) => go(hashOf(id))

  return (
    <AppShell
      name="Foundry"
      nav={<SideNav items={side} current={view} onSelect={select} />}
      tabs={PHONE ? <TabBar items={tabs} current={view === 'library' ? 'routines' : view} onSelect={select} /> : undefined}
      footer={<>
        {!EMBEDDED && list.length > 0 && (
          <Select label="Project" value={shownProject} onChange={e => pick(e.target.value)}
            options={[{ value: '', label: 'All projects' },
              ...(mine ? [{ value: mine.key, label: `This project (${mine.name})` }] : []),
              ...list.filter(p => p !== mine).map(p => ({ value: p.key, label: p.name }))]} />
        )}
        <Select label="Theme" value={theme} onChange={e => setTheme(e.target.value as Theme)}
          options={[{ value: 'system', label: 'System' }, { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }]} />
      </>}
    >
      {PHONE && <div style={{ marginBottom: 'var(--ink-space-4)' }}><Banner tone="info">{PHONE_NOTE}</Banner></div>}
      {alone && (view === 'create' || view === 'reviews') && (
        <Banner tone="info">The hub started this app, with no Claude Code session behind it: starting a review works, but Create, reports and posting need <code>/foundry:info open</code> in a session.</Banner>
      )}
      {updated && (
        <Banner tone="warn" action={<Button variant="primary" onClick={() => location.reload()}>Reload</Button>}>
          Foundry was updated. Reload to use the new version; anything unsaved here is lost.
        </Banner>
      )}
      {view === 'home' && <Home key={shown.current.n} onInbox={setWaiting} />}
      {view === 'builds' && <Builds key={shown.current.n} rest={route.rest} />}
      {view === 'library' && <BuildLibrary key={shown.current.n} />}
      {view === 'reviews' && <Reviews key={shown.current.n} rest={route.rest} onInbox={setWaiting} />}
      {view === 'create' &&<Create key={shown.current.n} chat={modState.chat} setChat={chat => setModState(s => ({ ...s, chat }))} />}
      {view === 'automation' && <Automation key={shown.current.n} />}
      {view === 'routines' && <Routines key={shown.current.n} rest={route.rest} />}
      {view === 'store' && <Store key={shown.current.n} rest={route.rest} />}
      {view === 'projects' && <Projects key={shown.current.n} />}
      {view === 'settings' && <Settings key={shown.current.n} rest={route.rest} />}
    </AppShell>
  )
}
