import { PHONE_RO } from '../api'
import { NotOnPhone } from './NotOnPhone'
import { Latest } from './reviews/Latest'
import { NewReview } from './reviews/NewReview'
import { ReviewsList } from './reviews/List'
import { RunsPage } from './reviews/RunsPage'
import { ReviewPage } from './review/ReviewPage'

/** The key of a runs page: what follows `runs/`, decoded as the old page did (it is already decoded once by the router). */
function runsKey(rest: string[]): string {
  const joined = rest.slice(1).join('/')
  try { return decodeURIComponent(joined) } catch { return joined }
}

/** Reviews: the list, New Review, the latest review and the runs of one branch or PR/MR
 *  (`#/reviews`, `/new`, `/latest`, `/runs/<key>`) and a review page (`#/reviews/<run-id>`, `/finding/<id>`). */
export function Reviews({ rest, onInbox }: { rest: string[]; onInbox: (n: number) => void }) {
  if (rest[0] === 'new') return PHONE_RO ? <NotOnPhone title="New Review" /> : <NewReview />
  if (rest[0] === 'latest') return <Latest />
  if (rest[0] === 'runs') return <RunsPage groupKey={runsKey(rest)} />
  if (rest[0]) return <ReviewPage id={rest[0]} findingId={rest[1] === 'finding' ? rest[2] : undefined} />
  return <ReviewsList onInbox={onInbox} />
}
