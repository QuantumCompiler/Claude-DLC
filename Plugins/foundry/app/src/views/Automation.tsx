import { useRef, useState } from 'react'
import { Banner, Mono, PageHeader, Stack } from '@ink/react'
import { api, apiPost, PHONE_RO } from '../api'
import { usePoll } from '../lib'
import { EMBEDDED } from '../project'
import { NotOnPhone } from './NotOnPhone'
import { LogCard } from './automation/LogCard'
import { Note } from './automation/controls'
import { autoSummary } from './automation/meta'
import { PolicyForm } from './automation/PolicyForm'
import { PolicyList, type Confirming } from './automation/PolicyList'
import type { AutoState, Patch, Policy } from './automation/types'

/** Automation: the policies that let Foundry review requests for you, and what they did. */
export function Automation() {
  const [d, setD] = useState<AutoState | null>(null)
  const [loadError, setLoadError] = useState('')
  // editing: null when no form is open; '' for a new policy; the policy's name when editing one.
  const [editing, setEditing] = useState<string | null>(null)
  const [draft, setDraft] = useState<Policy | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const [pick, setPick] = useState<Record<string, boolean>>({})
  const [confirming, setConfirming] = useState<Confirming>(null)
  const [okMsg, setOkMsg] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const open = useRef<string | null>(null)
  open.current = editing

  const load = () => {
    api<AutoState>('api/auto').then(n => { setD(n); setLoadError('') })
      .catch((e: Error) => setLoadError('Could not read the policies: ' + e.message))
  }
  // At once, then every 5 seconds, except while a form is open (a reload would lose what was typed).
  usePoll(() => { if (open.current === null) load() }, 5000)

  const send = (payload: object, after?: () => void): Promise<void> =>
    apiPost<AutoState>('api/auto', payload).then(n => { setD(n); setMsg(null); if (after) after() })
      .catch((e: Error) => { setMsg(e.message) })

  const clean = (p: Policy): Policy => {
    const c: Record<string, unknown> = {}
    Object.keys(d!.defaults).forEach(k => { c[k] = (p as unknown as Record<string, unknown>)[k] })
    return c as unknown as Policy
  }

  const toggle = (p: Policy) => {
    const c = clean(p)
    c.on = !p.on
    if (c.on && c.mode === 'post' && !confirm('Switch on “' + (p.title || p.name) + '”? It will post reviews to ' + autoSummary(p).split(' · ')[0] + ' as you, without asking each time.')) return
    send({ do: 'save', policy: c, old_name: p.name })
  }

  const act = (payload: object, text: string) => {
    send(payload, () => { setPick({}); setConfirming(null); setOkMsg(text) })
  }

  const openPolicy = (p: Policy) => { setEditing(p.name); setDraft(clean(p)); setMsg(null) }
  const newPolicy = () => {
    if (!d) return
    setEditing('')
    setDraft({ ...d.defaults, routine: d.routines[0] || 'default' })
    setMsg(null)
  }
  const cancel = () => { setEditing(null); setDraft(null); setMsg(null) }
  const patch: Patch = changes => setDraft(p => (p ? { ...p, ...changes } : p))

  const save = () => {
    if (!draft) return
    const c = clean(draft)
    if (c.on && c.mode === 'post' && !confirm('Save “' + (c.title || c.name) + '” switched on in Post as me? It will post reviews as you without asking each time.')) return
    setSaving(true)
    send({ do: 'save', policy: c, old_name: editing || null }, () => { setEditing(null); setDraft(null) })
      .then(() => setSaving(false))
  }

  const lead = (
    <>Your standing permission for Foundry to review PRs and MRs that ask for your review, while its server runs (Claude Code open, or <Mono>counsel-review start</Mono> in a terminal).
      A policy says which repositories and authors, which routine, what may be posted and what decision to make. Plain rules, not Claude, decide what is posted:
      each finding at or above your level goes as its own comment. A new policy is off and in draft mode: its reviews wait for you to post them.</>
  )

  let body
  if (loadError) body = <Banner tone="bad">{loadError}</Banner>
  else if (!d) body = <Note>Loading…</Note>
  else {
    body = (
      <>
        {d.claude && !d.claude.ok && <Banner tone="bad">{'Nothing runs yet: ' + d.claude.why + '.'}</Banner>}
        {editing !== null && draft
          ? <PolicyForm d={d} p={draft} editing={!!editing} msg={msg} saving={saving} patch={patch} onCancel={cancel} onSave={save} />
          : (
            <>
              <PolicyList d={d} msg={msg} okMsg={okMsg} pick={pick} setPick={p => { setPick(p); setOkMsg(null) }}
                confirming={confirming} setConfirming={setConfirming}
                onNew={newPolicy} onOpen={openPolicy} onToggle={toggle} act={act} />
              <LogCard d={d} />
            </>
          )}
      </>
    )
  }

  if (PHONE_RO && EMBEDDED) return <NotOnPhone title="Automation" />  // Orchestra's phone page isn't given it

  return (
    <Stack gap={5}>
      <PageHeader title="Automation" subtitle={lead} />
      {body}
    </Stack>
  )
}
