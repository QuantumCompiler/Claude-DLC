// Copies Ink into a plugin's app, so the plugin builds from its own folder (an installed plugin, or a copy of it at
// work, has no ../../Ink). Copies tokens/dist and react/src into <app>/vendor/ink/ and writes vendor/ink/VERSION:
// Ink's version and a sha256 over what was copied.
//
//   node Ink/scripts/sync.mjs <app folder>           copy Ink in (builds the tokens first)
//   node Ink/scripts/sync.mjs --check <app folder>   exit 1 when the copy is older than Ink or edited by hand
//   node Ink/scripts/sync.mjs --check                every folder in Plugins/ (or its app/) that has a vendor/ink
//
// With --mod, the same for Ink's mod folder (shared mod code): copies Ink/mod into <plugin folder>/vendor/ink-mod/
// with its VERSION file. In each file `__PLUGIN__` becomes the plugin's name from its plugin.json (the engine
// takes only literal plugin names in $.ui.render).
//
//   node Ink/scripts/sync.mjs --mod <plugin folder>
//   node Ink/scripts/sync.mjs --mod --check <plugin folder>
//   node Ink/scripts/sync.mjs --mod --check                  every plugin in Plugins/ that has a vendor/ink-mod
//
// With --server, the same for Ink's shared server code (Python, standard library only): copies the ink_server
// package of Ink/server into <plugin folder>/vendor/ink-server/ink_server/ with a VERSION file beside it. No name
// is substituted, and __pycache__ and *.pyc are never copied or hashed.
//
//   node Ink/scripts/sync.mjs --server <plugin folder>
//   node Ink/scripts/sync.mjs --server --check <plugin folder>
//   node Ink/scripts/sync.mjs --server --check               every plugin in Plugins/ that has a vendor/ink-server
//
// With --list, names the folders --check with no folder verifies, without checking them: one `<kind>\t<folder>` line
// each, the kind app, mod or server and the folder relative to the repository root. All three kinds, in that order,
// or one with --mod or --server.
//
//   node Ink/scripts/sync.mjs --list [--mod | --server]
//
// Node standard library only.
import { createHash } from 'node:crypto'
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { basename, dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { execFileSync } from 'node:child_process'

const ink = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const args = process.argv.slice(2)
const check = args.includes('--check')
const mod = args.includes('--mod')
const server = args.includes('--server')
const app = args.find(a => !a.startsWith('--'))
const list = args.includes('--list')
const usage = 'usage: sync.mjs [--check] <app folder> | sync.mjs --check | sync.mjs --mod [--check] <plugin folder> | sync.mjs --server [--check] <plugin folder> | sync.mjs --list [--mod | --server]'
if (mod && server) { console.error('usage: sync.mjs takes --mod or --server, not both'); process.exit(2) }

// The folder under vendor/ that holds each kind's copy.
const VENDORED = { app: 'ink', mod: 'ink-mod', server: 'ink-server' }
const kind = mod ? 'mod' : server ? 'server' : 'app'
const plugins = join(ink, '..', 'Plugins')

// Every folder in Plugins/ that carries a copy of one kind.
function carriers(of) {
  // an app copy sits in the plugin's folder or in its app/; the mod and server copies only in the plugin's
  const inside = of === 'app' ? ['', 'app'] : ['']
  return readdirSync(plugins).sort().flatMap(p => inside.map(sub => join(plugins, p, sub)))
    .filter(folder => existsSync(join(folder, 'vendor', VENDORED[of])))
}

if (list) {
  if (app || check) { console.error(usage); process.exit(2) }
  for (const of of mod || server ? [kind] : Object.keys(VENDORED)) {
    for (const folder of carriers(of)) console.log(`${of}\t${relative(join(ink, '..'), folder).split('\\').join('/')}`)
  }
  process.exit(0)
}
if (!app && check) {
  const flags = mod ? ['--mod'] : server ? ['--server'] : []
  const found = carriers(kind)
  let failed = 0
  for (const folder of found) {
    try {
      execFileSync(process.execPath, [fileURLToPath(import.meta.url), ...flags, '--check', folder], { stdio: 'inherit' })
    } catch { failed += 1 }
  }
  if (!found.length) console.error(`${plugins}: no plugin has a vendor/${VENDORED[kind]}`)
  process.exit(failed || !found.length ? 1 : 0)
}
if (!app) {
  console.error(usage)
  process.exit(2)
}
const dest = join(resolve(app), 'vendor', VENDORED[kind])

// What a plugin's app gets: the built tokens and the component library's source.
// With --mod, a plugin gets Ink's mod folder, laid directly in vendor/ink-mod/.
// With --server, it gets the ink_server package, in vendor/ink-server/ink_server/.
const PARTS = mod ? [['mod', '']] : server ? [['server/ink_server', 'ink_server']] : [['tokens/dist', 'tokens'], ['react/src', 'react']]
const sync = mod ? 'node Ink/scripts/sync.mjs --mod' : server ? 'node Ink/scripts/sync.mjs --server' : 'node Ink/scripts/sync.mjs'
const what = mod ? 'Ink mod copy' : server ? 'Ink server copy' : 'Ink copy'

// Python's byte-code caches are not part of the package.
const skipped = name => server && (name === '__pycache__' || name.endsWith('.pyc'))

function files(dir) {
  if (!existsSync(dir)) return []
  return readdirSync(dir).filter(name => !skipped(name)).flatMap(name => {
    const p = join(dir, name)
    return statSync(p).isDirectory() ? files(p) : [p]
  }).sort()
}

function digest(root) {
  const h = createHash('sha256')
  for (const [, to] of PARTS) {
    for (const f of files(join(root, to))) {
      if (relative(root, f) === 'VERSION') continue // the stamp itself (the mod copy lays files beside it)
      h.update(relative(root, f).split('\\').join('/'))
      h.update('\0')
      h.update(readFileSync(f))
      h.update('\0')
    }
  }
  return h.digest('hex')
}

function source() {
  // Ink's own files laid out as the copy would be, to hash without copying.
  const h = createHash('sha256')
  for (const [from, to] of PARTS) {
    for (const f of files(join(ink, from))) {
      h.update(`${to ? `${to}/` : ''}${relative(join(ink, from), f).split('\\').join('/')}`)
      h.update('\0')
      h.update(content(f))
      h.update('\0')
    }
  }
  return h.digest('hex')
}

// With --mod, the text of each file has the plugin's name written over __PLUGIN__.
const name = mod ? JSON.parse(readFileSync(join(resolve(app), '.claude-plugin', 'plugin.json'), 'utf8')).name : ''
function content(file) {
  return mod ? Buffer.from(readFileSync(file, 'utf8').replaceAll('__PLUGIN__', name)) : readFileSync(file)
}

const version = JSON.parse(readFileSync(join(ink, 'package.json'), 'utf8')).version

if (check) {
  const stamp = existsSync(join(dest, 'VERSION')) ? readFileSync(join(dest, 'VERSION'), 'utf8') : ''
  const recorded = /sha256 ([0-9a-f]{64})/.exec(stamp)?.[1]
  const actual = digest(dest)
  if (!recorded) { console.error(`${dest}: no ${what}; run ${sync} ${app}`); process.exit(1) }
  if (recorded !== actual) { console.error(`${dest}: edited by hand; change Ink instead, then sync`); process.exit(1) }
  if ((mod || server || existsSync(join(ink, 'tokens', 'tokens.json'))) && actual !== source()) {
    console.error(`${dest}: older than Ink; run ${sync} ${app}`); process.exit(1)
  }
  console.log(`${relative(process.cwd(), dest) || dest}: Ink ${version}, current`)
  process.exit(0)
}

if (!mod && !server) execFileSync(process.execPath, [join(ink, 'tokens', 'build.mjs')], { stdio: 'inherit' })
rmSync(dest, { recursive: true, force: true })
mkdirSync(dest, { recursive: true })
for (const [from, to] of PARTS) cpSync(join(ink, from), join(dest, to), { recursive: true, filter: src => !skipped(basename(src)) })
if (mod) for (const f of files(dest)) writeFileSync(f, content(f))
const sum = digest(dest)
writeFileSync(join(dest, 'VERSION'), `Ink ${version}\nsha256 ${sum}\nCopied by Ink/scripts/sync.mjs: do not edit; change Ink, then sync.\n`)
console.log(`Ink ${version} -> ${relative(process.cwd(), dest)} (sha256 ${sum.slice(0, 12)})`)
