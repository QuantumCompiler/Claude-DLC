import { PHONE_RO } from '../api'
import { NotOnPhone } from './NotOnPhone'
import { NewRoutine } from './routines/NewRoutine'
import { RoutineDetail } from './routines/RoutineDetail'
import { RoutinesList } from './routines/List'
import { SkillDetail } from './routines/SkillDetail'

/** Routines & Skills: the list, a new routine, and one routine or skill (`#/reviews/routines`, `/new`, `/routine/<name>`, `/skill/<name>`). */
export function Routines({ rest }: { rest: string[] }) {
  if (rest[0] === 'new') return PHONE_RO ? <NotOnPhone title="New routine" /> : <NewRoutine />
  if (rest[0] === 'routine' && rest[1]) return <RoutineDetail name={rest[1]} />
  if (rest[0] === 'skill' && rest[1]) return <SkillDetail name={rest[1]} />
  return <RoutinesList />
}
