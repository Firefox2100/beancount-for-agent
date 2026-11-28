#!/usr/bin/env node
/**
 * Writes the tool index in `skills/finance/SKILL.md` from the `CATALOGUE` in `src/tools.ts`, so the skill the model
 * reads and the tools the plugin registers cannot describe different things. Run with `--check` to fail instead of
 * writing (used by `pnpm test`'s sibling check and by hand).
 */
import { readFileSync, writeFileSync } from 'node:fs'

const here = new URL('../', import.meta.url)
const source = readFileSync(new URL('src/tools.ts', here), 'utf8')
const skillPath = new URL('skills/finance/SKILL.md', here)

const BEGIN = '<!-- tools:begin -->'
const END = '<!-- tools:end -->'

const declaration = source.indexOf('export const CATALOGUE')
const openingBrace = declaration === -1 ? -1 : source.indexOf('{', declaration)
const closingBrace = openingBrace === -1 ? -1 : source.indexOf('\n}', openingBrace)
if (openingBrace === -1 || closingBrace === -1) throw new Error('src/tools.ts has no CATALOGUE literal to read')
const catalogue = source.slice(openingBrace + 1, closingBrace)

const groups = new Map()
for (const [, name, body] of catalogue.matchAll(/(\w+):\s*\[([^\]]*)\]/g)) {
  groups.set(name, [...body.matchAll(/'([^']+)'/g)].map(match => match[1]))
}

const title = { core: 'Core, always on', record: 'Record, on by default', analysis: 'Analysis, off until the user switches it on with /finance tools analysis on' }
const lines = [BEGIN]
for (const [group, names] of groups) {
  lines.push(`- **${title[group] ?? group}**: ${names.map(name => `\`${name}\``).join(', ')}.`)
}
lines.push(END)

const current = readFileSync(skillPath, 'utf8')
const start = current.indexOf(BEGIN)
const end = current.indexOf(END)
if (start === -1 || end === -1 || end < start) throw new Error('skills/finance/SKILL.md has no tools index block')

const next = current.slice(0, start) + lines.join('\n') + current.slice(end + END.length)
if (process.argv.includes('--check')) {
  if (next !== current) {
    console.error('the tool index in skills/finance/SKILL.md is stale: run node scripts/skill-index.mjs')
    process.exit(1)
  }
  console.log('the tool index is current')
} else {
  writeFileSync(skillPath, next)
  console.log(`wrote ${[...groups.values()].flat().length} tool names`)
}
