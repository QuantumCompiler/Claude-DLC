import { useContext, useState } from 'react'
import { Badge, Banner, Button, Card, CollapsibleSection, EmptyState, Mono, PageHeader, Select, Stack, TextArea, TextField } from '@ink/react'
import { post } from '../api'
import { Loader } from '../Loader'
import { Project, usePoll } from '../lib'
import { useProjectWords } from '../marked'
import s from './Flavor.module.css'

type Entry = {
  id: string; category: string; text: string; strength: 'rule' | 'lean'; overrides: string | null
  evidence?: string; inherited: boolean; overrides_text: string | null
}
type Suggestion = { id: string; category: string; text: string; strength: 'rule' | 'lean'; scope: string; evidence?: string; count?: number }
type State = {
  scope: string
  categories: { category: string; label: string; entries: Entry[] }[]
  suggestions: Suggestion[]
  digest: string
  chars: number
  settings: { 'flavor.enabled': boolean; 'flavor.max_chars': number }
  projects: { key: string; name: string }[]
  remote: boolean
}
type Values = { text: string; category: string; strength: string }

const STRENGTHS = [{ value: 'lean', label: 'Lean (a preference)' }, { value: 'rule', label: 'Rule (always)' }]

/** The chip that says how strongly an entry binds. */
function Strength({ value }: { value: string }) {
  return <Badge tone={value === 'rule' ? 'accent' : 'neutral'}>{value}</Badge>
}

/** Text, category and strength of one line of flavor; `save` answers whether it was kept. */
function EntryForm({ initial, saveLabel, onSave, onCancel }: {
  initial: Values; saveLabel: string; onSave: (v: Values) => Promise<boolean>; onCancel: () => void
}) {
  const [v, setV] = useState(initial)
  const [busy, setBusy] = useState(false)
  const submit = () => {
    setBusy(true)
    onSave(v).then(ok => { if (!ok) setBusy(false) })
  }
  return (
    <div className={s.form}>
      <TextArea label="Text" rows={3} value={v.text} onChange={e => setV({ ...v, text: e.target.value })}
        hint={`One to three sentences, ${v.text.length} of 400 characters.`} />
      <div className={s.formRow}>
        <TextField label="Category" value={v.category} onChange={e => setV({ ...v, category: e.target.value })}
          hint="ui, architecture, code-style, process, or your own" />
        <Select label="Strength" value={v.strength} options={STRENGTHS} onChange={e => setV({ ...v, strength: e.target.value })} />
      </div>
      <Stack row gap={2} wrap>
        <Button variant="primary" size="s" busy={busy} disabled={busy} onClick={submit}>{saveLabel}</Button>
        <Button variant="quiet" size="s" disabled={busy} onClick={onCancel}>Cancel</Button>
      </Stack>
    </div>
  )
}

