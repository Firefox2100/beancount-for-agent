/**
 * What the dock page asks of the host. These run as the signed-in user, never as the model. Approving from the page
 * happens only here; approving from the conversation goes through `finance_review` (tools.ts), which also resolves the
 * service call as the user and only after they answered its card. Each handler is a plain function of a Request, so it
 * is tested without DSH.
 */
import { describeChange } from '@beancount-mcp/client'
import { FinanceError, type Finance } from './finance.ts'
import { postingRows, type AccountInfo, type Balance, type Change, type DueItem, type FinancialPosition, type Guidance, type LedgerInfo } from './format.ts'
import { isGroup } from './state.ts'
import { CATALOGUE } from './tools.ts'
import type { BeancountView, StateRecord } from './types.ts'

/** The valuation may walk a year of points and ask the rate provider once; it gets longer than a plain request. */
const POSITION_TIMEOUT_MS = 60_000

export interface SessionHandle {
  state(): BeancountView
  update(change: StateRecord): Promise<void>
}

export interface CredentialStatus {
  configured: boolean
  writable: boolean
  source?: string
}

export interface RouteDeps {
  finance: Finance
  session(id: string): SessionHandle | undefined
  credential: {
    status(which?: 'token' | 'approval'): Promise<CredentialStatus>
    set(value: string, which?: 'token' | 'approval'): Promise<void>
    unset(which?: 'token' | 'approval'): Promise<void>
  }
  /** The tools this deployment actually offers, so the page never lists one the service cannot do. */
  tools?: Record<'core' | 'record' | 'analysis', readonly string[]>
}

export interface Route {
  path: string
  methods: readonly ('GET' | 'POST')[]
  handle(request: Request): Promise<Response>
}

export const json = (value: unknown, status = 200): Response =>
  new Response(JSON.stringify(value), { status, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } })

class BadRequest extends Error {}

async function body(request: Request): Promise<Record<string, unknown>> {
  try {
    const value: unknown = await request.json()
    if (value !== null && typeof value === 'object' && !Array.isArray(value)) return value as Record<string, unknown>
  } catch { /* falls through to the refusal below */ }
  throw new BadRequest('the body must be a JSON object')
}

function text(values: Record<string, unknown>, key: string, required = true): string {
  const value = values[key]
  if (typeof value === 'string' && value !== '') return value
  if (required) throw new BadRequest(`${key} is required`)
  return ''
}

const id = (value: string): string => encodeURIComponent(value)

/** Wrap a handler so a failure becomes a JSON answer the page can show, never a bare 500. */
const guarded = (handler: (request: Request) => Promise<Response>) => async (request: Request): Promise<Response> => {
  try {
    return await handler(request)
  } catch (error) {
    if (error instanceof BadRequest) return json({ message: error.message }, 400)
    if (error instanceof FinanceError) return json({ message: error.message }, error.status !== undefined && error.status >= 400 && error.status < 600 ? error.status : 502)
    return json({ message: error instanceof Error ? error.message : String(error) }, 500)
  }
}

