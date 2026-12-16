/** Places the next build fills: the finish card, the report, history, others' comments, replies and Run again.
 *  Each is drawn where the old page drew it; until that build they draw nothing. */
import type { Review } from './types'

/** The finish card (summary, decision, Generate report, Markdown, posting), after the findings. It carries the
 *  id `finish-card` that the findings' "Generate report ↓" link scrolls to. `changes` goes up each time a finding's
 *  call is saved, so the card can refresh itself; `onReload` draws the page again from the server. */
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function FinishCard(_props: { r: Review; changes: number; onReload: () => void }) {
  return null
}

/** Others' comments on the PR/MR (`r.others`). */
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function OthersCard(_props: { r: Review }) {
  return null
}

/** The reports and posts (`r.history`), their replies and the Markdown viewer. It carries the id `history-card`;
 *  the metadata's "View" button calls `openExport(n)` on that element. */
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function HistoryCard(_props: { r: Review }) {
  return null
}

/** The Run again dialog, opened by the head's "Run again…". */
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function RunAgainDialog(_props: { r: Review; open: boolean; onClose: () => void }) {
  return null
}
