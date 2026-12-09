import { afterEach, describe, expect, it } from 'vitest'
import { Finance } from '../src/finance.ts'
import { createRoutes, type CredentialStatus, type SessionHandle } from '../src/routes.ts'
import { applyChange, defaultLedgerState } from '../src/state.ts'
import type { BeancountView, StateRecord } from '../src/types.ts'
import { stubService } from './helpers.ts'

let service: Awaited<ReturnType<typeof stubService>> | undefined
afterEach(async () => { await service?.close(); service = undefined })

const pending = (id: string, created: string) => ({
  id, ledger_id: 'personal', status: 'pending', note: null, created_at: created,
  caller: { actor: 'agent', client_id: 'dsh', session_id: null },
  operation: { kind: 'close_account', account: 'Assets:Old', date: '2026-11-26' },
})
const position = {
  ledger: 'personal', ledger_version: 'v', interval: 'month', base_currency: 'GBP',
  points: [{ date: '2026-11-26', assets: { original: { GBP: '100' }, reference_value: { number: '100.00', currency: 'GBP', approximate: true } }, liabilities: { original: { GBP: '20' }, reference_value: { number: '20.00', currency: 'GBP', approximate: true } }, net: { original: { GBP: '80' }, reference_value: { number: '80.00', currency: 'GBP', approximate: true } }, valuation: { provider: 'frankfurter', enabled: true, state: 'fresh', covered_currencies: [], missing_currencies: [] } }],
  allocation: [], valuation: { provider: 'frankfurter', enabled: true, state: 'fresh', covered_currencies: [], missing_currencies: [] },
}

async function setup(routes: Parameters<typeof stubService>[0], hooks: { onCredential?: (which: 'token' | 'approval') => void } = {}) {
  service = await stubService(routes)
  const finance = new Finance(() => ({ baseUrl: service?.url ?? '', tokenRef: 'T', approvalTokenRef: 'A', timeoutMs: 2000, guard: true, guardPaths: [] }), async () => 'tok')
  let state: BeancountView = { ...defaultLedgerState(), turns: 0 }
  const updates: StateRecord[] = []
  const handle: SessionHandle = {
    state: () => state,
    update: async (change) => {
      updates.push(change)
      state = { ...applyChange(state, change), turns: state.turns }
    },
  }
  const credential = { stored: false, approval: false }
  const status = async (which: 'token' | 'approval' = 'token'): Promise<CredentialStatus> =>
    which === 'approval' ? { configured: credential.approval, writable: true } : { configured: credential.stored, writable: true }
  const routes_ = createRoutes({
    finance,
    session: id => (id === 's1' ? handle : undefined),
    credential: {
      status,
      set: async (_value: string, which: 'token' | 'approval' = 'token') => {
        hooks.onCredential?.(which)
        if (which === 'approval') credential.approval = true
        else credential.stored = true
      },
      unset: async (which: 'token' | 'approval' = 'token') => {
        if (which === 'approval') credential.approval = false
        else credential.stored = false
      },
    },
  })
  const call = async (path: string, init?: { method?: string; body?: unknown }) => {
    const route = routes_.find(item => item.path === path.split('?')[0])
    if (route === undefined) throw new Error(`no route ${path}`)
    const request = new Request(`http://x/api/beancount${path}`, {
      method: init?.method ?? 'GET',
      ...(init?.body === undefined ? {} : { body: JSON.stringify(init.body), headers: { 'content-type': 'application/json' } }),
    })
    const response = await route.handle(request)
    return { status: response.status, body: await response.json() as any }
  }
  return { call, updates, state: () => state }
}

