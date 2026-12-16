import { Banner, Button, Card, FooterBar, Mono, Segmented, Select, Stack, TextField, Toggle } from '@ink/react'
import { AuthorPicker } from './AuthorPicker'
import { FormRow, MultiChoice, Note, TextArea, YesNo } from './controls'
import { PostingRows } from './PostingRows'
import { RepoPicker } from './RepoPicker'
import type { AutoState, Patch, Policy } from './types'

const num = (v: string): number | '' => (v === '' ? '' : Number(v))

/** The open policy form. `data-editing` tells the shell not to reload the page while it is open. */
export function PolicyForm({ d, p, editing, msg, saving, patch, onCancel, onSave }: {
  d: AutoState
  p: Policy
  editing: boolean
  msg: string | null
  saving: boolean
  patch: Patch
  onCancel: () => void
  onSave: () => void
}) {
  const sigNote = p.sign === 'settings'
    ? (d.signature_default ? 'Under each comment: “' + d.signature_default + '” (Settings).' : 'Settings has no signature, so none goes.')
    : p.sign === 'own' ? 'Under each comment, in place of the one in Settings.' : 'No signature under the comments.'

  return (
    <div data-editing>
      <Stack gap={4}>
        <h2>{editing ? 'Edit ' + (p.title || p.name) : 'New policy'}</h2>
        {msg && <Banner tone="bad">{msg}</Banner>}

        <Card title="Policy parameters">
          <Stack gap={4}>
            <TextField mono label="Name" type="text" maxLength={48} placeholder="billing-auto" value={p.name}
              onChange={e => patch({ name: e.target.value })}
              hint={<>Lowercase letters, digits and dashes. The file is <Mono>{'auto/' + (p.name || '<name>') + '.toml'}</Mono> in Counsel Review’s data folder, never in a repository.</>} />
            <TextField label="Title" type="text" maxLength={100} placeholder="Billing service, team PRs" value={p.title}
              onChange={e => patch({ title: e.target.value })} />
            <FormRow label="Repositories" hint="host/owner/name, or paste a link to the repository or one of its PRs, and press Enter.">
              <RepoPicker repos={p.repos} onChange={repos => patch({ repos })} />
            </FormRow>
            <FormRow label="Authors"
              hint="Only PRs/MRs by these people. None: anyone who asks you. Search by username, or by email (matched to the PR’s author account or its commits). Your own are never reviewed automatically.">
              <AuthorPicker authors={p.authors} repos={p.repos} onChange={authors => patch({ authors })} />
            </FormRow>
            <FormRow label="Drafts">
              <YesNo label="Drafts" value={p.skip_drafts} yes="Skip them" no="Review them too" onChange={skip_drafts => patch({ skip_drafts })} />
            </FormRow>
            <FormRow label="Review again when"
              hint="A request it already reviewed gets a fresh review when the author asks for your review again, when an approval you posted is dismissed, reset or withdrawn, or when its head commit changes. None: once per request.">
              <MultiChoice label="Review again when" values={p.review_again || []}
                options={[{ value: 'rerequested', label: 'Review re-requested' }, { value: 'revoked', label: 'Approval revoked' }, { value: 'commits', label: 'New commits' }]}
                onChange={review_again => patch({ review_again })} />
            </FormRow>
          </Stack>
        </Card>

        <Card title="Review resources">
          <Stack gap={4}>
            <Select label="Routine" value={p.routine} options={d.routines.map(r => ({ value: r, label: r }))}
              onChange={e => patch({ routine: e.target.value })} />
            <FormRow label="Code" hint="A clone lets reviewers read beyond the diff. A local copy is read, never changed.">
              <div>
                <Segmented label="Code" value={p.copy} onChange={copy => patch({ copy })}
                  options={[{ value: 'clone', label: 'A fresh clone' }, { value: 'diff', label: 'The diff only' }, { value: 'local', label: 'A local copy' }]} />
              </div>
            </FormRow>
            {p.copy === 'clone' && (
              <FormRow label="After the review" hint="Each review gets a fresh clone. A kept one can be deleted later from the review’s page.">
                <div>
                  <Segmented label="After the review" value={p.keep_clone ? 'keep' : 'delete'} onChange={v => patch({ keep_clone: v === 'keep' })}
                    options={[{ value: 'delete', label: 'Delete the clone' }, { value: 'keep', label: 'Keep it' }]} />
                </div>
              </FormRow>
            )}
            {p.copy === 'local' && (
              <TextField mono label="Local copy" type="text" placeholder="~/code/billing-service" value={p.folder}
                onChange={e => patch({ folder: e.target.value })} />
            )}
          </Stack>
        </Card>

        <Card title="Review content">
          <PostingRows p={p} patch={patch} />
        </Card>

        <Card title="Review style">
          <Stack gap={4}>
            <FormRow label="Comments"
              hint="Written by Claude: each comment is written for the PR’s author after the review, as Generate report does. The finding’s own text: the reviewer’s words as they are.">
              <div>
                <Segmented label="Comments" value={p.comments} onChange={comments => patch({ comments })}
                  options={[{ value: 'generated', label: 'Written by Claude' }, { value: 'finding', label: 'The finding’s own text' }]} />
              </div>
            </FormRow>
            {p.comments === 'generated' && (
              <>
                <FormRow label="Length">
                  <div>
                    <Segmented label="Length" value={p.comment_length} onChange={comment_length => patch({ comment_length })}
                      options={[{ value: 'concise', label: 'Concise' }, { value: 'standard', label: 'Standard' }, { value: 'verbose', label: 'Verbose' }]} />
                  </div>
                </FormRow>
                <FormRow label="Sounds human">
                  <Stack row gap={2} align="center">
                    <Note>machine-like</Note>
                    <input type="range" min={0} max={100} step={1} value={p.comment_human}
                      aria-label="How human the comments sound, 0 to 100"
                      onChange={e => patch({ comment_human: parseInt(e.target.value, 10) })}
                      style={{ flex: 1, accentColor: 'var(--ink-accent)' }} />
                    <Note>human</Note>
                    <Mono>{String(p.comment_human)}</Mono>
                  </Stack>
                </FormRow>
                <FormRow label="Guidance">
                  <TextArea rows={3} maxLength={2000} value={p.comment_guidance} onChange={comment_guidance => patch({ comment_guidance })}
                    placeholder="Optional: what every comment should include or stress, like “link the team’s style guide” or “keep it friendly, they’re new”." />
                </FormRow>
                <FormRow label="Signature" hint={sigNote}>
                  <div>
                    <Segmented label="Signature" value={p.sign} onChange={sign => patch({ sign })}
                      options={[{ value: 'settings', label: 'From Settings' }, { value: 'own', label: 'Its own' }, { value: 'none', label: 'None' }]} />
                  </div>
                  {p.sign === 'own' && (
                    <TextField type="text" maxLength={200} placeholder="Your signature" aria-label="Signature" autoFocus
                      value={p.signature} onChange={e => patch({ signature: e.target.value })} />
                  )}
                </FormRow>
              </>
            )}
            <FormRow label="Suggested fixes">
              <YesNo label="Suggested fixes" value={p.include_fixes} yes="Include them" no="Leave them out"
                onChange={include_fixes => patch({ include_fixes })} />
            </FormRow>
          </Stack>
        </Card>

        <Card title="Permissions">
          <Stack gap={4}>
            <FormRow label="Mode"
              hint="Draft: the review and its report are ready in Reviews, and nothing is posted until you press Post. Post as me: posted when it finishes, under your account.">
              <div>
                <Segmented label="Mode" value={p.mode} onChange={mode => patch({ mode })}
                  options={[{ value: 'draft', label: 'Draft: wait for me' }, { value: 'post', label: 'Post as me' }]} />
              </div>
            </FormRow>
            <div style={{ width: 'min(100%, 16ch)' }}>
              <TextField label="Comments at most" type="number" min={0} max={50} value={p.max_comments}
                onChange={e => patch({ max_comments: num(e.target.value) })} />
            </div>
            <Note>Comments in one review, the most severe first; the rest are counted in the summary.</Note>
            <div style={{ width: 'min(100%, 16ch)' }}>
              <TextField label="Its own daily limit" type="number" min={0} max={100} value={p.daily_limit}
                onChange={e => patch({ daily_limit: num(e.target.value) })} />
            </div>
            <Note>{'0: only the overall limit of ' + d.daily_limit + ' a day (Settings) applies.'}</Note>
            <FormRow label="Status">
              <div><Toggle checked={p.on} onChange={on => patch({ on })} label={p.on ? 'On' : 'Off'} /></div>
            </FormRow>
          </Stack>
        </Card>
      </Stack>
      <FooterBar>
        <span style={{ marginRight: 'auto' }} />
        <Button onClick={onCancel}>Cancel</Button>
        <Button variant="primary" disabled={saving} busy={saving} onClick={onSave}>{editing ? 'Save' : 'Create policy'}</Button>
      </FooterBar>
    </div>
  )
}
