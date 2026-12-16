import { LevelBadge, Segmented, Select, Stack } from '@ink/react'
import { FormRow, Note } from './controls'
import { A_APPROVE, APPROVE_NOTES } from './meta'
import type { Patch, Policy } from './types'

type Level = 'critical' | 'medium' | 'low'
type Doing = 'summary' | 'comment' | 'request'

const ORDER: Level[] = ['critical', 'medium', 'low']
const RANK: Record<Doing, number> = { summary: 0, comment: 1, request: 2 }
const OPTIONS = [
  { value: 'summary', label: 'Summary only' },
  { value: 'comment', label: 'Comment' },
  { value: 'request', label: 'Comment and request changes' },
]

/** What each level does, read from the policy's post_min_level and request_changes_on. */
function doing(p: Policy): Record<Level, Doing> {
  const rc = p.request_changes_on === 'never' ? -1 : ORDER.indexOf(p.request_changes_on as Level)
  const pm = ORDER.indexOf(p.post_min_level as Level)  // none: -1
  const at = {} as Record<Level, Doing>
  ORDER.forEach((lv, i) => { at[lv] = i <= rc ? 'request' : i <= pm ? 'comment' : 'summary' })
  return at
}

/** What it posts, one row per level: a summary line only, a comment, or a comment that also requests changes;
 *  then what it decides when nothing gets a comment. The levels stay in order (whatever a level does, every more
 *  severe level does too), so the choices are still the policy's post_min_level and request_changes_on. */
export function PostingRows({ p, patch }: { p: Policy; patch: Patch }) {
  const at = doing(p)

  const pick = (lv: Level, v: Doing) => {
    const next = { ...at, [lv]: v }
    const i = ORDER.indexOf(lv)
    // Keep the order: a more severe level does at least as much, a less severe one at most as much.
    ORDER.forEach((o, j) => {
      if (j < i && RANK[next[o]] < RANK[v]) next[o] = v
      if (j > i && RANK[next[o]] > RANK[v]) next[o] = v
    })
    const commented = ORDER.filter(l => next[l] !== 'summary')
    const asked = ORDER.filter(l => next[l] === 'request')
    patch({
      post_min_level: commented.length ? commented[commented.length - 1] : 'none',
      request_changes_on: asked.length ? asked[asked.length - 1] : 'never',
    })
  }

  return (
    <Stack gap={4}>
      {ORDER.map((lv, i) => (
        <FormRow key={lv} label={<LevelBadge level={lv} />}
          hint={i === ORDER.length - 1 ? 'Summary only: counted in the review’s summary comment, with no comment of its own.' : undefined}>
          <div><Segmented label={lv + ' findings'} value={at[lv]} options={OPTIONS} onChange={v => pick(lv, v as Doing)} /></div>
        </FormRow>
      ))}
      <Stack gap={1}>
        <Select label="Approve if" value={p.approve_when} options={A_APPROVE} onChange={e => patch({ approve_when: e.target.value })} />
        <Note>{APPROVE_NOTES[p.approve_when] || ''}</Note>
      </Stack>
    </Stack>
  )
}
