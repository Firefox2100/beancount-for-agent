/**
 * The skill is what the model reads before it acts; `CATALOGUE` is what the plugin registers. Keeping the tool index
 * inside the skill generated from the catalogue is what stops the two from describing different plugins.
 */
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { CATALOGUE } from '../src/tools.ts'

const skill = readFileSync(new URL('../skills/finance/SKILL.md', import.meta.url), 'utf8')
const BEGIN = '<!-- tools:begin -->'
const END = '<!-- tools:end -->'

const line = (title: string, names: readonly string[]): string =>
  `- **${title}**: ${names.map(name => `\`${name}\``).join(', ')}.`

const expected = [
  BEGIN,
  line('Core, always on', CATALOGUE.core),
  line('Record, on by default', CATALOGUE.record),
  line('Analysis, off until the user switches it on with /finance tools analysis on', CATALOGUE.analysis),
  END,
].join('\n')

describe('the finance skill', () => {
  it('lists every tool in the group it is registered in', () => {
    expect(skill).toContain(expected)
  })

  it('mentions only tools that exist', () => {
    const known = new Set([...CATALOGUE.core, ...CATALOGUE.record, ...CATALOGUE.analysis, 'finance_review'])
    const mentioned = [...skill.matchAll(/finance_[a-z_]+/g)].map(match => match[0])
    const unknown = [...new Set(mentioned)].filter(name => !known.has(name))
    expect(unknown).toEqual([])
  })
})