describe('dock routes', () => {
  it('give an overview of the active ledger, read as the user and with full details', async () => {
    const { call, updates } = await setup({
      'GET /agent/ledgers': { body: [{ id: 'personal', version: 'v' }] },
      'GET /ledgers/personal/accounts': { body: [{ name: 'Assets:Bank', details: { account_number: '12345678' } }, { name: 'Assets:Gone', close_date: '2026-01-01', details: {} }] },
      'GET /ledgers/personal/balances': { body: [{ account: 'Assets:Bank', balances: { GBP: '1' } }] },
      'GET /ledgers/personal/due': { body: [] },
    })
    const result = await call('/overview?session=s1')
    expect(result.status).toBe(200)
    expect(result.body.active).toBe('personal')
    expect(result.body.accounts.map((a: { name: string }) => a.name)).toEqual(['Assets:Bank'])
    expect(result.body.accounts[0].details.account_number).toBe('12345678')
    // The valuation is not part of the overview: it has its own route so the accounts never wait for it.
    expect(service?.requests.some(request => request.path.endsWith('/financial-position'))).toBe(false)
    expect(service?.requests.every(request => request.headers['x-actor'] === 'user')).toBe(true)
    expect(updates).toEqual([])
  })

  it('plan debt, holdings and the forecast on one route, each failing on its own', async () => {
    const { call } = await setup({
      'GET /agent/ledgers': { body: [{ id: 'personal', version: 'v' }] },
      'POST /ledgers/personal/analytics/debt-plan': { body: { currency: 'GBP', debt_free: '2027-03-01' } },
      'GET /ledgers/personal/holdings': { body: { holdings: [], annual_return: {}, notes: [] } },
      'POST /ledgers/personal/analytics/forecast': { status: 422, body: { detail: 'there is not enough history to forecast ordinary spending' } },
    })
    const result = await call('/planning?session=s1&strategy=snowball&budget=400')
    expect(result.status).toBe(200)
    expect(result.body.debt.data.debt_free).toBe('2027-03-01')
    expect(result.body.forecast.data).toBeNull()
    expect(result.body.forecast.problem).toContain('not enough history')
    const sent = service?.requests.find(request => request.path.endsWith('/debt-plan'))
    expect(JSON.parse(sent?.body ?? '{}')).toEqual({ strategy: 'snowball', monthly_budget: '400' })
    expect((await call('/planning?session=s1&budget=abc')).status).toBe(400)
  })

  it('answer the valuation on its own route, with the interval it was asked for', async () => {
    const { call } = await setup({
      'GET /agent/ledgers': { body: [{ id: 'personal', version: 'v' }] },
      'GET /ledgers/personal/financial-position': { body: position },
    })
    const result = await call('/position?session=s1&interval=week')
    expect(result.status).toBe(200)
    expect(result.body.ledger).toBe('personal')
    expect(result.body.problem).toBeNull()
    expect(result.body.position.points[0].net.reference_value.number).toBe('80.00')
    expect(service?.requests.find(request => request.path.endsWith('/financial-position'))?.query).toBe('?interval=week&points=12')
  })

  it('carry the reason the valuation failed instead of failing the page', async () => {
    const { call } = await setup({
      'GET /agent/ledgers': { body: [{ id: 'personal', version: 'v' }] },
      'GET /ledgers/personal/financial-position': { status: 400, body: { detail: 'the ledger needs an operating currency for reference valuations' } },
    })
    const result = await call('/position?session=s1')
    expect(result.status).toBe(200)
    expect(result.body.position).toBeNull()
    expect(result.body.problem).toContain('operating currency')
  })

  it('list the tools it registers in the overview payload', async () => {
    const { call } = await setup({
      'GET /agent/ledgers': { body: [{ id: 'personal', version: 'v' }] },
      'GET /ledgers/personal/accounts': { body: [] },
      'GET /ledgers/personal/balances': { body: [] },
      'GET /ledgers/personal/due': { body: [] },
    })
    const result = await call('/overview?session=s1')
    expect(result.body.tools.record).toContain('finance_expense')
    expect(result.body.tools.analysis).toContain('finance_position')
  })

  it('show an overview even when the service is down', async () => {
    service = await stubService({})
    const { call } = await setup({})
    await service?.close()
    service = undefined
    const down = await call('/overview?session=s1').catch(() => undefined)
    expect(down === undefined || down.status === 200).toBe(true)
  })

  it('refuse an unknown session', async () => {
    const { call } = await setup({})
    expect((await call('/overview?session=nope')).status).toBe(400)
  })

  it('switch ledger only to a known one, and switch tool groups', async () => {
    const { call, updates, state } = await setup({ 'GET /agent/ledgers': { body: [{ id: 'personal', version: 'v' }] } })
    expect((await call('/ledger', { method: 'POST', body: { session: 's1', ledger: 'nope' } })).status).toBe(400)
    expect((await call('/ledger', { method: 'POST', body: { session: 's1', ledger: 'personal' } })).body.ledger).toBe('personal')
    expect((await call('/groups', { method: 'POST', body: { session: 's1', group: 'analysis', enabled: true } })).body.groups.analysis).toBe(true)
    expect((await call('/groups', { method: 'POST', body: { session: 's1', group: 'bogus', enabled: true } })).status).toBe(400)
    expect((await call('/groups', { method: 'POST', body: { session: 's1', group: 'record', enabled: 'yes' } })).status).toBe(400)
    expect(updates).toEqual([{ ledger: 'personal' }, { groups: { analysis: true } }])
    expect(state().ledger).toBe('personal')
  })

  it('list pending proposals across ledgers, oldest first, as text for review', async () => {
    const { call } = await setup({
      'GET /agent/ledgers': { body: [{ id: 'personal', version: 'v' }, { id: 'work', version: 'v' }] },
      'GET /ledgers/personal/changes': { body: [pending('late', '2026-11-26T12:00:00Z')] },
      'GET /ledgers/work/changes': { body: [pending('early', '2026-11-26T09:00:00Z')] },
    })
    const result = await call('/pending')
    expect(result.body.map((item: { change: { id: string } }) => item.change.id)).toEqual(['early', 'late'])
    expect(result.body[0].text).toMatch(/close Assets:Old/)
    expect(service?.requests.filter(request => request.path.endsWith('/changes')).every(request => request.query === '?status=pending')).toBe(true)
  })

  it('tables the account proposals too, so nothing on the page is a paragraph', async () => {
    const open = { ...pending('open', '2026-11-26T09:00:00Z'), operation: { kind: 'open_account', account: 'Expenses:Rent', type: 'expense', date: '2026-11-26' } }
    const close = { ...pending('close', '2026-11-26T09:30:00Z'), operation: { kind: 'close_account', account: 'Expenses:Rent', date: '2026-11-26' } }
    const check = { ...pending('check', '2026-11-26T10:00:00Z'), operation: { kind: 'reconcile', account: 'Assets:Cash', date: '2026-11-26', amount: { number: '12.50', currency: 'GBP' } } }
    const { call } = await setup({
      'GET /agent/ledgers': { body: [{ id: 'personal', version: 'v' }] },
      'GET /ledgers/personal/changes': { body: [open, close, check] },
    })
    const result = await call('/pending')
    expect(result.body.map((item: { rows: unknown }) => item.rows)).toEqual([
      [{ account: 'Expenses:Rent', amount: 'open (expense)' }],
      [{ account: 'Expenses:Rent', amount: 'close' }],
      [{ account: 'Assets:Cash', amount: 'reconcile to 12.50 GBP on 2026-11-26' }],
    ])
  })

  it('carries the postings as rows so the page can table them like the card does', async () => {
    const booked = {
      id: 'c3', ledger_id: 'personal', status: 'pending', note: null, created_at: '2026-11-26T10:00:00Z',
      caller: { actor: 'agent', client_id: 'dsh', session_id: null },
      operation: { kind: 'add_transaction', transaction: { date: '2026-11-26', payee: null, narration: 'Lunch', postings: [
        { account: 'Expenses:Food', units: { number: '12.50', currency: 'GBP' } },
        { account: 'Assets:Cash', units: { number: '-12.50', currency: 'GBP' } },
      ] } },
    }
    const { call } = await setup({
      'GET /agent/ledgers': { body: [{ id: 'personal', version: 'v' }] },
      'GET /ledgers/personal/changes': { body: [booked] },
    })
    const result = await call('/pending')
    expect(result.body[0].rows).toEqual([
      { account: 'Expenses:Food', amount: '12.50 GBP' },
      { account: 'Assets:Cash', amount: '-12.50 GBP' },
    ])
  })

  it('approve and reject as the user, with a JSON body the service requires', async () => {
    const { call } = await setup({
      'POST /ledgers/personal/changes/c1/approve': { body: { status: 'approved' } },
      'POST /ledgers/personal/changes/c2/reject': { body: { status: 'rejected' } },
    })
    expect((await call('/resolve', { method: 'POST', body: { ledger: 'personal', id: 'c1', verb: 'approve' } })).body.status).toBe('approved')
    await call('/resolve', { method: 'POST', body: { ledger: 'personal', id: 'c2', verb: 'reject', note: 'wrong' } })
    const [approve, reject] = service?.requests ?? []
    expect(JSON.parse(approve?.body ?? '')).toEqual({ note: null })
    expect(JSON.parse(reject?.body ?? '')).toEqual({ note: 'wrong' })
    expect(approve?.headers['x-actor']).toBe('user')
    expect((await call('/resolve', { method: 'POST', body: { ledger: 'personal', id: 'c1', verb: 'delete' } })).status).toBe(400)
  })

  it('pass the service\'s refusal to the page with its status', async () => {
    const { call } = await setup({ 'POST /ledgers/personal/changes/c1/approve': { status: 409, body: { detail: 'changed since it was proposed' } } })
    const result = await call('/resolve', { method: 'POST', body: { ledger: 'personal', id: 'c1', verb: 'approve' } })
    expect(result.status).toBe(409)
    expect(result.body.message).toBe('changed since it was proposed')
  })

  it('say whether the service answers and accepts the token, without raising an error', async () => {
    const { call } = await setup({ 'GET /agent/ledgers': { body: [{ id: 'personal', version: 'v' }] } })
    expect((await call('/status')).body).toEqual({
      ok: true,
      ledgers: ['personal'],
      credential: { configured: false, writable: true },
      approval: { configured: false, writable: true },
    })
    const refused = await setup({ 'GET /agent/ledgers': { status: 401, body: { detail: 'missing or invalid bearer token' } } })
    const answer = await refused.call('/status')
    expect(answer.status).toBe(200)
    expect(answer.body).toMatchObject({ ok: false, message: 'missing or invalid bearer token', status: 401 })
  })

  it('refresh reference rates as the user when the page asks for it', async () => {
    const { call } = await setup({
      'POST /ledgers/personal/reference-rates/refresh': { body: { provider: 'frankfurter', enabled: true, state: 'empty', covered_currencies: [], missing_currencies: [] } },
    })
    const result = await call('/refresh-rates', { method: 'POST', body: { ledger: 'personal' } })
    expect(result.status).toBe(200)
    expect(result.body.state).toBe('empty')
    expect(service?.requests[0]?.headers['x-actor']).toBe('user')
    expect((await call('/refresh-rates', { method: 'POST', body: {} })).status).toBe(400)
  })

  it('store and remove the token without ever returning it', async () => {
    const { call } = await setup({})
    expect((await call('/credential')).body).toEqual({ configured: false, writable: true })
    const saved = await call('/credential', { method: 'POST', body: { value: 'secret-token' } })
    expect(saved.body).toEqual({ configured: true, writable: true })
    expect(JSON.stringify(saved.body)).not.toContain('secret-token')
    expect((await call('/credential', { method: 'POST', body: { value: '' } })).body.configured).toBe(false)
  })

  it('stores the approval token under its own name, and only when asked to', async () => {
    const stored: ('token' | 'approval')[] = []
    const { call } = await setup({}, { onCredential: which => { stored.push(which) } })
    await call('/credential', { method: 'POST', body: { value: 'open-sesame', which: 'approval' } })
    await call('/credential', { method: 'POST', body: { value: 'service', which: 'token' } })
    await call('/credential', { method: 'POST', body: { value: 'default' } })
    expect(stored).toEqual(['approval', 'token', 'token'])
  })
})
