// The shared button row: one row of buttons above the prompt for every plugin that uses this file. The file is
// the same in every plugin (copied by Ink/scripts/sync.mjs --mod) and names no plugin.
//
// A plugin draws its own button as its component `openButton`, with a key that starts `claude-dlc-button-<plugin>`,
// and calls buttonRow(on):
//
//   on('ui.render', { plugin: '<plugin>', component: 'openButton' }, ($, e) => {
//     const { Button } = $.ui.resolve(e)
//     return <Button key={`claude-dlc-button-<plugin>-${e.requestId}`} label="..." onPress={() => void press($)} />
//   })
//   buttonRow(on)
//
// The engine takes only literal names in $.ui.render, so sync.mjs writes the plugin's name (from its plugin.json)
// over the placeholder below in each copy.
// For no button, that hook returns next(e). The plugin draws it because the engine lets no mod hand `$` to a
// function it got from another file. The AbovePrompt hook here adds the button to the plugin's own row and to any
// row that already carries the marker; the AbovePromptList hook keeps the marked row with the most buttons and drops
// the other marked rows. Rows without the marker (other people's plugins) are never touched.
import type { Register } from 'claude-code'

const ROW = 'claude-dlc-row'
const BUTTON = 'claude-dlc-button'

/** A row of the prompt band, as the engine lists it. */
export type BandRow = { plugin: string; tree: unknown }

/** Whether a tree carries the row marker, and how many shared buttons it holds. */
export function count(node: unknown): { marked: boolean; buttons: number } {
  const out = { marked: false, buttons: 0 }
  const walk = (n: any): void => {
    if (n === null || typeof n !== 'object') return
    if (Array.isArray(n)) return n.forEach(walk)
    const key = String(n.key ?? n.props?.key ?? '')
    if (key.startsWith(ROW)) out.marked = true
    if (key.startsWith(BUTTON)) out.buttons += 1
    walk(n.children ?? n.props?.children)
  }
  walk(node)
  return out
}

/**
 * The rows to draw: of the marked rows only the one with most buttons (the earlier wins a tie); unmarked rows
 * stay. Fewer than two marked rows: the rows as they are.
 */
export function filterRows<R extends BandRow>(rows: readonly R[]): readonly R[] {
  const counted = rows.map(row => ({ row, ...count(row.tree) }))
  const marked = counted.filter(r => r.marked)
  if (marked.length < 2) return rows
  const keep = marked.reduce((a, b) => (b.buttons > a.buttons ? b : a)).row
  return counted.filter(r => r.row === keep || !r.marked).map(r => r.row)
}

export function buttonRow(on: Parameters<Register>[0]): void {
  on('ui.render', { component: 'AbovePrompt', plugin: '*' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const rest = await next(e)
    const asked = e.plugin ?? ''
    const own = asked === $.plugin.name || asked.startsWith($.plugin.name + '@')
    const marked = count(rest).marked
    if (!own && !marked) return rest
    const button = await $.ui.render({ plugin: 'counsel-review', component: 'openButton', props: {} })
    if (count(button).buttons === 0) return rest
    const { Box } = $.ui.resolve(e)
    return (
      <Box key={`${ROW}-${$.plugin.name}`} flexDirection="row" gap={1}>
        {marked ? rest : null}
        {button}
      </Box>
    )
  })

  on('ui.render', { component: 'AbovePromptList', plugin: '*' }, ($, e, next) => {
    const rows = filterRows(e.props.rows)
    return next(rows === e.props.rows ? e : { ...e, props: { ...e.props, rows } })
  })
}
