import { expect, test } from 'claude-code/testing'

import { buttonRow, count, filterRows, withoutButtons } from '../../vendor/ink-mod/buttonRow'

const button = (plugin: string) => ({ key: `claude-dlc-button-${plugin}`, props: {} })
const row = (plugin: string, ...buttons: string[]) => ({
  plugin,
  tree: { key: `claude-dlc-row-${plugin}`, props: { children: buttons.map(button) } },
})
const plain = (plugin: string) => ({ plugin, tree: { key: 'other', props: { children: [{ key: 'x' }] } } })

test('count finds the marker and counts the buttons, in children or props.children', () => {
  expect(count(row('a', 'a', 'b').tree)).toEqual({ marked: true, buttons: 2, hub: false })
  expect(count({ key: 'claude-dlc-row-a', children: [button('a')] })).toEqual({ marked: true, buttons: 1, hub: false })
  expect(count(plain('p').tree)).toEqual({ marked: false, buttons: 0, hub: false })
})

test('count takes anything that is not a tree', () => {
  expect(count(null)).toEqual({ marked: false, buttons: 0, hub: false })
  expect(count('text')).toEqual({ marked: false, buttons: 0, hub: false })
  expect(count([button('a'), null, button('b')])).toEqual({ marked: false, buttons: 2, hub: false })
})

test('marked rows are reduced to the one with most buttons', () => {
  const rows = [row('a', 'a'), row('b', 'a', 'b', 'c'), row('c', 'a', 'b')]
  expect(filterRows(rows)).toEqual([rows[1]])
})

test('a tie keeps the earlier marked row', () => {
  const rows = [row('a', 'a'), row('b', 'b')]
  expect(filterRows(rows)).toEqual([rows[0]])
})

test('unmarked rows are kept, in place', () => {
  const rows = [plain('p'), row('a', 'a'), plain('q'), row('b', 'a', 'b')]
  expect(filterRows(rows)).toEqual([rows[0], rows[2], rows[3]])
})

test('fewer than two marked rows are left as they are', () => {
  const rows = [plain('p'), row('a', 'a')]
  expect(filterRows(rows)).toBe(rows)
})

test('the row with the hub button wins over a fuller one', () => {
  const rows = [row('a', 'a', 'b', 'c'), row('h', 'hub-orchestra')]
  expect(filterRows(rows).map(r => r.plugin)).toEqual(['h'])
})

test('other buttons and the rows they leave empty go; anything else stays', () => {
  expect(withoutButtons(row('a', 'a', 'b').tree)).toEqual(null)
  const around = { key: 'box', props: { children: [row('a', 'a').tree, { key: 'x' }] } }
  expect(withoutButtons(around)).toEqual({ key: 'box', props: { children: [{ key: 'x' }] } })
})

/** One plugin's AbovePrompt hook, run over what the hooks inside it drew. */
async function draw(plugin: string, button: unknown, asked: string, rest: unknown) {
  let hook: any
  buttonRow(((_: string, filter: { component: string }, fn: unknown) => {
    if (filter.component === 'AbovePrompt') hook = fn
  }) as never)
  const Box = 'Box'
  const $ = { plugin: { name: plugin }, ui: { render: async () => button, resolve: () => ({ Box }) } }
  return hook($, { plugin: asked, props: {} }, async () => rest)
}

test('the hub button replaces the others, whichever hook runs first', async () => {
  const theirs = { key: 'claude-dlc-row-foundry', props: { children: [button('foundry')] } }
  // the hub's hook outside a row that already has another button
  const outside = count(await draw('orchestra', button('hub-orchestra'), 'foundry', theirs))
  expect(outside).toEqual({ marked: true, buttons: 1, hub: true })
  // another plugin's hook outside the hub's row: it adds nothing
  const hubs = { key: 'claude-dlc-row-orchestra', props: { children: [button('hub-orchestra')] } }
  expect(await draw('foundry', button('foundry'), 'orchestra', hubs)).toBe(hubs)
})
