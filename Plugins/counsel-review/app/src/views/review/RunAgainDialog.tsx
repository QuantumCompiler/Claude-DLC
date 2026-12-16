import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { Banner, Button, Dialog, Grid, Mono, Segmented, Select, Stack } from '@ink/react'
import { api, postEvent } from '../../api'
import { AttachField } from '../../components/AttachField'
import { go } from '../../router'
import type { AttachItem } from '../routines/types'
import { CHECK } from '../routines/shared'
import { DIM, ERR, SPACER } from './shared'
import type { Review } from './types'

/** What GET /api/review/rerun answers: what ran last time and the choices open now. */
interface Rerun {
  routine: string
  routines: string[]
  skills?: string[]
  ran: string[]
  all_skills: { name: string; applies: string }[]
  context: AttachItem[]
  last_others?: string
  previous: { findings: number; judged: number; reports: number; posts: number }
  others: { possible?: boolean; known?: number; why_not?: string }
}

/** The choices made in the dialog; left alone, they are last time's. */
interface Choices {
  how: 'routine' | 'skills'
  routine: string
  gone: string | null
  skills: string[]
  carry: boolean
  others: string
  ctx: AttachItem[]
}

const HEAD: CSSProperties = { margin: 0, fontSize: 'var(--ink-text-m)', fontWeight: 'var(--ink-weight-strong)' }
const plural = (n: number, word: string): string => n + ' ' + word + (n === 1 ? '' : 's')

function Section({ title, help, children }: { title: string; help?: ReactNode; children: ReactNode }) {
  return (
    <Stack gap={2}>
      <h3 style={HEAD}>{title}</h3>
      {help && <span style={DIM}>{help}</span>}
      {children}
    </Stack>
  )
}