export function createRoutes(deps: RouteDeps): Route[] {
  const { finance } = deps

  const sessionOf = (value: string | null): SessionHandle => {
    const found = value === null ? undefined : deps.session(value)
    if (found === undefined) throw new BadRequest('no such session')
    return found
  }

  const route = (path: string, methods: Route['methods'], handler: (request: Request) => Promise<Response>): Route => ({ path, methods, handle: guarded(handler) })

  return [
    route('/overview', ['GET'], async (request) => {
      const url = new URL(request.url)
      const handle = sessionOf(url.searchParams.get('session'))
      const interval = url.searchParams.get('interval') ?? 'month'
      if (interval !== 'week' && interval !== 'month') throw new BadRequest('interval must be week or month')
      const state = handle.state()
      const tools = deps.tools ?? CATALOGUE
      let ledgers: LedgerInfo[]
      try {
        ledgers = await finance.user<LedgerInfo[]>('GET', '/agent/ledgers')
      } catch (error) {
        return json({ state, service: error instanceof Error ? error.message : String(error), ledgers: [], accounts: [], balances: [], due: [], tools })
      }
      const active = state.ledger ?? (ledgers.length === 1 ? ledgers[0]?.id ?? null : null)
      if (active === null) return json({ state, service: 'ok', ledgers, active, accounts: [], balances: [], due: [], tools })
      // The valuation lives on its own route: it walks every point and may ask the rate provider, so the page asks
      // for it separately and the accounts never wait for it.
      const [accounts, balances, due, guidance] = await Promise.all([
        finance.user<AccountInfo[]>('GET', `/ledgers/${id(active)}/accounts`),
        finance.user<Balance[]>('GET', `/ledgers/${id(active)}/balances`),
        finance.user<DueItem[]>('GET', `/ledgers/${id(active)}/due`, { query: { within_days: 30 } }).catch(() => [] as DueItem[]),
        finance.user<Guidance>('GET', '/agent/preferences', { query: { ledger: active } }).catch(() => null),
      ])
      return json({ state, service: 'ok', ledgers, active, accounts: accounts.filter(account => !account.close_date), balances, due, tools, guidance })
    }),

    route('/position', ['GET'], async (request) => {
      const url = new URL(request.url)
      const handle = sessionOf(url.searchParams.get('session'))
      const interval = url.searchParams.get('interval') ?? 'month'
      if (interval !== 'week' && interval !== 'month') throw new BadRequest('interval must be week or month')
      const state = handle.state()
      const ledgers = await finance.user<LedgerInfo[]>('GET', '/agent/ledgers')
      const active = state.ledger ?? (ledgers.length === 1 ? ledgers[0]?.id ?? null : null)
      if (active === null) return json({ ledger: null, position: null, problem: null })
      // A service older than this route answers 404, a ledger without an operating currency answers 422 and a slow
      // rate provider answers late: each of them travels to the page as a sentence instead of an empty panel.
      try {
        const position = await finance.user<FinancialPosition>('GET', `/ledgers/${id(active)}/financial-position`, { query: { interval, points: 12 }, timeoutMs: POSITION_TIMEOUT_MS })
        return json({ ledger: active, position, problem: null })
      } catch (error) {
        return json({ ledger: active, position: null, problem: error instanceof Error ? error.message : String(error) })
      }
    }),

    // Planning reads three things that can each fail for their own reason (no debt, no prices, too little history),
    // so each travels as data or as a sentence and one failure never blanks the tab.
    route('/planning', ['GET'], async (request) => {
      const url = new URL(request.url)
      const handle = sessionOf(url.searchParams.get('session'))
      const strategy = url.searchParams.get('strategy') ?? 'avalanche'
      if (strategy !== 'avalanche' && strategy !== 'snowball' && strategy !== 'minimum') throw new BadRequest('strategy must be avalanche, snowball or minimum')
      const budget = url.searchParams.get('budget') ?? ''
      if (budget !== '' && !/^\d+(\.\d{1,2})?$/.test(budget)) throw new BadRequest('budget must be a plain amount such as 400')
      const state = handle.state()
      const ledgers = await finance.user<LedgerInfo[]>('GET', '/agent/ledgers')
      const active = state.ledger ?? (ledgers.length === 1 ? ledgers[0]?.id ?? null : null)
      if (active === null) return json({ ledger: null })
      const settled = async <T>(run: Promise<T>): Promise<{ data: T | null; problem: string | null }> => {
        try { return { data: await run, problem: null } } catch (error) { return { data: null, problem: error instanceof Error ? error.message : String(error) } }
      }
      const [debt, holdings, forecast] = await Promise.all([
        settled(finance.user('POST', `/ledgers/${id(active)}/analytics/debt-plan`, { body: { strategy, ...(budget === '' ? {} : { monthly_budget: budget }) } })),
        settled(finance.user('GET', `/ledgers/${id(active)}/holdings`)),
        settled(finance.user('POST', `/ledgers/${id(active)}/analytics/forecast`, { body: { horizon_days: 90 } })),
      ])
      return json({ ledger: active, debt, holdings, forecast })
    }),

    route('/ledger', ['POST'], async (request) => {
      const values = await body(request)
      const handle = sessionOf(text(values, 'session'))
      const ledger = text(values, 'ledger')
      const known = await finance.user<LedgerInfo[]>('GET', '/agent/ledgers')
      if (!known.some(item => item.id === ledger)) throw new BadRequest(`there is no ledger ${ledger}`)
      await handle.update({ ledger })
      return json(handle.state())
    }),

    route('/groups', ['POST'], async (request) => {
      const values = await body(request)
      const handle = sessionOf(text(values, 'session'))
      const group = text(values, 'group')
      if (!isGroup(group)) throw new BadRequest(`unknown tool group ${group}`)
      if (typeof values.enabled !== 'boolean') throw new BadRequest('enabled must be true or false')
      await handle.update({ groups: { [group]: values.enabled } })
      return json(handle.state())
    }),

    route('/pending', ['GET'], async () => {
      const ledgers = await finance.user<LedgerInfo[]>('GET', '/agent/ledgers')
      const lists = await Promise.all(ledgers.map(async ({ id: ledger }) => {
        const changes = await finance.user<Change[]>('GET', `/ledgers/${id(ledger)}/changes`, { query: { status: 'pending' } })
        return changes.map(change => ({ ledger, change, text: describeChange(change), rows: postingRows(change) }))
      }))
      return json(lists.flat().sort((a, b) => String(a.change.created_at).localeCompare(String(b.change.created_at))))
    }),

    route('/resolve', ['POST'], async (request) => {
      const values = await body(request)
      const verb = text(values, 'verb')
      if (verb !== 'approve' && verb !== 'reject') throw new BadRequest('verb must be approve or reject')
      const note = text(values, 'note', false)
      const result = await finance.user<{ status: string }>('POST', `/ledgers/${id(text(values, 'ledger'))}/changes/${id(text(values, 'id'))}/${verb}`, { body: { note: note === '' ? null : note } })
      return json({ status: result.status })
    }),

    route('/status', ['GET'], async () => {
      const credential = await deps.credential.status()
      const approval = await deps.credential.status('approval')
      try {
        const ledgers = await finance.user<LedgerInfo[]>('GET', '/agent/ledgers')
        const reference = await finance.user<FinancialPosition['valuation']>('GET', '/agent/reference-rates/status').catch(() => undefined)
        return json({ ok: true, ledgers: ledgers.map(item => item.id), credential, approval, ...(reference === undefined ? {} : { reference }) })
      } catch (error) {
        return json({ ok: false, message: error instanceof Error ? error.message : String(error), status: error instanceof FinanceError ? error.status ?? null : null, credential, approval })
      }
    }),

    route('/refresh-rates', ['POST'], async (request) => {
      const values = await body(request)
      return json(await finance.user<FinancialPosition['valuation']>('POST', `/ledgers/${id(text(values, 'ledger'))}/reference-rates/refresh`))
    }),

    route('/credential', ['GET', 'POST'], async (request) => {
      if (request.method === 'GET') return json(await deps.credential.status())
      const values = await body(request)
      const which = values.which === 'approval' ? 'approval' : 'token'
      const value = typeof values.value === 'string' ? values.value.trim() : ''
      if (value === '') await deps.credential.unset(which)
      else await deps.credential.set(value, which)
      return json(await deps.credential.status(which))
    }),
  ]
}
