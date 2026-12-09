import type { BeancountView } from '../types.ts'
import type { Guidance } from '../format.ts'

export interface AccountRow {
  name: string
  aliases?: string[]
  type?: string | null
  currencies: string[]
  description?: string | null
  details: Record<string, string>
}

export interface OverviewData {
  state: BeancountView
  service: string
  ledgers: { id: string }[]
  active: string | null
  accounts: AccountRow[]
  balances: { account: string; balances: Record<string, string> }[]
  due: DueItem[]
  /** The user's standing rules for agents and the other names they give accounts; absent from an older service. */
  guidance?: Guidance | null
  /** The tool names each group switches on, so the page can say what a group holds before it is turned on. */
  tools?: Record<'core' | 'record' | 'analysis', string[]>
}

/** The valuation on its own request: it is slow, and the accounts must not wait for it. */
export interface PositionData {
  ledger: string | null
  position: FinancialPosition | null
  /** Why the valuation is missing, when it is: the page says so rather than leaving the section out. */
  problem: string | null
}

export type Interval = 'week' | 'month'
export interface ReferenceRateStatus {
  provider: string
  enabled: boolean
  base_currency?: string | null
  observed_on?: string | null
  fetched_at?: string | null
  state: 'disabled' | 'empty' | 'fresh' | 'stale' | 'refreshing' | 'unavailable'
  covered_currencies: string[]
  missing_currencies: string[]
  message?: string | null
}
export interface ReferenceValue { number: string; currency: string; approximate: boolean }
export interface PositionTotal { original: Record<string, string>; reference_value?: ReferenceValue | null }
export interface PositionPoint {
  date: string
  assets: PositionTotal
  liabilities: PositionTotal
  net: PositionTotal
  valuation: ReferenceRateStatus
}
export interface AllocationItem {
  account: string
  original: Record<string, string>
  reference_value?: ReferenceValue | null
  share?: string | null
}
export interface FinancialPosition {
  ledger: string
  ledger_version: string
  interval: Interval
  base_currency: string
  points: PositionPoint[]
  allocation: AllocationItem[]
  valuation: ReferenceRateStatus
  /** What one unit of each held currency is worth in the base currency, as valued today. */
  rates?: Record<string, string>
}
export interface DueItem {
  account: string
  description?: string | null
  owed: Record<string, string>
  unbilled: Record<string, string>
  due_date?: string | null
  days_until_due?: number | null
}

export interface Settled<T> { data: T | null; problem: string | null }
export interface DebtPlanData {
  currency: string; strategy: string; monthly_budget: string; total_owed: string
  debts: { account: string; balance: string; rate: string; rate_source: string; minimum: string; paid_off: string | null; interest: string }[]
  debt_free: string | null; total_interest: string; interest_saved: string | null; assumptions: string[]; notes: string[]
}
export interface HoldingsData {
  holdings: { account: string; commodity: string; units: string; cost: string; cost_currency: string; value: string | null; gain: string | null }[]
  annual_return: Record<string, string>; notes: string[]
}
export interface ForecastData {
  currency: string; starting_balance: string; method: string; confidence: string
  lowest: { low: string; middle: string; date_of_middle_low: string; chance_below_buffer: string }
  notes: string[]
}
export interface PlanningData { ledger: string | null; debt?: Settled<DebtPlanData>; holdings?: Settled<HoldingsData>; forecast?: Settled<ForecastData> }

export interface PendingItem {
  ledger: string
  text: string
  /** The postings the change would record, so the page can show the same table as the card. */
  rows?: { account: string; amount: string }[]
  change: { id: string; created_at: string; note: string | null; caller: { actor: string; client_id: string | null } }
}

export interface ConnectionStatus {
  ok: boolean
  message?: string
  status?: number | null
  ledgers?: string[]
  credential: { configured: boolean; writable: boolean; source?: string }
  /** Whether the approval token is stored; only needed when the service asks for one. */
  approval?: { configured: boolean; writable: boolean; source?: string }
  reference?: ReferenceRateStatus
}

const PREFIX = '/api/beancount'

/** An answer the page can show: the host's own message when it gave one, else the status. */
async function failure(response: Response): Promise<Error> {
  try {
    const body = await response.json() as { message?: string }
    if (typeof body.message === 'string') return new Error(body.message)
  } catch { /* a body that is not JSON says nothing more */ }
  return new Error(`${response.status}`)
}

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${PREFIX}${path}`, { credentials: 'same-origin', ...(signal === undefined ? {} : { signal }) })
  if (!response.ok) throw await failure(response)
  return await response.json() as T
}

export async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await fetch(`${PREFIX}${path}`, { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
  if (!response.ok) throw await failure(response)
  return await response.json() as T
}
