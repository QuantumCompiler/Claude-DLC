import { useEffect, useMemo, useRef, useState } from 'react'
import { Banner, Button, Card, EmptyState, ActionBar, Mono, PageHeader, SearchBar, Stack } from '@ink/react'
import { api, apiPost, PHONE, PHONE_RO } from '../api'
import { matches, qwords, useSessionState } from '../lib'
import { go } from '../router'
import { S_GROUPS, S_LABELS, S_OPTIONS, type SettingsGroup } from '../settingsMeta'
import { AppCard } from './settings/AppCard'
import { PhoneExtra } from './settings/PhoneExtra'
import { Row } from './settings/Row'
import { TokensCard } from './settings/TokensCard'
import { asText, type Described, type SettingRow } from './settings/types'

const SEARCH_KEY = 'cr-q-settings'
const TOKEN_WORDS = 'git token github gitlab access personal permissions scope pat gh glab'
const APP_WORDS = 'counsel-review counsel review version update upgrade refresh restart reload plugin'

/** Whether a row matches the search: its label, key, group, options and value. */
function rowMatches(ws: string[], g: SettingsGroup, k: string, row: SettingRow): boolean {
  if (!ws.length) return true
  const opts = (row.options || []).map(o => o + ' ' + (S_OPTIONS[o] || '')).join(' ')
  return matches(ws, [S_LABELS[k] || k, k, g.title, g.note, opts, asText(row.value)].join(' '))
}

/** Settings: the settings file's rows by group, the phone, Foundry itself and the Git tokens. */
export function Settings({ rest }: { rest: string[] }) {
  const target = rest[0]
  // A link to one setting clears the search, so that setting is on the page.
  useState(() => { if (target) sessionStorage.removeItem(SEARCH_KEY) })
  const [q, setQ] = useSessionState(SEARCH_KEY)
  const ws = qwords(q)

  const [described, setDescribed] = useState<Described | null>(null)
  const [loadError, setLoadError] = useState('')
  const [edits, setEdits] = useState<Record<string, string>>({})
  const [resets, setResets] = useState<string[]>([])
  const [status, setStatus] = useState<{ text: string; kind: 'ok' | 'bad' } | null>(null)
  const [saving, setSaving] = useState(false)
  const [flash, setFlash] = useState('')
  const flashed = useRef(false)

  useEffect(() => {
    let current = true
    api<Described>('api/settings').then(d => { if (current) setDescribed(d) })
      .catch((e: Error) => { if (current) setLoadError('Could not read the settings: ' + e.message) })
    return () => { current = false }
  }, [])

  // A link #/settings/<key>: scroll to that row and highlight it briefly.
  useEffect(() => {
    if (!described || !target || flashed.current) return
    flashed.current = true
    const node = document.querySelector('[data-key="' + CSS.escape(target) + '"]')
    if (!node) return
    node.scrollIntoView({ block: 'center' })
    setFlash(target)
  }, [described, target])

  useEffect(() => {
    if (!flash) return
    const id = setTimeout(() => setFlash(''), 1800)
    return () => clearTimeout(id)
  }, [flash])

  const shown = (row: SettingRow): string =>
    Object.prototype.hasOwnProperty.call(edits, row.key) ? edits[row.key]
      : resets.includes(row.key) ? asText(row.default) : asText(row.value)
  const count = Object.keys(edits).length + resets.length

  const setEdit = (row: SettingRow, text: string) => {
    setEdits(e => {
      const next = { ...e }
      if (text === asText(row.value)) delete next[row.key]
      else next[row.key] = text
      return next
    })
    setResets(r => r.filter(k => k !== row.key))
    setStatus(null)
  }
  const setReset = (key: string) => {
    setEdits(e => { const next = { ...e }; delete next[key]; return next })
    setResets(r => (r.includes(key) ? r : [...r, key]))
    setStatus(null)
  }
  const discard = () => { setEdits({}); setResets([]); setStatus(null) }

  const save = () => {
    const n = count
    if (!n) return
    setSaving(true)
    apiPost<Described>('api/settings', { set: { ...edits }, reset: resets }).then(d => {
      setDescribed(d)
      setEdits({})
      setResets([])
      setSaving(false)
      setStatus({ text: 'Saved ' + n + ' change' + (n === 1 ? '' : 's') + '.', kind: 'ok' })
    }).catch((e: Error) => {
      setSaving(false)
      setStatus({ text: 'Not saved: ' + e.message, kind: 'bad' })
    })
  }

  const rows = useMemo(() => {
    const m: Record<string, SettingRow> = {}
    for (const r of described?.settings ?? []) m[r.key] = r
    return m
  }, [described])

  const groups = described ? S_GROUPS.map(g => ({ g, keys: g.keys.filter(k => rows[k] && rowMatches(ws, g, k, rows[k])) })).filter(x => x.keys.length) : []
  const showTokens = !!described && !PHONE && (!ws.length || matches(ws, TOKEN_WORDS))
  const showApp = !!described && !PHONE_RO && (!ws.length || matches(ws, APP_WORDS))
  const nothing = !!described && groups.length === 0 && !showTokens && !showApp

  // A phone is told once, above the page (App.tsx), where changes are made.
  const file = loadError ? '' : !described ? 'Loading…' : PHONE ? '' : <Mono>{described.file}</Mono>

  const extra = (g: SettingsGroup) => {
    if (g.title === 'Automatic reviews') {
      return PHONE_RO ? null : <div><Button size="s" onClick={() => go('#/reviews/automation')}>Open Automation</Button></div>
    }
    if (g.title === 'Phone') return <PhoneExtra phone={described?.phone} />
    return null
  }

  return (
    <Stack gap={5}>
      <PageHeader title="Settings" subtitle={file} />
      <SearchBar value={q} onChange={setQ} placeholder="Search settings" />
      {loadError && <Banner tone="bad">{loadError}</Banner>}
      <Stack gap={4}>
        {groups.map(({ g, keys }) => (
          <Card key={g.title} title={g.title} subtitle={g.note}>
            <Stack gap={3}>
              {keys.map(k => {
                const row = rows[k]
                return (
                  <Row key={k} row={row} value={shown(row)} flash={flash === k}
                    changed={Object.prototype.hasOwnProperty.call(edits, k)} resetting={resets.includes(k)}
                    disabled={PHONE_RO || (PHONE && k.startsWith('phone_'))} readOnly={PHONE_RO}
                    onEdit={text => setEdit(row, text)} onReset={() => setReset(k)} />
                )
              })}
              {extra(g)}
            </Stack>
          </Card>
        ))}
        {showTokens && <TokensCard />}
        {showApp && <AppCard />}
        {nothing && <Card><EmptyState title={'No setting matches “' + q.trim() + '”.'} /></Card>}
      </Stack>
      {/* Only while there is something to save or to say: an idle bar takes much of a sideways phone. */}
      {!PHONE_RO && (count > 0 || saving || status) && (
        <ActionBar status={status?.text} tone={status?.kind === 'bad' || status?.kind === 'ok' ? status.kind : 'neutral'}>
          <Button disabled={count === 0} onClick={discard}>Discard changes</Button>
          <Button variant="primary" disabled={count === 0 || saving} busy={saving} onClick={save}>
            {count ? 'Save ' + count + ' change' + (count === 1 ? '' : 's') : 'Save'}
          </Button>
        </ActionBar>
      )}
    </Stack>
  )
}
