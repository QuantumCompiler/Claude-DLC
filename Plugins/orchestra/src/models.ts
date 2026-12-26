// Which agent starts get Orchestra's approved model, and what is said when one does not. Pure: no `$`.

/** The plugins whose agents Orchestra chooses the model of. */
const PREFIXES = ['orchestra:', 'foundry:', 'charter:', 'atelier:', 'compass:']

/** What `orchestra.py model-for` prints. */
export type ModelFor = { model: string | null; wanted: string | null; pinned: boolean }

/** Whether a spawn is one to set the model of: not a fork (it inherits) and not a resume (its model is fixed). */
export function setsModel(e: { subagentType: string; fork?: boolean; resume?: unknown }): boolean {
  return !e.fork && e.resume === undefined && PREFIXES.some(p => e.subagentType.startsWith(p))
}

/** The arguments of `orchestra.py` that ask for the model. */
export function modelForArgs(agent: string, model: string | undefined): string[] {
  return ['model-for', '--agent', agent, ...(model === undefined ? [] : ['--model', model])]
}

/** The model `model-for` names, or undefined. Throws when what it printed is not its JSON. */
export function namedModel(stdout: string): string | undefined {
  const answer = JSON.parse(stdout) as ModelFor
  return typeof answer.model === 'string' && answer.model !== '' ? answer.model : undefined
}

/** Whether the spawn runs what was asked: a dated id, or a context suffix, of it counts. */
export function ranAsAsked(asked: string, ran: string): boolean {
  const bare = (id: string): string => id.replace(/\[[^\]]*\]$/, '').replace(/-\d{8}$/, '')
  return bare(asked) === bare(ran)
}

/** The name people see for an id or an alias: its family and version. Anything else unchanged. */
export function shortName(id: string): string {
  const found = /(haiku|sonnet|opus|fable)(?:-(\d{1,2})(?!\d))?(?:-(\d{1,2})(?!\d))?/.exec(id)
  if (found === null) return id
  const [, family = '', major, minor] = found
  const name = family.charAt(0).toUpperCase() + family.slice(1)
  return major === undefined ? name : `${name} ${major}${minor === undefined ? '' : `.${minor}`}`
}

/** The toast when the model could not be set; with the two models' names when another one is running. */
export function notSet(agent: string, asked?: string, ran?: string): string {
  const said = `Orchestra could not set the model for ${agent}; it runs Claude Code's own choice.`
  return asked === undefined || ran === undefined ? said : `${said} (${shortName(ran)}, not ${shortName(asked)})`
}
