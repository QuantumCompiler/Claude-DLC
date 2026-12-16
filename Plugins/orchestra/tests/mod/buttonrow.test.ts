import { expect, test } from 'claude-code/testing'

import { count, filterRows } from '../../vendor/ink-mod/buttonRow'

const button = (plugin: string) => ({ key: `claude-dlc-button-${plugin}`, props: {} })
const row = (plugin: string, ...buttons: string[]) => ({
  plugin,
  tree: { key: `claude-dlc-row-${plugin}`, props: { children: buttons.map(button) } },
})
const plain = (plugin: string) => ({ plugin, tree: { key: 'other', props: { children: [{ key: 'x' }] } } })

test('count finds the marker and counts the buttons, in children or props.children', () => {
  expect(count(row('a', 'a', 'b').tree)).toEqual({ marked: true, buttons: 2 })
  expect(count({ key: 'claude-dlc-row-a', children: [button('a')] })).toEqual({ marked: true, buttons: 1 })
  expect(count(plain('p').tree)).toEqual({ marked: false, buttons: 0 })
})

test('count takes anything that is not a tree', () => {
  expect(count(null)).toEqual({ marked: false, buttons: 0 })
  expect(count('text')).toEqual({ marked: false, buttons: 0 })
  expect(count([button('a'), null, button('b')])).toEqual({ marked: false, buttons: 2 })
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
