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
// A hub's button, whose key starts `claude-dlc-button-hub-`, opens what every other button opens: a row that has
// one shows no other button.
//
// For no button, that hook returns next(e). The plugin draws it because the engine lets no mod hand `$` to a
// function it got from another file. The AbovePrompt hook here adds the button to the plugin's own row and to any
// row that already carries the marker; the AbovePromptList hook keeps the marked row with the most buttons and drops
// the other marked rows. Rows without the marker (other people's plugins) are never touched.
import type { Register } from 'claude-code'

const ROW = 'claude-dlc-row'
const BUTTON = 'claude-dlc-button'
const HUB = 'claude-dlc-button-hub-'

/** A row of the prompt band, as the engine lists it. */
export type BandRow = { plugin: string; tree: unknown }

/** Whether a tree carries the row marker, how many shared buttons it holds, and whether one is the hub's. */
export function count(node: unknown): { marked: boolean; buttons: number; hub: boolean } {
  const out = { marked: false, buttons: 0, hub: false }
  const walk = (n: any): void => {
    if (n === null || typeof n !== 'object') return
    if (Array.isArray(n)) return n.forEach(walk)
    const key = String(n.key ?? n.props?.key ?? '')
    if (key.startsWith(ROW)) out.marked = true
    if (key.startsWith(BUTTON)) out.buttons += 1
    if (key.startsWith(HUB)) out.hub = true
    walk(n.children ?? n.props?.children)
  }
  walk(node)
  return out
}

/** The tree without its shared buttons, and without a marked row that this empties. Nothing else is touched. */
export function withoutButtons(node: any): any {
  if (Array.isArray(node)) return node.map(withoutButtons).filter(n => n !== null)
  if (node === null || typeof node !== 'object') return node
  const key = String(node.key ?? node.props?.key ?? '')
  if (key.startsWith(BUTTON)) return null
  const children = node.children ?? node.props?.children
  if (children === undefined) return node
  const kept = withoutButtons(children)
  if (key.startsWith(ROW) && (kept === null || (Array.isArray(kept) && kept.length === 0))) return null
  return node.children !== undefined ? { ...node, children: kept } : { ...node, props: { ...node.props, children: kept } }
}

/**
 * The rows to draw: of the marked rows only the one with the hub's button, else the one with most buttons (the earlier wins a tie); unmarked rows
 * stay. Fewer than two marked rows: the rows as they are.
 */
export function filterRows<R extends BandRow>(rows: readonly R[]): readonly R[] {
  const counted = rows.map(row => ({ row, ...count(row.tree) }))
  const marked = counted.filter(r => r.marked)
  if (marked.length < 2) return rows
  const keep = marked.reduce((a, b) => (Number(b.hub) - Number(a.hub) || b.buttons - a.buttons) > 0 ? b : a).row
  return counted.filter(r => r.row === keep || !r.marked).map(r => r.row)
}

export function buttonRow(on: Parameters<Register>[0]): void {
  on('ui.render', { component: 'AbovePrompt', plugin: '*' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const rest = await next(e)
    const asked = e.plugin ?? ''
    const own = asked === $.plugin.name || asked.startsWith($.plugin.name + '@')
    const { marked, hub } = count(rest)
    if (!own && !marked) return rest
    const button = await $.ui.render({ plugin: '__PLUGIN__', component: 'openButton', props: {} })
    const added = count(button)
    if (added.buttons === 0 || (marked && hub && !added.hub)) return rest
    const { Box } = $.ui.resolve(e)
    return (
      <Box key={`${ROW}-${$.plugin.name}`} flexDirection="row" gap={1}>
        {marked ? (added.hub ? withoutButtons(rest) : rest) : null}
        {button}
      </Box>
    )
  })

  on('ui.render', { component: 'AbovePromptList', plugin: '*' }, ($, e, next) => {
    const rows = filterRows(e.props.rows)
    return next(rows === e.props.rows ? e : { ...e, props: { ...e.props, rows } })
  })
}
