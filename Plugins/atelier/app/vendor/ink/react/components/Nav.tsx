import type { ReactNode } from 'react'
import { Icon, type IconName } from './Icon'
import s from './Nav.module.css'

/** True in a frame of the hub (Orchestra's app), which names its frames so: the hub draws the navigation there. */
export const EMBEDDED = typeof window !== 'undefined' && window.name === 'ink-embedded'

/** Every Ink app's frame: the side navigation with the plugin's name, and the page beside it. Embedded in the hub it
 *  is the page alone. `bare` leaves the page without margins or a width limit, for content that fills it. */
export function AppShell({ name, nav, footer, tabs, bare, children }: { name: ReactNode; nav: ReactNode; footer?: ReactNode; tabs?: ReactNode; bare?: boolean; children: ReactNode }) {
  const page = <main className={s.main}><div className={bare ? undefined : s.content}>{children}</div></main>
  if (EMBEDDED) return page
  return (
    <div className={[s.shell, tabs && s.hasTabs].filter(Boolean).join(' ')}>
      <aside className={s.side}>
        <div className={s.brand}><span className={s.mark} aria-hidden />{name}</div>
        {nav}
        {footer && <div style={{ marginTop: 'auto' }}>{footer}</div>}
      </aside>
      {page}
      {tabs}
    </div>
  )
}

export type NavItem = { id: string; label: ReactNode; icon?: IconName; count?: number; group?: string }

export function SideNav({ items, current, onSelect }: { items: NavItem[]; current: string; onSelect: (id: string) => void }) {
  const groups: { name: string | undefined; items: NavItem[] }[] = []
  for (const it of items) {
    const last = groups[groups.length - 1]
    if (last && last.name === it.group) last.items.push(it)
    else groups.push({ name: it.group, items: [it] })
  }
  return (
    <nav className={s.nav}>
      {groups.map((g, i) => (
        <div key={g.name ?? i} className={s.nav}>
          {g.name && <div className={s.group}>{g.name}</div>}
          {g.items.map(it => (
            <button key={it.id} type="button" className={s.item} aria-current={it.id === current ? 'page' : undefined} onClick={() => onSelect(it.id)}>
              {it.icon && <Icon name={it.icon} />}
              {it.label}
              {it.count !== undefined && <span className={s.count}>{it.count}</span>}
            </button>
          ))}
        </div>
      ))}
    </nav>
  )
}

/** The navigation of a narrow screen: icon over label, fixed at the bottom. Pass it to `AppShell`'s `tabs`; it shows only at narrow width. */
export function TabBar({ items, current, onSelect }: { items: NavItem[]; current: string; onSelect: (id: string) => void }) {
  return (
    <nav className={s.tabBar} aria-label="Views">
      {items.map(it => (
        <button key={it.id} type="button" className={s.tabItem} aria-current={it.id === current ? 'page' : undefined} onClick={() => onSelect(it.id)}>
          {it.icon && <Icon name={it.icon} size={20} />}
          <span className={s.tabLabel}>{it.label}</span>
          {it.count !== undefined && <span className={s.tabCount}>{it.count}</span>}
        </button>
      ))}
    </nav>
  )
}

export function Tabs({ tabs, current, onSelect }: { tabs: { id: string; label: ReactNode }[]; current: string; onSelect: (id: string) => void }) {
  return (
    <div className={s.tabs} role="tablist">
      {tabs.map(t => (
        <button key={t.id} type="button" role="tab" className={s.tab} aria-selected={t.id === current} onClick={() => onSelect(t.id)}>{t.label}</button>
      ))}
    </div>
  )
}

/** The pages inside one section of the navigation: a row under it, the current one marked. Links, not tabs: each has
 *  its own address, and Tab moves between them. `label` names the landmark ("Reviews pages"). */
export function SubNav({ label, items, current, onSelect }: { label: string; items: { id: string; label: ReactNode }[]; current: string; onSelect: (id: string) => void }) {
  return (
    <nav className={s.subNav} aria-label={label}>
      {items.map(t => (
        <button key={t.id} type="button" className={s.tab} aria-current={t.id === current ? 'page' : undefined} onClick={() => onSelect(t.id)}>{t.label}</button>
      ))}
    </nav>
  )
}

/** A page's heading, its one-line description, and its actions on the right. */
export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <header className={s.pageHead}>
      <div>
        <h1>{title}</h1>
        {subtitle && <p className={s.pageSub}>{subtitle}</p>}
      </div>
      {actions && <div style={{ display: 'flex', gap: 'var(--ink-space-2)' }}>{actions}</div>}
    </header>
  )
}
