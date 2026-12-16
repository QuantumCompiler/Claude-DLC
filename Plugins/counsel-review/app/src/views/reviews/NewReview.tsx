import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Badge, Banner, Button, Card, FooterBar, Mono, PageHeader, Segmented, Select, Stack, TextField } from '@ink/react'
import { api, postEvent } from '../../api'
import { AttachField } from '../../components/AttachField'
import { shortPath } from '../../lib'
import { go } from '../../router'
import { Starter } from '../home/Starter'
import type { StarterAnswer } from '../home/types'
import { CHECK, DIM } from '../routines/shared'
import type { AttachItem } from '../routines/types'
import { FolderPicker } from './FolderPicker'
import type { KnownRepo, KnownRepos, Overview, PrInfo, RepoInfo } from './types'

const OTHER = '__other__'
const NONE = '__none__'
const DIFF = '__diff__'

const LABEL = { fontSize: 'var(--ink-text-s)', fontWeight: 'var(--ink-weight-strong)', color: 'var(--ink-text-dim)' } as const
const BAD = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-bad)' } as const

const repoLabel = (r: KnownRepo): string => r.name + (r.current ? ' (this conversation’s)' : '') + ' · ' + shortPath(r.root)

/** A labelled row of the form, for a control that has no label of its own. */
function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Stack gap={2} role="group" aria-label={label}>
      <span style={LABEL}>{label}</span>
      {children}
    </Stack>
  )
}

/** The repository's folder typed in: it is read when the field is left or Enter is pressed after a change. */
function OtherPath({ value, onText, onRead }: { value: string; onText: (v: string) => void; onRead: (v: string) => void }) {
  const was = useRef(value)
  const read = () => { if (value !== was.current) { was.current = value; onRead(value.trim()) } }
  return (
    <div style={{ flex: 1 }}>
      <TextField mono value={value} placeholder="The repository’s folder, like ~/code/billing-service" aria-label="The repository’s folder"
        onFocus={() => { was.current = value }}
        onChange={e => onText(e.target.value)} onBlur={read}
        onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); read() } }} />
    </div>
  )
}

