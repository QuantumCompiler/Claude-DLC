import { useEffect, useState, type ReactNode } from 'react'
import { Banner, Button, Card, Diff, Mono, PageHeader, Stack, TextField } from '@ink/react'
import { api, apiPost, PHONE_RO } from '../../api'
import { go } from '../../router'
import { StoreChip } from './Chip'
import { FileSection } from './FileSection'
import { kindNoun, StoreAt } from './meta'
import { Check, DIM, Rows, Status, type Msg } from './parts'
import type { CopyAnswer, DeleteAnswer, FileEntry, InstallAnswer, ItemAnswer, UpdateAnswer } from './types'

/** One store item: what it is, what installing or updating writes (read first), and Update, Remove and Copy. */
function Loaded({ kind, name, reload }: { kind: string; name: string; reload: () => void }) {
  const [d, setD] = useState<ItemAnswer | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [msg, setMsg] = useState<Msg | null>(null)
  const [force, setForce] = useState(false)
  const [also, setAlso] = useState<string[]>([])
  const [copy, setCopy] = useState('')

  useEffect(() => {
    let current = true
    api<ItemAnswer>('api/store/item?kind=' + kind + '&name=' + encodeURIComponent(name))
      .then(x => { if (current) setD(x) }).catch((e: Error) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [kind, name])

  const fail = (e: Error) => { setBusy(''); setMsg({ text: e.message, tone: 'bad' }) }
  const act = <T,>(key: string, path: string, body: unknown, done: (x: T) => void) => {
    setBusy(key); setMsg({ text: 'Working…', tone: 'work' })
    apiPost<T>('api/store/' + path, body).then(done).catch(fail)
  }

  const back = <div><a href="#/store">← Store</a></div>
  if (error) return <Stack gap={5}>{back}<Card><Banner tone="bad">{error}</Banner></Card></Stack>
  if (!d) return <Stack gap={5}>{back}<Card><span style={DIM}>Reading it from the store…</span></Card></Stack>

  const it = d.item
  const single: FileEntry[] = [{ kind, name, version: it.version, author: it.author, text: d.text, about: d.about }]
  const extra = d.plan ? d.plan.slice(1) : []
  const names = (action: string) => extra.filter(p => p.action === action).map(p => p.name)
  const rm = d.removal || { used_by: [], came_with: [] }

  const rows: [string, ReactNode][] = [['What', <>{kindNoun(kind)} · <Mono>{name}</Mono></>]]
  if (it.summary) rows.push([kind === 'skill' ? 'Applies to' : 'Notes', it.summary])
  rows.push(['By', it.author || '—'])
  rows.push(['Version', <><Mono>{it.version}</Mono>{it.installed && it.installed_version !== it.version && <> (you have <Mono>{it.installed_version}</Mono>)</>}</>])
  rows.push(['Needs', <><Mono>{'Foundry ' + it.min_plugin}</Mono> or later{it.too_new && ' — this is older; update the plugin first'}</>])
  rows.push(['From', <><StoreAt commit={d.commit} />, checked against its <Mono>sha256</Mono></>])
  if (it.with) rows.push(['Came with', <Mono>{it.with}</Mono>])
  if (kind === 'routine' && it.requires) {
    rows.push(['Runs', (
      <Stack row gap={2} wrap>
        {it.requires.map(n => <a key={n} href={'#/reviews/routines/skill/' + encodeURIComponent(n)}><Mono>{n}</Mono></a>)}
      </Stack>
    )])
  }

  let note: ReactNode = null
  let install: ReactNode = null
  let filesTitle = 'The file in the store'
  if (!it.installed && d.refused) {
    note = <Banner tone="bad">{'Can’t install it: ' + d.refused + '.'}</Banner>
  } else if (!it.installed && d.plan) {
    const plan = d.plan
    const parts: string[] = []
    if (plan[0].replaces) parts.push('It replaces your own ' + kindNoun(kind) + ' ' + plan[0].replaces + ', which goes to the trash folder (nothing is erased).')
    if (names('install').length) parts.push('It installs the review skills it needs that you don’t have: ' + names('install').join(', ') + '.')
    if (names('update').length) parts.push('It updates ' + names('update').join(', ') + ' to the store’s newer version.')
    if (names('replace').length) parts.push('It replaces your own ' + names('replace').join(', ') + ' (by the same author) with the store’s; yours go to the trash folder.')
    note = (
      <Stack gap={2}>
        <span style={DIM}>{'Read what will be installed. ' + (parts.join(' ') || 'Installing writes this one file.')}</span>
        {(d.kept || []).map(k => <span key={k} style={DIM}>{'Kept as it is: ' + k + '.'}</span>)}
      </Stack>
    )
    filesTitle = 'What installing writes'
    const go1 = () => act<InstallAnswer>('install', 'install', { kind, name, commit: d.commit }, x => {
      if (kind !== 'routine') return reload()
      sessionStorage.setItem('cr-flash', 'Installed ' + name + (extra.length ? ' and ' + extra.map(p => p.name).join(', ') : '')
        + (x.trashed && x.trashed.length ? '; what it replaced is in the trash folder' : '')
        + (x.default_routine ? '. It’s now the default routine.' : '.'))
      go('#/reviews/routines/routine/' + encodeURIComponent(name))
    })
    install = (
      <Button variant="primary" disabled={busy === 'install'} busy={busy === 'install'} onClick={go1}>
        {extra.length ? 'I’ve read them: install ' + plan.length + ' files' : 'I’ve read it: install'}
      </Button>
    )
  }

  let update: ReactNode = null
  let changes: ReactNode = null
  let installedFoot: ReactNode = null
  if (it.installed) {
    filesTitle = it.update ? 'The store’s new version' : 'The file in the store'
    if (it.update) {
      changes = (
        <Stack gap={3}>
          <h3>{'What changed in ' + it.version}</h3>
          {d.diff && <Diff text={d.diff} label={'What changed in ' + it.version}/>}
          {!PHONE_RO && it.edited && <Check checked={force} onChange={setForce}>You edited this file. Replace your edits with the store’s version</Check>}
        </Stack>
      )
      update = (
        <Button variant="primary" disabled={busy === 'update'} busy={busy === 'update'}
          onClick={() => act<UpdateAnswer>('update', 'update', { target: kind + '/' + name, commit: d.commit, force }, x => {
            if (!x.updated) { setBusy(''); setMsg({ text: (x.refused || []).join('; ') || 'Nothing was updated.', tone: 'bad' }); return }
            reload()
          })}>
          {'Update to ' + it.version}
        </Button>
      )
    }
    const remove = () => {
      if (kind === 'skill' && rm.used_by.length) {
        // Through Delete, which takes it out of the routines that use it first, all or nothing.
        setBusy('remove'); setMsg({ text: 'Working…', tone: 'work' })
        apiPost<DeleteAnswer>('api/manage/delete', { kind, name })
          .then(x => { sessionStorage.setItem('cr-flash', name + ': ' + x.how + '.'); go('#/reviews/routines') }).catch(fail)
        return
      }
      act('remove', 'remove', { kind, name, force: false, with_skills: also }, () => go('#/store'))
    }
    installedFoot = (
      <>
        {rm.used_by.length > 0 && (
          <span style={DIM}>
            Used by {rm.used_by.map((n, i) => <span key={n}>{i > 0 && ', '}<Mono>{n}</Mono></span>)}. Removing it takes it out of {rm.used_by.length === 1 ? 'that routine' : 'those routines'} too.
          </span>
        )}
        {rm.came_with.map(n => (
          <Check key={n} checked={also.includes(n)} onChange={on => setAlso(on ? [...also, n] : also.filter(x => x !== n))}>
            Also remove <Mono>{n}</Mono>, which came with it and nothing else uses
          </Check>
        ))}
        <Stack row gap={2} align="end" wrap>
          {update}
          <Button disabled={busy === 'remove'} busy={busy === 'remove'} onClick={remove}>Remove</Button>
          <TextField aria-label="Name of your copy" mono placeholder={'my-' + name} value={copy} onChange={e => setCopy(e.target.value)} />
          <Button disabled={busy === 'copy'} busy={busy === 'copy'}
            onClick={() => act<CopyAnswer>('copy', 'copy', { kind, name, new: copy.trim() || ('my-' + name) }, x => {
              setBusy(''); setMsg({ text: 'Copied to ' + x.to + '. It’s yours to change; the store’s stays as it is.', tone: 'ok' })
            })}>
            Copy to mine
          </Button>
        </Stack>
      </>
    )
  }

  return (
    <Stack gap={5}>
      {back}
      <PageHeader title={it.title && it.title !== name ? it.title : <Mono>{name}</Mono>} actions={<StoreChip item={it} />} />
      <Card>
        <Stack gap={3}>
          <Rows rows={rows} />
          {note}
          {changes}
        </Stack>
      </Card>
      {d.plan && !it.installed && !d.refused ? <FileSection title={filesTitle} plan={d.plan} /> : null}
      {it.installed || !d.plan ? <FileSection title={filesTitle} plan={single} /> : null}
      <Stack gap={2}>
        {!PHONE_RO && installedFoot}
        {!PHONE_RO && install && <div>{install}</div>}
        <Status msg={msg} />
      </Stack>
    </Stack>
  )
}

export function StoreDetail({ kind, name }: { kind: string; name: string }) {
  const [n, setN] = useState(0)
  return <Loaded key={n} kind={kind} name={name} reload={() => setN(n + 1)} />
}
