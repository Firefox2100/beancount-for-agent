/**
 * The service's models are generated into `integrations/contract/openapi.json`; the plugin declares its own copies of
 * the ones it renders. This test reads both and fails on drift: a field the plugin declares but the service does not
 * have, or a field the service requires and the plugin forgot.
 *
 * The declarations are read from the source text because TypeScript types do not exist at runtime.
 */
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

interface Schema {
  properties?: Record<string, unknown>
  required?: string[]
}

const openapi = JSON.parse(
  readFileSync(new URL('../../contract/openapi.json', import.meta.url), 'utf8'),
) as { components: { schemas: Record<string, Schema> } }

const source = (path: string): string => readFileSync(new URL(path, import.meta.url), 'utf8')

/** The property names declared directly in `export interface <name> { … }`, ignoring nested object literals. */
function declared(file: string, name: string): string[] {
  const text = source(file)
  const head = `export interface ${name} {`
  const start = text.indexOf(head)
  if (start === -1) throw new Error(`${file} does not declare interface ${name}`)
  let depth = 1
  let end = start + head.length
  for (; end < text.length && depth > 0; end += 1) {
    const char = text[end]
    if (char === '{') depth += 1
    else if (char === '}') depth -= 1
  }
  const body = text.slice(start + head.length, end - 1)
  const fields: string[] = []
  let level = 1
  let buffer = ''
  const flush = (): void => {
    const match = /^\s*(?:readonly\s+)?([A-Za-z_$][\w$]*)\??\s*:/.exec(buffer)
    if (match !== null && match[1] !== undefined) fields.push(match[1])
    buffer = ''
  }
  for (const char of body) {
    if (char === '{') {
      level += 1
    } else if (char === '}') {
      level -= 1
    }
    if (level === 1 && (char === ';' || char === '\n')) {
      flush()
      continue
    }
    if (level === 1) buffer += char
  }
  flush()
  return fields
}

/** Where a plugin interface does not carry the contract's name. */
const SCHEMA: Record<string, string> = { Balance: 'AccountBalance' }

const PAIRS: { file: string; name: string }[] = [
  { file: '../src/client/api.ts', name: 'ReferenceRateStatus' },
  { file: '../src/client/api.ts', name: 'ReferenceValue' },
  { file: '../src/client/api.ts', name: 'PositionTotal' },
  { file: '../src/client/api.ts', name: 'PositionPoint' },
  { file: '../src/client/api.ts', name: 'AllocationItem' },
  { file: '../src/client/api.ts', name: 'FinancialPosition' },
  { file: '../src/client/api.ts', name: 'DueItem' },
  { file: '../src/format.ts', name: 'AccountInfo' },
  { file: '../src/format.ts', name: 'Balance' },
  { file: '../src/format.ts', name: 'DueItem' },
  { file: '../src/format.ts', name: 'Guidance' },
]

describe('the plugin’s copies of the service models', () => {
  it.each(PAIRS)('$name in $file matches the contract', ({ file, name }) => {
    const schemaName = SCHEMA[name] ?? name
    const schema = openapi.components.schemas[schemaName]
    expect(schema, `the contract has no schema ${schemaName}`).toBeDefined()
    const fields = declared(file, name)
    const known = Object.keys(schema?.properties ?? {})
    const extra = fields.filter(field => !known.includes(field))
    const missing = (schema?.required ?? []).filter(field => !fields.includes(field))
    expect({ extra, missing }).toEqual({ extra: [], missing: [] })
  })
})
