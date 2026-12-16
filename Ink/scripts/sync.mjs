// Copies Ink into a plugin's app, so the plugin builds from its own folder (an installed plugin, or a copy of it at
// work, has no ../../Ink). Copies tokens/dist and react/src into <app>/vendor/ink/ and writes vendor/ink/VERSION:
// Ink's version and a sha256 over what was copied.
//
//   node Ink/scripts/sync.mjs <app folder>           copy Ink in (builds the tokens first)
//   node Ink/scripts/sync.mjs --check <app folder>   exit 1 when the copy is older than Ink or edited by hand
//
// Node standard library only.
import { createHash } from 'node:crypto'
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { execFileSync } from 'node:child_process'

const ink = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const args = process.argv.slice(2)
const check = args.includes('--check')
const app = args.find(a => !a.startsWith('--'))
if (!app) { console.error('usage: sync.mjs [--check] <app folder>'); process.exit(2) }
const dest = join(resolve(app), 'vendor', 'ink')

// What a plugin's app gets: the built tokens and the component library's source.
const PARTS = [['tokens/dist', 'tokens'], ['react/src', 'react']]

function files(dir) {
  if (!existsSync(dir)) return []
  return readdirSync(dir).flatMap(name => {
    const p = join(dir, name)
    return statSync(p).isDirectory() ? files(p) : [p]
  }).sort()
}

function digest(root) {
  const h = createHash('sha256')
  for (const [, to] of PARTS) {
    for (const f of files(join(root, to))) {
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
      h.update(`${to}/${relative(join(ink, from), f).split('\\').join('/')}`)
      h.update('\0')
      h.update(readFileSync(f))
      h.update('\0')
    }
  }
  return h.digest('hex')
}

const version = JSON.parse(readFileSync(join(ink, 'package.json'), 'utf8')).version

if (check) {
  const stamp = existsSync(join(dest, 'VERSION')) ? readFileSync(join(dest, 'VERSION'), 'utf8') : ''
  const recorded = /sha256 ([0-9a-f]{64})/.exec(stamp)?.[1]
  const actual = digest(dest)
  if (!recorded) { console.error(`${dest}: no Ink copy; run node Ink/scripts/sync.mjs ${app}`); process.exit(1) }
  if (recorded !== actual) { console.error(`${dest}: edited by hand; change Ink instead, then sync`); process.exit(1) }
  if (existsSync(join(ink, 'tokens', 'tokens.json')) && actual !== source()) {
    console.error(`${dest}: older than Ink; run node Ink/scripts/sync.mjs ${app}`); process.exit(1)
  }
  console.log(`${relative(process.cwd(), dest) || dest}: Ink ${version}, current`)
  process.exit(0)
}

execFileSync(process.execPath, [join(ink, 'tokens', 'build.mjs')], { stdio: 'inherit' })
rmSync(dest, { recursive: true, force: true })
mkdirSync(dest, { recursive: true })
for (const [from, to] of PARTS) cpSync(join(ink, from), join(dest, to), { recursive: true })
const sum = digest(dest)
writeFileSync(join(dest, 'VERSION'), `Ink ${version}\nsha256 ${sum}\nCopied by Ink/scripts/sync.mjs: do not edit; change Ink, then sync.\n`)
console.log(`Ink ${version} -> ${relative(process.cwd(), dest)} (sha256 ${sum.slice(0, 12)})`)