/** The dialog's content: loads the options, holds the choices, starts the review. */
function RunAgain({ r, onClose }: { r: Review; onClose: () => void }) {
  const [o, setO] = useState<Rerun | null>(null)
  const [ch, setCh] = useState<Choices | null>(null)
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')
  const [starting, setStarting] = useState(false)

  useEffect(() => {
    let current = true
    api<Rerun>('api/review/rerun?id=' + encodeURIComponent(r.run_id)).then(d => {
      if (!current) return
      const gone = d.routines.indexOf(d.routine) < 0
      setO(d)
      setCh({
        how: d.skills ? 'skills' : 'routine', routine: gone ? 'default' : d.routine, gone: gone ? d.routine : null,
        skills: (d.skills || d.ran).slice(), carry: false, others: d.last_others || '',
        ctx: d.context.map(c => ({ path: c.path, kind: c.kind })),
      })
    }).catch((e: Error) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [r.run_id])

  if (error) {
    return (
      <Stack gap={3}>
        <Banner tone="bad">{error}</Banner>
        <Stack row gap={2}><span style={SPACER} /><Button onClick={onClose}>Close</Button></Stack>
      </Stack>
    )
  }
  if (!o || !ch) return <span style={DIM}>Loading…</span>

  const set = (change: Partial<Choices>) => { setMsg(''); setCh({ ...ch, ...change }) }
  const changes = (): string[] => {
    const out: string[] = []
    const lastSkills = (o.skills || o.ran).slice().sort().join(',')
    if (ch.how === 'routine' && (ch.routine !== o.routine || o.skills)) out.push('routine ' + ch.routine)
    if (ch.how === 'skills' && ch.skills.slice().sort().join(',') !== lastSkills) out.push(ch.skills.length + ' skills picked')
    if (ch.carry) out.push('this review carried over')
    const lastCtx = o.context.map(c => c.path).sort().join('|')
    const nowCtx = ch.ctx.map(c => c.path).sort().join('|')
    if (lastCtx !== nowCtx) out.push('context changed')
    if (ch.others !== (o.last_others || '')) out.push(ch.others === 'judge' ? 'judge others’ comments' : ch.others === 'read' ? 'read others’ comments' : 'others’ comments left out')
    return out
  }
  const c = changes()
  const p = o.previous
  const has = !!(p.findings || p.reports || p.posts)

  const start = () => {
    if (ch.how === 'skills' && !ch.skills.length) { setMsg('Pick at least one skill.'); return }
    setStarting(true)
    const diffOnly = !!r.inputs.diff_only
    const cloned = !diffOnly && !!r.inputs.clone
    const at = Date.now()  // before the server prepares the run, so its card replaces this one
    postEvent({
      kind: 'start_review', mode: r.inputs.mode, target: r.inputs.target || '', routine: ch.routine,
      base: r.inputs.mode === 'self' ? (r.base || '') : '',
      repo: diffOnly || cloned || r.same_repo ? '' : (r.repo_root || ''), diff: diffOnly, save: false,
      clone: cloned, keep_clone: cloned && !!(r.inputs.clone && r.inputs.clone.keep),
      context: ch.ctx.map(x => x.path),
      skills: ch.how === 'skills' ? ch.skills : [], from: r.run_id, carry: ch.carry, others: ch.others,
    }).then(() => {
      sessionStorage.setItem('cr-starting', JSON.stringify({ at, title: r.what.title, subtitle: r.what.subtitle || '' }))
      onClose()
      go('#/reviews')
    }).catch((e: Error) => { setStarting(false); setMsg('Not started: ' + e.message) })
  }

  return (
    <Stack gap={4}>
      <span style={DIM}>{r.what.title + (r.what.subtitle ? ' — ' + r.what.subtitle : '') + '. Anything you leave as it is runs as it did last time.'}</span>

      <Section title="What runs">
        <Segmented label="What runs" value={ch.how} onChange={v => set({ how: v as Choices['how'] })}
          options={[{ value: 'routine', label: 'A routine' }, { value: 'skills', label: 'Pick skills' }]} />
        {ch.how === 'routine' ? (
          <>
            <Select aria-label="Routine" value={ch.routine} onChange={e => set({ routine: e.target.value })}
              options={o.routines.map(n => ({ value: n, label: n + (n === o.routine ? ' (last time)' : '') }))} />
            {ch.gone && <span style={ERR}>{'The routine it used last time, ' + ch.gone + ', no longer exists; pick another, or pick skills.'}</span>}
            <span style={DIM}>{'Last time ran: ' + (o.ran.length ? o.ran.join(', ') : 'no skills') + '.'}</span>
          </>
        ) : (
          <>
            <Grid min="16rem" gap={2}>
              {o.all_skills.map(k => {
                const ran = o.ran.indexOf(k.name) >= 0
                return (
                  <label key={k.name} style={{ display: 'flex', gap: 'var(--ink-space-2)', alignItems: 'flex-start', cursor: 'pointer' }}>
                    <input type="checkbox" style={CHECK} checked={ch.skills.indexOf(k.name) >= 0}
                      onChange={e => set({ skills: e.target.checked ? ch.skills.concat(k.name) : ch.skills.filter(n => n !== k.name) })} />
                    <span>
                      <strong>{k.name + (ran ? ' ·' : '')}</strong>
                      {ran && <span style={DIM}>{' ran last time'}</span>}
                      <div style={DIM}>{k.applies}</div>
                    </span>
                  </label>
                )
              })}
            </Grid>
            <span style={DIM}>The routine <Mono>{ch.routine}</Mono> still sets the hunter, the minimum level and its notes.</span>
          </>
        )}
      </Section>

      <Section title="More context">
        <label style={{ display: 'flex', gap: 'var(--ink-space-2)', alignItems: 'flex-start', opacity: has ? undefined : 0.6, cursor: has ? 'pointer' : 'default' }}>
          <input type="checkbox" style={CHECK} checked={ch.carry} disabled={!has} onChange={e => set({ carry: e.target.checked })} />
          <span>
            <strong>Carry this review over</strong>
            <div style={DIM}>
              {has
                ? 'The reviewers get its ' + plural(p.findings, 'finding') + ' with your ' + plural(p.judged, 'call') +
                  (p.reports ? ', its latest report' : '') + (p.posts ? ' and what was posted, with the replies' : '') + ', so they check what still holds and skip what you marked not valid.'
                : 'This review has no findings, reports or posts to carry over.'}
            </div>
          </span>
        </label>
        <span style={DIM}>Extra folders and files (last time’s are kept unless you remove them):</span>
        <AttachField compact={false} items={ch.ctx} onChange={ctx => set({ ctx })} start={r.repo_root || ''} />
      </Section>

      <Section title="Other people’s comments"
        help={o.others.possible
          ? 'What others said on the PR/MR, read from it when the review starts' +
            (o.others.known ? ' (' + plural(o.others.known, 'comment') + ' when this review ran)' : '') + '. Your own comments are left out.'
          : 'Not available: ' + o.others.why_not + '.'}>
        {o.others.possible && (
          <>
            <Segmented label="Other people’s comments" value={ch.others} onChange={v => set({ others: v })}
              options={[{ value: '', label: 'Leave them out' }, { value: 'read', label: 'Read as context' }, { value: 'judge', label: 'Read and judge each' }]} />
            {ch.others === 'judge' && <span style={DIM}>A judge checks each comment against the code: valid, partly valid, not valid, or unclear, with its reason. The verdicts show on the new review’s page.</span>}
            {ch.others === 'read' && <span style={DIM}>The reviewers won’t repeat what was already said, and build on it only with something new.</span>}
          </>
        )}
      </Section>

      <Stack gap={2}>
        <span style={DIM}>{c.length ? 'Changes: ' + c.join(' · ') + '.' : 'Nothing changed: it runs as it did last time.'}</span>
        {msg && <span role="status" style={ERR}>{msg}</span>}
        <Stack row gap={2} align="center">
          <span style={SPACER} />
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={starting} disabled={starting} onClick={start}>Start review</Button>
        </Stack>
      </Stack>
    </Stack>
  )
}

/** The Run again dialog, opened by the head's "Run again…": the routine or skills picked by hand, what to carry over
 *  from this review, more context, and other people's PR/MR comments (read, or judged). Left alone, it runs as last time. */
export function RunAgainDialog({ r, open, onClose }: { r: Review; open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onClose={onClose} title="Run again">
      <RunAgain r={r} onClose={onClose} />
    </Dialog>
  )
}