/** New Review: self (my branch) or peer (a PR or MR), the repository or local copy, the routine and extra context; Start review sends it to the conversation. */
export function NewReview() {
  const [starter, setStarter] = useState<StarterAnswer | null>(null)
  const [routines, setRoutines] = useState<string[] | null>(null)
  const [loadError, setLoadError] = useState('')
  const [mode, setMode] = useState<'self' | 'peer'>('self')
  const [target, setTarget] = useState(() => sessionStorage.getItem('cr-review-target') || '')  // from "Waiting for your review"
  const [asked] = useState(target)
  const [wantRoutine] = useState(() => sessionStorage.getItem('cr-routine') || '')
  const [routine, setRoutine] = useState('default')
  const [base, setBase] = useState('')
  const [save, setSave] = useState(false)
  const [context, setContext] = useState<AttachItem[]>([])
  // The known repositories; the one this conversation is in; the picked one, the typed one; its details or an error.
  const [repos, setRepos] = useState<KnownRepo[]>([])
  const [current, setCurrent] = useState<string | null>(null)
  const [pick, setPick] = useState('')
  const [other, setOther] = useState('')
  const [repo, setRepo] = useState<RepoInfo | null>(null)
  const [repoErr, setRepoErr] = useState('')
  const [pr, setPr] = useState<PrInfo | null>(null)
  const [prErr, setPrErr] = useState('')
  const [copy, setCopy] = useState(DIFF)
  const [keepClone, setKeepClone] = useState(false)
  const [browsing, setBrowsing] = useState(false)
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)

  const noCopy = copy === DIFF || copy === NONE
  const live = useRef({ copy, current, other })
  live.current = { copy, current, other }
  const repoSeq = useRef(0)
  const prTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  function loadRepo(path: string | null) {
    const mine = ++repoSeq.current
    setRepo(null); setRepoErr('')
    if (!path) return
    api<RepoInfo>('/api/repo?path=' + encodeURIComponent(path)).then(d => {
      if (mine !== repoSeq.current) return
      setRepo(d); setBase(d.base || '')
    }).catch((e: Error) => { if (mine === repoSeq.current) setRepoErr(e.message) })
  }

  /** The PR or MR link, read 300 ms after it stops changing. */
  function readLink(link: string) {
    clearTimeout(prTimer.current)
    const t = link.trim()
    if (!t) { setPr(null); setPrErr(''); return }
    prTimer.current = setTimeout(() => {
      api<PrInfo>('/api/pr?link=' + encodeURIComponent(t)).then(d => {
        setPr(d); setPrErr('')
        const now = live.current
        const none = now.copy === DIFF || now.copy === NONE
        // The diff only, unless a copy was picked; a bare number names no repository, so it needs a local copy.
        if (!d.repo) {
          if (none) { setCopy(now.current || OTHER); loadRepo(now.current) }
        } else if (none) setRepo(null)
        else loadRepo(now.copy === OTHER ? now.other : now.copy)
      }).catch((e: Error) => { setPr(null); setPrErr(e.message) })
    }, 300)
  }
  useEffect(() => () => clearTimeout(prTimer.current), [])

  useEffect(() => {
    let alive = true
    api<StarterAnswer>('/api/starter').then(d => { if (alive && d.needed) setStarter(d) }).catch(() => {})
    Promise.all([api<Overview>('/api/overview'), api<KnownRepos>('/api/repos')]).then(([o, known]) => {
      if (!alive) return
      sessionStorage.removeItem('cr-routine')
      sessionStorage.removeItem('cr-review-target')
      const list = o.routines.length ? o.routines : ['default']
      const d = o.defaults
      setRoutines(list)
      setRoutine(wantRoutine && list.includes(wantRoutine) ? wantRoutine : list.includes(d.routine || '') ? (d.routine as string) : 'default')
      const m = asked ? 'peer' : d.mode === 'peer' ? 'peer' : 'self'
      setMode(m)
      setRepos(known.repos); setCurrent(known.current)
      const first = known.current || (known.repos[0] && known.repos[0].root) || OTHER
      setPick(first)
      setBrowsing(first === OTHER)
      if (m === 'self' && first !== OTHER) loadRepo(first)
      if (asked) readLink(asked)
    }).catch((e: Error) => { if (alive) setLoadError(e.message) })
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // A message under the form goes when the form changes.
  useEffect(() => { setMsg('') }, [mode, target, routine, base, context, pick, other, repo, repoErr, pr, prErr, copy, keepClone, browsing])

  /** A local copy that is of another repository than the link's. */
  function mismatch(): string {
    if (mode !== 'peer' || !pr || !pr.repo || noCopy || !repo) return ''
    const same = (repo.remote || '').toLowerCase() === pr.repo.toLowerCase() && (repo.host || '').toLowerCase() === (pr.host || '').toLowerCase()
    return same ? '' : shortPath(repo.root) + ' is a copy of ' + (repo.remote || 'no remote') + ', not ' + pr.repo + '. Pick its own copy, or none.'
  }
  function problem(): string {
    if (mode === 'self') return repo ? '' : repoErr || 'Pick the repository to review.'
    if (!target.trim()) return 'Paste the PR or MR link.'
    if (!pr) return prErr || 'Reading the link…'
    if (noCopy) return pr.repo ? '' : 'A PR or MR number needs a local copy; or paste its link.'
    if (!repo) return repoErr || 'Pick the local copy.'
    return mismatch()
  }

  const start = () => {
    const p = problem()
    if (p) { setMsg(p); return }
    setBusy(true)
    const clone = mode === 'peer' && copy === NONE
    const diff = mode === 'peer' && copy === DIFF
    const root = clone || diff || !repo || repo.root === current ? '' : repo.root
    postEvent({
      kind: 'start_review', mode, target: mode === 'peer' ? target.trim() : '', routine,
      base: mode === 'self' && repo && base !== repo.base ? base : '', repo: root, clone, keep_clone: clone && keepClone, diff, save,
      context: context.map(c => c.path),
    }).then(() => { go('#/reviews') }).catch((e: Error) => { setBusy(false); setMsg('Not started: ' + e.message) })
  }

  const changeMode = (v: string) => {
    const m = v === 'peer' ? 'peer' : 'self'
    setMode(m); setBrowsing(false)
    if (m === 'self') { setCopy(DIFF); loadRepo(pick === OTHER ? other : pick) }
    else if (target.trim()) readLink(target)
    else setRepo(null)
  }

  /** The repository row: a known repository, or another folder typed or browsed to. */
  function repoRow(label: string, options: { value: string; label: string; disabled?: boolean }[], value: string, onPick: (v: string) => void, help?: string) {
    return (
      <Stack gap={2}>
        <Select label={label} value={value} options={options} onChange={e => onPick(e.target.value)} />
        {value === OTHER && (
          <>
            <Stack row gap={2} align="center">
              <OtherPath value={other} onText={setOther} onRead={loadRepo} />
              <Button onClick={() => setBrowsing(!browsing)}>Browse…</Button>
            </Stack>
            {browsing && (
              <FolderPicker start={other || (current ? current.replace(/\/[^/]+$/, '') : '')} onPick={path => {
                setBrowsing(false)
                if (path) { setOther(path); loadRepo(path) }
              }} />
            )}
          </>
        )}
        {help && <span style={DIM}>{help}</span>}
        {repoErr && (value === OTHER || value === pick || value === copy) && <span style={BAD}>{repoErr}</span>}
      </Stack>
    )
  }

  const known = repos.map(r => ({ value: r.root, label: repoLabel(r) }))
  const forge = pr ? (pr.kind === 'gitlab' ? 'GitLab' : pr.kind === 'github' ? 'GitHub' : 'GitHub or GitLab') : ''
  const peerHint: ReactNode = !pr
    ? 'Paste the PR or MR link. A number alone (482, !97) works with a local copy.'
    : (
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--ink-space-2)', flexWrap: 'wrap' }}>
        <Badge>{forge}</Badge>
        {pr.repo && <Mono>{(pr.host && pr.host !== 'github.com' && pr.host !== 'gitlab.com' ? pr.host + '/' : '') + pr.repo}</Mono>}
        <Mono>{(pr.kind === 'gitlab' ? 'MR !' : 'PR #') + pr.number}</Mono>
      </span>
    )

  const bad = mismatch()
  const bare = !!pr && !pr.repo
  const listed = new Set((pr && pr.copies || []).map(c => c.root))
  const copyOptions = [
    { value: DIFF, label: 'Git Diff Only', disabled: bare },
    { value: NONE, label: 'None: clone the repository for this review', disabled: bare },
    ...(pr && pr.copies || []).map(c => ({ value: c.root, label: repoLabel(c) + ' (matches the link)' })),
    ...repos.filter(c => !listed.has(c.root)).map(c => ({ value: c.root, label: repoLabel(c) })),
    { value: OTHER, label: 'Another folder…' },
  ]
  const copyHelp = copy === DIFF
    ? 'Nothing is downloaded but the PR’s diff. Reviewers see the changed lines and the lines around them, and nothing else of the repository; a local copy gives them more context.'
    : copy === NONE
      ? 'Reviewers get the whole repository, not just the diff: a fresh clone is made for this review in counsel-review’s data folder. Your own copy is never touched.'
      : 'Reviewers read your copy of the code (your CLAUDE.md, your setup). The PR is checked out on the side; your checkout is never touched.'

  let baseOptions: { value: string; label: string }[] = []
  if (repo) {
    baseOptions = repo.branches.filter(b => b !== repo.branch).map(b => ({ value: b, label: b + (b === repo.base ? ' (default)' : '') }))
    if (repo.base && !repo.branches.includes(repo.base)) baseOptions.unshift({ value: repo.base, label: repo.base + ' (default)' })
    if (!baseOptions.length) baseOptions = [{ value: '', label: 'No other branch here' }]
  }

  return (
    <Stack gap={5}>
      <div><a href="#/reviews">← Reviews</a></div>
      <PageHeader title="New Review" subtitle="The review runs in your Claude Code conversation; it shows up under Reviews as it goes." />
      {starter && <Starter starter={starter} primary={false} />}
      {loadError && <Banner tone="bad">{'Could not read the defaults: ' + loadError}</Banner>}
      {!loadError && !routines && <Card><span style={DIM}>Loading…</span></Card>}
      {routines && (
        <Card>
          <Stack gap={4}>
            <Row label="Review">
              <Segmented label="Review" value={mode} onChange={changeMode}
                options={[{ value: 'self', label: 'My branch (local)' }, { value: 'peer', label: 'A PR or MR' }]} />
            </Row>

            {mode === 'self' ? (
              <>
                {repoRow('Repository', known.concat([{ value: OTHER, label: 'Another folder…' }]), pick, v => {
                  setPick(v); setBrowsing(v === OTHER && !other)
                  loadRepo(v === OTHER ? other : v)
                })}
                {repo && (
                  <>
                    <span style={DIM}>
                      {'Reviews the branch checked out there: '}<Mono>{repo.branch || '(none)'}</Mono>
                      {repo.ahead !== null && repo.ahead !== undefined && ', ' + repo.ahead + ' commit' + (repo.ahead === 1 ? '' : 's') + ' ahead of ' + (base || repo.base)}
                      {repo.uncommitted && ', with its uncommitted changes'}{'.'}
                    </span>
                    <Select label="Compare with" value={base} options={baseOptions} onChange={e => setBase(e.target.value)}
                      hint="Your branch’s changes since it left this branch are reviewed." />
                  </>
                )}
                {!repo && !repoErr && (pick !== OTHER || other) && <span style={DIM}>Reading the repository…</span>}
              </>
            ) : (
              <>
                <TextField label="PR or MR" mono value={target} placeholder="https://github.com/owner/repo/pull/482"
                  onChange={e => { setTarget(e.target.value); readLink(e.target.value) }}
                  hint={peerHint} error={prErr || undefined} />
                {repoRow('Local copy', copyOptions, copy, v => {
                  setCopy(v); setBrowsing(v === OTHER && !other)
                  if (v === NONE || v === DIFF) { setRepo(null); setRepoErr('') } else loadRepo(v === OTHER ? other : v)
                }, copyHelp)}
                {copy === NONE && (
                  <Stack gap={2}>
                    <Row label="After the review">
                      <Segmented label="After the review" value={keepClone ? 'keep' : 'delete'} onChange={v => setKeepClone(v === 'keep')}
                        options={[{ value: 'delete', label: 'Delete the clone' }, { value: 'keep', label: 'Keep it' }]} />
                    </Row>
                    <span style={DIM}>Posting and Run again work either way. A kept clone can be deleted later from the review’s page.</span>
                  </Stack>
                )}
                {bad && <span style={BAD}>{bad}</span>}
              </>
            )}

            <Select label="Routine" value={routine} options={routines.map(n => ({ value: n, label: n }))} onChange={e => setRoutine(e.target.value)} />
            <Row label="Extra context">
              <AttachField compact={false} items={context} onChange={setContext} start={(repo && repo.root) || current || ''} />
            </Row>
            <span style={DIM}>The findings open here when the review is done. Then you choose them, generate a report, and export it as Markdown or post it to the PR/MR.</span>
            <label style={{ display: 'flex', alignItems: 'center', gap: 'var(--ink-space-2)' }}>
              <input type="checkbox" style={CHECK} checked={save} onChange={e => setSave(e.target.checked)} />
              Save mode and routine as my defaults
            </label>
          </Stack>
        </Card>
      )}
      {routines && (
        <FooterBar>
          <span role="status" style={{ marginRight: 'auto', color: 'var(--ink-bad)' }}>{msg}</span>
          <Button variant="primary" disabled={busy} busy={busy} onClick={start}>Start review</Button>
        </FooterBar>
      )}
    </Stack>
  )
}
