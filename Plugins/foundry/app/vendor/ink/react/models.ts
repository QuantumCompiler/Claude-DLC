// The name people see for a Claude model: "claude-opus-5-6" -> "Opus 5.6". The same rules as
// Shared/models/model_names.py: change both together.
const ALIAS = /^(haiku|sonnet|opus|fable)(\[1m\])?$/
const DISPLAY = /^Claude ([A-Z][a-z]+ \d{1,2}(?:\.\d{1,2})?)$/
const ID = /^(?:arn:\S*\/)?(?:(?:[a-z]+(?:-[a-z]+)*\.)?anthropic\.|anthropic\/)?claude-(.+)$/
const SUFFIX = /(?:\[[^\]]*\]|@\d{8}|-v\d+(?::\d+)?|-\d{8}|-latest)$/
const REST = /^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$/

const capital = (word: string) => word.charAt(0).toUpperCase() + word.slice(1)

/** The model's name ("Sonnet 5.6"), or the text unchanged when it is not a Claude model. */
export function modelName(id: string): string {
  if (typeof id !== 'string' || !id) return id
  const alias = ALIAS.exec(id)
  if (alias) return capital(alias[1] as string)
  const display = DISPLAY.exec(id)
  if (display) return display[1] as string
  const found = ID.exec(id)
  if (!found) return id
  let rest = found[1] as string
  while (SUFFIX.test(rest)) rest = rest.replace(SUFFIX, '')
  if (!REST.test(rest)) return id
  const words: string[] = []
  const version: string[] = []
  for (const part of rest.split('-')) {
    if (!/^\d+$/.test(part)) words.push(capital(part))
    else if (part.length <= 2) version.push(part)
  }
  if (!words.length) return id
  const name = words.join(' ')
  return version.length ? `${name} ${version.join('.')}` : name
}