export function Flavor() {
  const picked = useContext(Project)
  const [scope, setScope] = useState(picked || 'global')
  const words = useProjectWords()
  const state = usePoll<State>(`api/flavor?scope=${encodeURIComponent(scope)}`)
  const [problem, setProblem] = useState<string | null>(null)
  // what is open for typing: 'add:<category>' (empty category: a new one), 'edit:<id>', 'override:<id>', 'accept:<id>'
  const [open, setOpen] = useState<string | null>(null)

  /** Sends one change; true when it was made, else the reason is shown. */
  function act(action: string, body: Record<string, unknown>): Promise<boolean> {
    return post<State>(`api/flavor/${action}`, { scope, ...body }).then(() => {
      setProblem(null); setOpen(null); state.reload()
      return true
    }, (e: Error) => {
      setProblem('Not saved: ' + e.message)
      return false
    })
  }

  const [imported, setImported] = useState<string | null>(null)

  /** Reads the Claude memory notes (read only) and queues them as suggestions. */
  function importMemory() {
    setImported(null)
    post<{ queued: number; skipped: number }>('api/flavor/import-memory', {}).then(r => {
      setProblem(null)
      setImported(r.queued === 0
        ? `Nothing new to add. ${r.skipped} already known.`
        : `${r.queued} added to Suggestions, ${r.skipped} already known.`)
      state.reload()
    }, (e: Error) => setProblem('Not imported: ' + e.message))
  }

  const switchScope = (next: string) => { setScope(next); setOpen(null); setProblem(null) }

  return (
    <>
      <PageHeader
        title="Flavor"
        subtitle="How you like work done. Orchestra gives it to every session when it starts."
        actions={state.data && !state.data.remote && (
          <>
            <Button variant="quiet" onClick={importMemory}>Import from Claude memory</Button>
            <Button icon="plus" onClick={() => setOpen('add:')}>Add</Button>
          </>
        )}
      />
      <Loader state={state}>
        {d => {
          const ro = d.remote
          const projects = d.projects.some(p => p.key === scope) || scope === 'global' ? d.projects : [...d.projects, { key: scope, name: scope }]
          const where = scope === 'global' ? 'all projects' : 'this project'
          const empty = d.categories.length === 0 && d.suggestions.length === 0
          const addForm = (category: string) => open === `add:${category}` && (
            <EntryForm initial={{ text: '', category, strength: 'lean' }} saveLabel="Add"
              onSave={v => act('add', v)} onCancel={() => setOpen(null)} />
          )
          return (
            <Stack gap={4}>
              <Select label="Scope" value={scope} onChange={e => switchScope(e.target.value)}
                options={[{ value: 'global', label: 'Global (all projects)' }, ...projects.map(p => ({ value: p.key, label: words(p.name, { key: p.key }) }))]}
                hint={scope === 'global' ? 'Applies to every project.' : 'Global entries apply here too; override or switch off any of them for this project.'} />
              {ro && <Banner tone="info">Read only here. Change the flavor on your Mac.</Banner>}
              {problem && <Banner tone="bad">{problem}</Banner>}
              {imported && <Banner tone="info">{imported}</Banner>}

              {d.suggestions.length > 0 && (
                <CollapsibleSection title="Suggestions" count={d.suggestions.length} storageKey="orchestra-flavor:suggestions">
                  <Card>
                    {d.suggestions.map(x => (
                      <div key={x.id} className={s.entry}>
                        {open === `accept:${x.id}` ? (
                          <div className={s.main}>
                            <EntryForm initial={{ text: x.text, category: x.category, strength: x.strength }} saveLabel="Accept"
                              onSave={v => act('accept', { id: x.id, ...v, scope: x.scope })} onCancel={() => setOpen(null)} />
                          </div>
                        ) : (
                          <>
                            <div className={s.main}>
                              <Stack row gap={2} align="center" wrap>
                                <Strength value={x.strength} />
                                <Badge>{x.category}</Badge>
                                <Badge tone="info">{x.scope === 'global' ? 'all projects' : x.scope}</Badge>
                                {(x.count ?? 1) > 1 && <Badge tone="warn">seen {x.count} times</Badge>}
                              </Stack>
                              <span className={s.text}>{x.text}</span>
                              {x.evidence && <span className={s.meta}>Because: {x.evidence}</span>}
                            </div>
                            {!ro && (
                              <div className={s.actions}>
                                <Button variant="primary" size="s" onClick={() => act('accept', { id: x.id, scope: x.scope })}>Accept</Button>
                                <Button size="s" onClick={() => setOpen(`accept:${x.id}`)}>Edit</Button>
                                <Button variant="quiet" size="s" onClick={() => act('dismiss', { id: x.id })}>Dismiss</Button>
                              </div>
                            )}
                          </>
                        )}
                      </div>
                    ))}
                  </Card>
                </CollapsibleSection>
              )}

              {open === 'add:' && <Card>{addForm('')}</Card>}

              {empty && open !== 'add:' && (
                <EmptyState title="Nothing in your flavor yet.">
                  Flavor is how you like work done: your habits and taste, for example “keep the interface compact” or
                  “plain words in errors”. Add a line here, or let Orchestra suggest one when you correct it in a session.
                </EmptyState>
              )}

              {d.categories.map(c => (
                <CollapsibleSection key={c.category} title={c.label} count={c.entries.length} storageKey={`orchestra-flavor:${c.category}`}>
                  <Card>
                    {c.entries.map(e => {
                      const off = !e.text
                      if (open === `edit:${e.id}` || open === `override:${e.id}`) {
                        const override = open.startsWith('override:')
                        return (
                          <div key={e.id} className={s.entry}>
                            <div className={s.main}>
                              <EntryForm initial={{ text: e.text || e.overrides_text || '', category: e.category, strength: e.strength }}
                                saveLabel={override ? 'Override here' : 'Save'}
                                onSave={v => act(override ? 'override' : 'edit', { id: e.id, ...v })} onCancel={() => setOpen(null)} />
                            </div>
                          </div>
                        )
                      }
                      return (
                        <div key={e.id} className={s.entry}>
                          <div className={s.main}>
                            <Stack row gap={2} align="center" wrap>
                              <Strength value={e.strength} />
                              {e.inherited && <Badge tone="info">from all projects</Badge>}
                              {e.overrides && <Badge tone="warn">{off ? 'switched off here' : 'overrides all projects'}</Badge>}
                              <Mono>{e.id}</Mono>
                            </Stack>
                            <span className={off ? `${s.text} ${s.off}` : s.text}>{off ? e.overrides_text || '(an entry that is gone)' : e.text}</span>
                            {e.evidence && <span className={s.meta}>Because: {e.evidence}</span>}
                          </div>
                          {!ro && (
                            <div className={s.actions}>
                              {e.inherited ? (
                                <>
                                  <Button size="s" onClick={() => setOpen(`override:${e.id}`)}>Override</Button>
                                  <Button variant="quiet" size="s" onClick={() => act('switch-off', { id: e.id })}>Switch off here</Button>
                                </>
                              ) : (
                                <>
                                  <Button size="s" onClick={() => setOpen(`edit:${e.id}`)}>Edit</Button>
                                  <Button variant="danger" size="s" onClick={() => act('delete', { id: e.id })}>{e.overrides ? 'Restore' : 'Delete'}</Button>
                                </>
                              )}
                            </div>
                          )}
                        </div>
                      )
                    })}
                    {!ro && (open === `add:${c.category}`
                      ? addForm(c.category)
                      : <div className={s.entry}><Button variant="quiet" size="s" icon="plus" onClick={() => setOpen(`add:${c.category}`)}>Add to {c.label}</Button></div>)}
                  </Card>
                </CollapsibleSection>
              ))}

              <Card>
                <Stack gap={3}>
                  <div className={s.head}>
                    <h3 style={{ margin: 0, fontSize: 'var(--ink-text-m)' }}>Preview</h3>
                    <span className={s.meta}>{d.chars} of {d.settings['flavor.max_chars']} characters, for {where}</span>
                  </div>
                  {!d.settings['flavor.enabled'] && (
                    <Banner tone="warn">Flavor is switched off (<Mono>flavor.enabled</Mono> in Settings), so no session receives this.</Banner>
                  )}
                  {d.digest
                    ? <pre className={s.digest}>{d.digest}</pre>
                    : <span className={s.meta}>Nothing would be sent: the flavor is empty here.</span>}
                </Stack>
              </Card>
            </Stack>
          )
        }}
      </Loader>
    </>
  )
}
