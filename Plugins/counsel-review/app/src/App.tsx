import { useEffect, useRef, useState } from 'react'
import { AppShell, Banner, Button, Select, SideNav, TabBar, useTheme, type NavItem, type Theme } from '@ink/react'
import { api, BUILD, PHONE, PHONE_RO, TOKEN } from './api'
import { usePoll } from './lib'
import { go, useRoute } from './router'
import { Automation } from './views/Automation'
import { Create } from './views/Create'
import type { ModState } from './views/create/types'
import { Home } from './views/Home'
import { Reviews } from './views/Reviews'
import { Routines } from './views/Routines'
import { Settings } from './views/Settings'
import { Store } from './views/Store'

/** The views this app draws. Every other view is still the old page's, at /counsel-review/classic.
 *  Keep in step with MOVED in assets/app.html. */
const MOVED = ['home', 'automation', 'routines', 'create', 'store', 'settings']

/** Of Reviews, the list, New Review, the latest review and the runs pages are drawn here; a review page
 *  (`#/reviews/<run-id>`) is still the old page's. Keep in step with moved() in assets/app.html. */
const REVIEWS_HERE = ['new', 'latest', 'runs']
const drawnHere = (view: string, rest: string[]): boolean =>
  view === 'reviews' ? !rest[0] || REVIEWS_HERE.includes(rest[0]) : MOVED.includes(view)

const VIEWS = ['home', 'reviews', 'automation', 'routines', 'create', 'store', 'settings']

interface InboxCount { on: boolean; items: unknown[] }
interface PingAnswer { build?: string }
interface StateAnswer { version: number; state?: ModState }

interface NavDef { id: string; label: string; hash: string; icon: NavItem['icon']; tab?: string }

const NAV: NavDef[] = [
  { id: 'home', label: 'Home', hash: '#/', icon: 'home' },
  { id: 'reviews', label: 'Reviews', hash: '#/reviews', icon: 'doc' },
  { id: 'automation', label: 'Automation', hash: '#/automation', icon: 'bolt' },
  { id: 'routines', label: 'Routines & Skills', hash: '#/routines', icon: 'list', tab: 'Routines' },
  { id: 'create', label: 'Create', hash: '#/create', icon: 'sparkle' },
  { id: 'store', label: 'Store', hash: '#/store', icon: 'bag' },
  { id: 'settings', label: 'Settings', hash: '#/settings', icon: 'sliders' },
]
// On a narrow phone screen: five tabs; Create and the Store open from Home.
const TAB_IDS = ['home', 'reviews', 'automation', 'routines', 'settings']

const PHONE_NOTE = PHONE_RO
  ? 'On your phone: look only. Run reviews, decide findings, post and change settings on your Mac.'
  : 'On your phone. Git tokens and the Phone settings are changed on your Mac.'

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
  const [modState, setModState] = useState<ModState>({})  // what the mod last wrote; the Create chat draws it

  // Every show of a view (even of the same hash) starts it afresh, as the old page's show() did.
  const shown = useRef({ route, n: 0 })
  if (shown.current.route !== route) shown.current = { route, n: shown.current.n + 1 }

  const view = VIEWS.includes(route.view) ? route.view : 'home'
  const moved = drawnHere(view, route.rest)

  // A view not moved yet is the old page's, at the same hash.
  useEffect(() => {
    if (!moved) location.replace('/counsel-review/classic' + location.hash)
  }, [moved, route])

  // The number of review requests waiting, at start and every minute.
  usePoll(() => {
    api<InboxCount>('/api/inbox').then(d => setWaiting(d && d.on ? d.items.length : 0)).catch(() => {})
  }, 60000)

  // The mod's state, by long poll, with the old page's back-off.
  useEffect(() => {
    const ctl = new AbortController()
    let version = 0
    let failures = 0
    let timer: ReturnType<typeof setTimeout> | undefined
    const poll = () => {
      api<StateAnswer>('/api/state?since=' + version, { signal: ctl.signal }).then(r => {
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
      api<PingAnswer>('/api/ping').then(body => {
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
    const bye = () => { fetch('/api/bye', { keepalive: true, headers: { 'X-Token': TOKEN } }).catch(() => {}) }
    window.addEventListener('pagehide', bye)
    return () => window.removeEventListener('pagehide', bye)
  }, [])

  const hashOf = (id: string) => NAV.find(n => n.id === id)?.hash ?? '#/'
  const count = waiting > 0 ? waiting : undefined
  const waitingTitle = waiting + ' review request' + (waiting === 1 ? '' : 's') + ' waiting for you'
  const labelOf = (id: string, text: string) =>
    id === 'reviews' && count !== undefined ? <span title={waitingTitle}>{text}</span> : text
  const side: NavItem[] = NAV.filter(n => !(PHONE_RO && n.id === 'create')).map(n => ({
    id: n.id, label: labelOf(n.id, n.label), icon: n.icon, count: n.id === 'reviews' ? count : undefined,
  }))
  const tabs: NavItem[] = NAV.filter(n => TAB_IDS.includes(n.id)).map(n => ({
    id: n.id, label: labelOf(n.id, n.tab ?? n.label), icon: n.icon, count: n.id === 'reviews' ? count : undefined,
  }))
  const select = (id: string) => go(hashOf(id))

  return (
    <AppShell
      name="Counsel Review"
      nav={<SideNav items={side} current={view} onSelect={select} />}
      tabs={PHONE ? <TabBar items={tabs} current={view} onSelect={select} /> : undefined}
      footer={
        <Select label="Theme" value={theme} onChange={e => setTheme(e.target.value as Theme)}
          options={[{ value: 'system', label: 'System' }, { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }]} />
      }
    >
      {PHONE && <div style={{ marginBottom: 'var(--ink-space-4)' }}><Banner tone="info">{PHONE_NOTE}</Banner></div>}
      {updated && (
        <Banner tone="warn" action={<Button variant="primary" onClick={() => location.reload()}>Reload</Button>}>
          Counsel Review was updated. Reload to use the new version; anything unsaved here is lost.
        </Banner>
      )}
      {view === 'home' && <Home key={shown.current.n} onInbox={setWaiting} />}
      {view === 'reviews' && moved && <Reviews key={shown.current.n} rest={route.rest} onInbox={setWaiting} />}
      {view === 'create' &&<Create key={shown.current.n} chat={modState.chat} setChat={chat => setModState(s => ({ ...s, chat }))} />}
      {view === 'automation' && <Automation key={shown.current.n} />}
      {view === 'routines' && <Routines key={shown.current.n} rest={route.rest} />}
      {view === 'store' && <Store key={shown.current.n} rest={route.rest} />}
      {view === 'settings' && <Settings key={shown.current.n} rest={route.rest} />}
    </AppShell>
  )
}
