import { Latest } from './reviews/Latest'
import { NewReview } from './reviews/NewReview'
import { ReviewsList } from './reviews/List'
import { RunsPage } from './reviews/RunsPage'

/** The key of a runs page: what follows `runs/`, decoded as the old page did (it is already decoded once by the router). */
function runsKey(rest: string[]): string {
  const joined = rest.slice(1).join('/')
  try { return decodeURIComponent(joined) } catch { return joined }
}

/** Reviews: the list, New Review, the latest review and the runs of one branch or PR/MR
 *  (`#/reviews`, `/new`, `/latest`, `/runs/<key>`). A review page (`#/reviews/<run-id>`) is the old page's. */
export function Reviews({ rest, onInbox }: { rest: string[]; onInbox: (n: number) => void }) {
  if (rest[0] === 'new') return <NewReview />
  if (rest[0] === 'latest') return <Latest />
  if (rest[0] === 'runs') return <RunsPage groupKey={runsKey(rest)} />
  return <ReviewsList onInbox={onInbox} />
}
