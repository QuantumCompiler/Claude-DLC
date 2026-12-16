import { withProject } from '../../project'
import { useEffect } from 'react'
import { Spinner } from '@ink/react'
import { api } from '../../api'
import { go } from '../../router'
import type { ReviewsData } from './types'

/** `#/reviews/latest`: opens the newest review of this conversation's repository, or the list when there is none. */
export function Latest() {
  useEffect(() => {
    let current = true
    api<ReviewsData>(withProject('api/reviews')).then(d => {
      if (!current) return
      const all = d.running.concat(d.reviews)
      all.sort((x, y) => (y.started_at || 0) - (x.started_at || 0))
      go(all[0] ? '#/reviews/' + all[0].run_id : '#/reviews')
    }).catch(() => { if (current) go('#/reviews') })
    return () => { current = false }
  }, [])
  return <Spinner />
}
