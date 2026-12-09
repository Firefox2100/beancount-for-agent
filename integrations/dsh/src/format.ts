/** Plain-text renderings of what the service returns, short enough for a small model to read and quote. */
import { describeChange } from '@beancount-mcp/client'

export interface Amount { number: string; currency: string }
export interface AccountInfo {
  name: string
  open_date: string
  type?: string | null
  currencies: string[]
  description?: string | null
  aliases?: string[]
  recipes: string[]
  details: Record<string, string>
  close_date?: string | null
}
export interface Balance { account: string; balances: Record<string, string> }
export interface Posting { account: string; units?: Amount | null; price?: Amount | null }
export interface Transaction { id: string; date: string; payee?: string | null; narration: string; postings: Posting[] }
export interface Recipe { id: string; title: string; description: string; params_schema: { properties?: Record<string, unknown>; required?: string[] } }
export interface OpenItems { account: string; items: { link: string; opened: string; payee?: string | null; narration: string; balances: Record<string, string> }[]; unlinked?: Record<string, string> }
export interface DueItem { account: string; due_date?: string | null; owed: Record<string, string>; unbilled?: Record<string, string>; autopay_from?: string | null; next_statement?: string | null }
export interface PoolStatus { name: string; limit: Amount; used: string; available: string; unconverted?: Record<string, string> }
export interface LedgerInfo { id: string; version: string }
/** The user's standing instructions for agents: rules, the other names they give accounts, and the service's notice. */
export interface Guidance {
  preferences: Record<string, string>
  aliases: Record<string, string[]>
  notice?: string
}
export interface FinancialPosition {
  base_currency: string
  interval: 'week' | 'month'
  points: Array<{
    date: string
    assets: { original: Record<string, string>; reference_value?: Amount | null }
    liabilities: { original: Record<string, string>; reference_value?: Amount | null }
    net: { original: Record<string, string>; reference_value?: Amount | null }
  }>
  valuation: { state: string; observed_on?: string | null; missing_currencies?: string[] }
}
export type Change = Parameters<typeof describeChange>[0]

const money = (amounts: Record<string, string>): string =>
  Object.entries(amounts).map(([currency, number]) => `${number} ${currency}`).join(', ')

export function ledgers(items: LedgerInfo[], active: string | null): string {
  if (items.length === 0) return 'There are no ledgers yet.'
  return items.map(item => `${item.id}${item.id === active ? ' (active)' : ''}`).join('\n')
}

/** What the conversation needs before it does anything: where it is, what is around, what wants attention. */
export interface OverviewInput {
  ledger: string
  accounts: AccountInfo[]
  due: DueItem[]
  budgets: { state: string; title: string; spent: string; limit: Amount; every: string }[]
  checks: { severity: string; title: string }[]
  pending: number
  groups: { record: boolean; analysis: boolean }
}

export function overviewLedgers(items: { id: string }[], active: string | null): string {
  const names = items.map((item) => item.id).join(', ')
  if (items.length === 0) return 'There are no ledgers yet. Create one with finance_create_ledger.'
  if (active === null && items.length > 1) return `Several ledgers exist (${names}) and this conversation has not chosen one. Call finance_use_ledger first, then finance_overview again.`
  return `There is nothing to summarise yet (${names}).`
}

export function overview(input: OverviewInput): string {
  const roots = ['Assets', 'Liabilities', 'Equity', 'Income', 'Expenses']
  const counted = roots
    .map((root) => [root, input.accounts.filter((account) => account.name.split(':')[0] === root).length] as const)
    .filter(([, count]) => count > 0)
  const currencies = [...new Set(input.accounts.flatMap((account) => account.currencies))].sort((left, right) => left.localeCompare(right))
  const count = input.accounts.length
  const lines = [
    `Ledger ${input.ledger}: ${String(count)} open ${count === 1 ? 'account' : 'accounts'} (${counted.map(([root, perRoot]) => `${root} ${String(perRoot)}`).join(', ') || 'none'}), in ${currencies.length === 0 ? 'no currency yet' : currencies.join(', ')}.`,
  ]
  lines.push(input.due.length === 0
    ? 'Nothing is due within 30 days.'
    : `Due within 30 days: ${input.due.map((item) => `${item.account} ${money(item.owed)}${item.due_date == null ? '' : ` on ${item.due_date}`}${item.autopay_from == null ? '' : ` (autopay from ${item.autopay_from})`}`).join('; ')}.`)
  const states = ['over', 'ahead', 'ok']
  const byState = states.map((state) => [state, input.budgets.filter((budget) => budget.state === state).length] as const).filter(([, count]) => count > 0)
  const worst = input.budgets.find((budget) => budget.state === 'over') ?? input.budgets[0]
  lines.push(input.budgets.length === 0
    ? 'No budgets are set.'
    : `Budgets: ${String(input.budgets.length)} (${byState.map(([state, count]) => `${String(count)} ${state}`).join(', ')}), ${worst === undefined ? '' : `e.g. ${worst.title} ${worst.spent} of ${worst.limit.number} ${worst.limit.currency} per ${worst.every}`}.`)
  const errors = input.checks.filter((check) => check.severity === 'error').length
  lines.push(input.checks.length === 0
    ? 'Nothing stands out in the books.'
    : `Checks: ${String(input.checks.length)}${errors === 0 ? '' : `, ${String(errors)} of them errors`} — ${input.checks.slice(0, 3).map((check) => check.title).join('; ')}${input.checks.length > 3 ? '; …' : ''}.`)
  lines.push(`${String(input.pending)} proposal(s) are waiting for the user. Tool groups: record ${input.groups.record ? 'on' : 'off'}, analysis ${input.groups.analysis ? 'on' : 'off'}.`)
  lines.push('Next: finance_balances for detail, finance_due for dates, finance_report for a period, finance_checks for what to fix, finance_proposals for what is waiting.')
  return lines.join('\n')
}

export function hasGuidance(guidance: Guidance | null): boolean {
  return guidance !== null && (Object.keys(guidance.preferences).length > 0 || Object.keys(guidance.aliases).length > 0)
}

export function preferences(guidance: Guidance): string {
  const rules = Object.entries(guidance.preferences)
  const names = Object.entries(guidance.aliases)
  if (rules.length === 0 && names.length === 0) return 'The user has set no standing rules or other account names. When they tell you one that should hold from now on, propose it with finance_propose_setup (item preference or aliases).'
  const lines = ['The user\'s standing rules (follow them unless the user says otherwise now):']
  lines.push(...(rules.length === 0 ? ['  none'] : rules.map(([id, text]) => `  - ${text} (${id})`)))
  if (names.length > 0) lines.push('Other names for accounts (any of them can be passed as the account):', ...names.map(([account, aliases]) => `  ${account}: ${aliases.join(', ')}`))
  return lines.join('\n')
}

export function accountTypes(items: { name: string; description: string; recipes: string[] }[]): string {
  if (items.length === 0) return 'The service lists no account types.'
  return items.map((kind) => {
    const recipes = kind.recipes.length > 0 ? `  recipes: ${kind.recipes.join(', ')}` : '  no recipes'
    return `${kind.name} — ${kind.description}\n${recipes}`
  }).join('\n')
}

export function accounts(items: AccountInfo[]): string {
  if (items.length === 0) return 'No accounts yet.'
  return items.map((account) => {
    const head = [account.type, account.currencies.join('/')].filter(Boolean).join(', ')
    const bank = Object.entries(account.details).map(([key, value]) => `${key.replace(/_/g, ' ')} ${value}`).join(', ')
    const lines = [`${account.name}${head === '' ? '' : ` (${head})`}`]
    if (account.description) lines.push(`  ${account.description}`)
    if ((account.aliases ?? []).length > 0) lines.push(`  also called: ${(account.aliases ?? []).join(', ')}`)
    if (bank !== '') lines.push(`  ${bank}`)
    if (account.recipes.length > 0) lines.push(`  recipes: ${account.recipes.join(', ')}`)
    return lines.join('\n')
  }).join('\n')
}

export function balances(items: Balance[]): string {
  if (items.length === 0) return 'Nothing is recorded yet.'
  return items.map(item => `${item.account}  ${money(item.balances)}`).join('\n')
}

export function financialPosition(item: FinancialPosition): string {
  const latest = item.points.at(-1)
  if (latest === undefined) return 'No financial position is available yet.'
  const value = (total: FinancialPosition['points'][number]['assets']): string => {
    const original = money(total.original)
    const reference = total.reference_value
    return reference === null || reference === undefined
      ? original
      : `${original} (approximately ${reference.number} ${reference.currency})`
  }
  const missing = item.valuation.missing_currencies ?? []
  const rate = item.valuation.state === 'disabled'
    ? 'Reference conversion is disabled.'
    : `Reference rates: ${item.valuation.state}${item.valuation.observed_on == null ? '' : `, observed ${item.valuation.observed_on}`}${missing.length === 0 ? '' : `; missing ${missing.join(', ')}`}.`
  return [
    `Financial position on ${latest.date}:`,
    `Assets: ${value(latest.assets)}`,
    `Liabilities: ${value(latest.liabilities)}`,
    `Net position: ${value(latest.net)}`,
    rate,
    'Reference values are approximate and are not ledger entries.',
  ].join('\n')
}

export function transactions(result: { items: Transaction[]; total: number; offset: number; next_offset?: number | null }): string {
  const items = result.items
  if (items.length === 0) return 'No transactions match.'
  const footer = result.next_offset == null ? [] : [`${String(result.total)} match in all; showing ${String(result.offset + 1)} to ${String(result.offset + items.length)}. Pass offset ${String(result.next_offset)} for the next page.`]
  return [...items.map((item) => {
    const head = [item.date, item.payee, item.narration].filter(Boolean).join(' ')
    const postings = item.postings.map((posting) => {
      const units = posting.units === null || posting.units === undefined ? '' : `${posting.units.number} ${posting.units.currency}`
      const price = posting.price === null || posting.price === undefined ? '' : ` @ ${posting.price.number} ${posting.price.currency}`
      return `    ${posting.account}  ${units}${price}`.trimEnd()
    })
    return [`${head}  [${item.id}]`, ...postings].join('\n')
  }), ...footer].join('\n')
}

export function recipes(items: Recipe[]): string {
  if (items.length === 0) return 'No actions are available for this account.'
  return items.map((recipe) => {
    const properties = recipe.params_schema.properties ?? {}
    const required = new Set(recipe.params_schema.required ?? [])
    const params = Object.entries(properties).map(([name, schema]) => {
      const description = schema !== null && typeof schema === 'object' && 'description' in schema ? ` - ${String(schema.description)}` : ''
      return `    ${name}${required.has(name) ? ' (required)' : ''}${description}`
    })
    return [`${recipe.id}: ${recipe.description}`, ...params].join('\n')
  }).join('\n')
}

export function openItems(groups: OpenItems[]): string {
  const lines = groups.flatMap((group) => {
    const items = group.items.map(item => `  ${item.link}: ${[item.opened, item.payee, item.narration].filter(Boolean).join(' ')} - ${money(item.balances)} still open`)
    const loose = group.unlinked !== undefined && Object.keys(group.unlinked).length > 0 ? [`  not linked to a claim: ${money(group.unlinked)}`] : []
    return items.length + loose.length === 0 ? [] : [group.account, ...items, ...loose]
  })
  return lines.length === 0 ? 'Nothing is open.' : lines.join('\n')
}

export function due(items: DueItem[]): string {
  if (items.length === 0) return 'Nothing is due in that time.'
  return items.map((item) => {
    const parts = [`${item.account}: owes ${money(item.owed)}`]
    if (item.due_date) parts.push(`due ${item.due_date}`)
    if (item.next_statement) parts.push(`next statement ${item.next_statement}`)
    if (item.autopay_from) parts.push(`autopay from ${item.autopay_from}`)
    return parts.join(', ')
  }).join('\n')
}

export function pools(items: PoolStatus[]): string {
  if (items.length === 0) return 'No credit pools are set up.'
  return items.map((pool) => {
    const currency = pool.limit.currency
    const parts = [pool.name, `limit ${pool.limit.number} ${currency}`, `used ${pool.used} ${currency}`, `available ${pool.available} ${currency}`]
    if (pool.unconverted && Object.keys(pool.unconverted).length > 0) parts.push(`not counted (no price): ${money(pool.unconverted)}`)
    return parts.join(', ')
  }).join('\n')
}

/** One proposal, as the person will review it. */
export function proposal(change: Change): string {
  return describeChange(change)
}

export function proposals(items: Change[]): string {
  return items.length === 0 ? 'No proposals.' : items.map(proposal).join('\n\n')
}

/** One posting of a change, already written the way the ledger will hold it. */
export interface PostingRow {
  account: string
  amount: string
}

/** The operations a proposal can hold, as far as the page needs to know them. */
interface Operation {
  kind?: string
  account?: unknown
  type?: unknown
  date?: unknown
  amount?: Amount
  transaction?: Transaction
  operations?: unknown[]
}

const postingRow = (posting: Posting): PostingRow => ({
  account: posting.account,
  amount: posting.units == null ? '' : `${posting.units.number} ${posting.units.currency}`,
})

/**
 * The postings a change would record, flattened for a two-column table: the id page and the
 * approval card then show the same numbers instead of one table and one paragraph.
 */
export function postingRows(change: Change): PostingRow[] {
  const operation = (change as unknown as { operation?: Operation }).operation
  if (operation === undefined) return []
  if (operation.kind === 'add_transaction' || operation.kind === 'update_transaction') {
    return (operation.transaction?.postings ?? []).map(postingRow)
  }
  if (operation.kind === 'open_account') {
    const type = typeof operation.type === 'string' ? ` (${operation.type})` : ''
    return [{ account: String(operation.account ?? ''), amount: `open${type}` }]
  }
  if (operation.kind === 'close_account') {
    return [{ account: String(operation.account ?? ''), amount: 'close' }]
  }
  if (operation.kind === 'reconcile') {
    const amount = operation.amount as Amount | undefined
    const held = amount === undefined ? '' : ` to ${amount.number} ${amount.currency}`
    return [{ account: String(operation.account ?? ''), amount: `reconcile${held} on ${String(operation.date ?? '')}` }]
  }
  if (operation.kind === 'batch') {
    return (operation.operations ?? []).flatMap((item: unknown) => postingRows({ operation: item } as unknown as Change))
  }
  return []
}

export function statements(items: any[]): string {
  if (items.length === 0) return 'The user has not uploaded any statements.'
  return items.map(item => `${item.id}  ${item.filename}  ${item.account}  ${item.start} to ${item.end}  ${item.lines} lines, ${item.new} new${item.warnings.length > 0 ? `\n  warning: ${item.warnings.join('; ')}` : ''}`).join('\n')
}

export function statement(review: any): string {
  const head = `${review.filename} (${review.id}) for ${review.account}, ${review.start} to ${review.end}, ${review.currency}${review.closing_balance == null ? '' : `, closes at ${review.closing_balance}`}`
  const warnings = review.warnings.map((warning: string) => `warning: ${warning}`)
  const lines = review.items.map((line: any) => `${line.number}  ${line.date}  ${line.amount}  ${[line.payee, line.description].filter(Boolean).join(' - ')}${line.status === 'new' ? '' : `  [${line.status.replace('_', ' ')}]`}`)
  const more = review.omitted > 0 ? [`${review.omitted} more lines are not shown`] : []
  const rec = review.reconciliation
  const reconciliation = rec == null ? [] : [
    `Reconciliation: ${rec.matched.length} line(s) confirmed by entries in the ledger (${rec.to_clear} not yet cleared), ${rec.missing_from_ledger.length} not in the ledger, ${rec.not_on_statement.length} ledger entries not on the statement.`,
    `  statement ${rec.statement_opening ?? '?'} to ${rec.statement_closing ?? '?'}; ledger ${rec.ledger_opening} to ${rec.ledger_closing}; not explained: ${rec.unexplained ?? 'unknown'}; closing balance ${rec.can_assert_balance ? 'can' : 'cannot yet'} be asserted.`,
    ...rec.not_on_statement.map((entry: any) => `  not on the statement: ${entry.date} ${[entry.payee, entry.narration].filter(Boolean).join(' - ')} ${entry.amount} (${entry.transaction})`),
    ...rec.notes.map((note: string) => `  ${note}`),
  ]
  return [head, ...warnings, ...(lines.length > 0 ? lines : ['No new lines: everything is already in the ledger.']), ...more, ...reconciliation].join('\n')
}

export function recurring(items: any[]): string {
  if (items.length === 0) return 'No recurring items are set up. The user can add them in the web interface.'
  return items.map((item) => {
    const head = `${item.id}: ${item.title}, ${item.schedule}, ${item.amount.number} ${item.amount.currency}${item.variable ? ' (varies)' : ''}, ${item.from_account} to ${item.to_account}`
    const open = item.occurrences.map((o: any) => `  ${o.status} ${o.date}`)
    return [head + (item.last_paid == null ? '' : `, last paid ${item.last_paid}`), ...(open.length > 0 ? open : ['  nothing outstanding'])].join('\n')
  }).join('\n')
}

export function recurringSuggestions(items: any[]): string {
  if (items.length === 0) return 'No repeating payments found that are not already covered.'
  return items.map(item => `${item.recurring.title}: about ${item.recurring.amount.number} ${item.recurring.amount.currency} every ${item.recurring.interval === 1 ? '' : `${item.recurring.interval} `}${item.recurring.every}${item.recurring.interval === 1 ? '' : 's'}, ${item.recurring.from_account} to ${item.recurring.to_account}, seen ${item.seen} times, last ${item.last_seen}${item.recurring.variable ? ' (varies)' : ''}`).join('\n')
}

export function incomeStatement(report: any): string {
  const line = (row: any) => `  ${row.account}: ${money(row.totals)}${row.previous == null ? '' : ` (before: ${Object.keys(row.previous).length === 0 ? 'nothing' : money(row.previous)})`}`
  const section = (title: string, rows: any[], total: Record<string, string>) => rows.length === 0 ? [] : [`${title}: ${money(total)}`, ...rows.map(line)]
  const lines = [
    `${report.start} to ${report.end}${report.previous_start == null ? '' : `, compared with ${report.previous_start} to ${report.previous_end}`}`,
    ...section('Income', report.income, report.income_total),
    ...section('Expenses', report.expenses, report.expense_total),
    `Net: ${Object.keys(report.net).length === 0 ? 'nothing recorded' : money(report.net)}${report.savings_rate == null ? '' : `, saved ${report.savings_rate}% of income`}`,
  ]
  if (report.periods.length > 0) {
    lines.push(`By ${report.interval}:`, ...report.periods.map((p: any) => `  ${p.start} to ${p.end}: income ${money(p.income)}, expenses ${money(p.expenses)}, net ${money(p.net)}`))
  }
  return lines.join('\n')
}

export function breakdown(result: any): string {
  const labels: string[] = result.samples.map((s: any) => s.label)
  const head = result.samples.map((s: any) => `${s.label}: ${Object.keys(s.totals).length === 0 ? 'nothing' : money(s.totals)} over ${s.days} days in ${s.transactions} entries${Object.keys(s.per_day).length === 0 ? '' : `, ${money(s.per_day)} a day`}`)
  const row = (r: any) => `  ${r.group}: ${labels.filter(l => r.values[l] !== undefined).map(l => `${labels.length > 1 ? `${l} ` : ''}${money(r.values[l])}`).join(' | ') || 'nothing'}`
  return [
    `${result.measure} by ${result.group_by}`, ...head,
    ...result.rows.map(row), ...(result.other == null ? [] : [row(result.other)]),
    ...result.notes.map((n: string) => `Note: ${n}`),
  ].join('\n')
}

export function forecast(f: any): string {
  const lines = [`${f.currency} balance of ${f.accounts.join(', ')}: ${f.starting_balance} now. ${f.start} to ${f.end}. Method ${f.method} (${f.method_reason}); ${f.months_of_history} whole months of history; confidence ${f.confidence}.`]
  lines.push(`Ordinary spending expected: ${f.monthly_spending} a month, not counting planned items.`)
  if (f.commitments.length > 0) lines.push('Planned:', ...f.commitments.slice(0, 20).map((c: any) => `  ${c.date} ${c.title}: ${c.amount}`), ...(f.commitments.length > 20 ? [`  and ${String(f.commitments.length - 20)} more`] : []))
  lines.push('Balance (1 in 10 below low, half below middle, 9 in 10 below high):', ...f.bands.map((b: any) => `  ${b.date}: ${b.low} / ${b.middle} / ${b.high}`))
  lines.push(`Lowest reached: about ${f.lowest.middle} (bad case ${f.lowest.low}) around ${f.lowest.date_of_middle_low}; ${f.lowest.chance_below_buffer}% of futures dip below the buffer.`)
  if (f.scenario != null) lines.push(`Can they afford it? ${f.scenario.answer.toUpperCase()}: ${f.scenario.explanation}`)
  lines.push(...f.goals.map((g: any) => `Goal ${g.goal}: needs ${g.needed_monthly} a month, expected surplus ${g.expected_surplus}: ${g.verdict}`))
  lines.push(...f.assumptions.map((a: string) => `Assumption: ${a}`), ...f.notes.map((n: string) => `Note: ${n}`), 'This is a projection from past records, not a promise.')
  return lines.join('\n')
}

export function debtPlan(p: any): string {
  const lines = [`${p.strategy} plan for ${p.currency} ${p.total_owed} owed, paying ${p.monthly_budget} a month.`]
  lines.push(...p.debts.map((d: any) => `  ${d.account}: ${d.balance} at ${d.rate}% (${d.rate_source}), minimum ${d.minimum} (${d.minimum_source}); ${d.paid_off == null ? 'not cleared in the plan' : `cleared ${d.paid_off}`}, interest ${d.interest}`))
  lines.push(p.debt_free == null ? 'The debts are not cleared within the plan.' : `Debt free by ${p.debt_free}. Interest ${p.total_interest}${p.interest_saved == null ? '' : `, ${p.interest_saved} less than paying only the minimums (${p.baseline_interest})`}.`)
  lines.push(...p.assumptions.map((a: string) => `Assumption: ${a}`), ...p.notes.map((n: string) => `Note: ${n}`), 'A reference calculation, not a promise or financial advice.')
  return lines.join('\n')
}

export function holdings(h: any): string {
  if (h.holdings.length === 0) return 'Nothing is held in investment accounts.'
  const lines = [`Holdings on ${h.as_of}:`, ...h.holdings.map((r: any) => `  ${r.commodity} in ${r.account}: ${r.units} units, cost ${r.cost} ${r.cost_currency}${r.value == null ? ', no price on file' : `, worth ${r.value} at ${r.price} (${r.price_date}), unrealised ${r.gain}`}`)]
  lines.push(...Object.entries(h.annual_return as Record<string, string>).map(([currency, rate]) => `Annual return in ${currency}: ${rate}%`))
  lines.push(...h.notes.map((n: string) => `Note: ${n}`))
  return lines.join('\n')
}

export function patterns(p: any): string {
  const lines = [`${p.kind} by ${p.method}; ${p.months_of_history} whole months of history.`]
  lines.push(...(p.items.length === 0 ? ['Nothing found.'] : p.items.map((i: any) => `${i.group}: ${i.summary}${i.entries.length > 0 ? ` (entry ${i.entries.join(', ')})` : ''}`)))
  lines.push(...p.notes.map((n: string) => `Note: ${n}`))
  return lines.join('\n')
}

export function tax(summary: any): string {
  const lines = [`${summary.regime_title}, tax year ${summary.year} (${summary.start} to ${summary.end}), in ${summary.currency}`]
  lines.push(...(summary.income.length === 0 ? ['No income counted yet.'] : summary.income.map((l: any) => `${l.label}: ${l.amount} (${l.accounts.map((a: any) => a.account).join(', ')})`)))
  lines.push(`Tax already paid: ${summary.tax_paid}`)
  if (summary.unmarked.length > 0) lines.push(`NOT counted, no tax mark: ${summary.unmarked.map((u: any) => `${u.account}${u.suggestion == null ? '' : ` (looks like ${u.suggestion})`}`).join(', ')}`)
  const e = summary.estimate
  if (e != null) {
    lines.push(`Estimate (personal allowance ${e.personal_allowance}):`, ...e.lines.map((l: any) => `  ${l.label}: ${l.taxable} at ${l.rate}% = ${l.tax}`), `Estimated tax ${e.total_tax}; ${Number(e.balance) >= 0 ? 'still to pay' : 'possible refund'} ${e.balance.replace('-', '')} after ${e.tax_paid} paid`)
    lines.push(...e.assumptions.map((a: string) => `Assumption: ${a}`))
  }
  const g = summary.gains
  if (g != null) {
    lines.push('Capital gains:', ...g.disposals.map((d: any) => `  ${d.date} ${d.commodity} ${d.units} units (${d.rule}): proceeds ${d.proceeds}, cost ${d.cost}, gain ${d.gain}`), `Net gain ${g.net_gain}${g.annual_exempt_amount == null ? '' : `; annual exempt amount ${g.annual_exempt_amount}, taxable ${g.taxable_gain}, estimated tax ${g.estimated_tax}`}`)
    lines.push(...g.notes.map((n: string) => `Note: ${n}`))
  }
  lines.push(...summary.allowances.map((a: any) => `${a.name}: used ${a.used}${a.limit == null ? '' : ` of ${a.limit}, ${a.remaining} left`}${a.note == null ? '' : ` (${a.note})`}`))
  lines.push(...summary.notes.map((n: string) => `Note: ${n}`), ...summary.unverified.map((u: string) => `Not confirmed on an official page: ${u}`), summary.disclaimer)
  return lines.join('\n')
}

export function budgets(items: any[]): string {
  if (items.length === 0) return 'No budgets are set. The user can add them in the web interface.'
  return items.map((item) => {
    const other = Object.entries(item.other_currencies as Record<string, string>).map(([currency, number]) => `${number} ${currency}`)
    const converted = (item.converted ?? []).map((c: any) => `${c.amount} ${c.currency} counted as ${c.value} at about ${c.rate}`)
    return [
      `${item.title} (${item.account}): ${item.state}. ${item.approximate === true ? 'About ' : ''}${item.spent} of ${item.limit.number} ${item.limit.currency} per ${item.every}, ${item.remaining} left, ${item.days_left} days left (${item.start} to ${item.end}).`,
      `  At this pace the period ends at ${item.projected}${item.daily_allowance == null ? '' : `; ${item.daily_allowance} a day is available`}${converted.length > 0 ? `; includes ${converted.join(', ')} (approximate, today's rate)` : ''}${other.length > 0 ? `; also spent ${other.join(', ')} with no rate available, not counted` : ''}.`,
    ].join('\n')
  }).join('\n')
}

export function budgetSuggestions(items: any[]): string {
  if (items.length === 0) return 'No budgets to suggest: every group with regular spending already has one.'
  return items.map(item => `${item.budget.account}: averaged ${item.average} a month over ${item.months} of the last 3 months, so ${item.budget.amount.number} ${item.budget.amount.currency} per month`).join('\n')
}

export function goals(items: any[]): string {
  if (items.length === 0) return 'No savings goals are set. The user can add them in the web interface.'
  return items.map((item) => {
    const other = Object.entries(item.other_currencies as Record<string, string>).map(([currency, number]) => `${number} ${currency}`)
    const parts = [`${item.title}: ${item.state.replace('_', ' ')}. ${item.approximate === true ? 'About ' : ''}${item.saved} saved of ${item.target.number} ${item.target.currency}${item.reached === true ? '' : `, ${item.remaining} to go`}`]
    if (item.by != null) parts.push(`by ${item.by}${item.months_left == null ? '' : ` (${item.months_left} months left)`}`)
    if (item.needed_monthly != null) parts.push(`needs ${item.needed_monthly} a month to arrive on time`)
    if (item.projected != null) parts.push(`reached about ${item.projected} at the planned ${item.planned_monthly.number} a month`)
    if (other.length > 0) parts.push(`${other.join(', ')} held with no rate available, not counted`)
    return `${parts.join('; ')}.`
  }).join('\n')
}

export function checks(items: any[]): string {
  if (items.length === 0) return 'Nothing stands out: no errors, overdrawn accounts, stale balances or likely duplicates.'
  return items.map(item => `[${item.severity}] ${item.title}. ${item.detail}${item.transactions.length > 0 ? ` (transactions: ${item.transactions.join(', ')})` : ''}`).join('\n')
}

export function receipt(reading: any): string {
  const pages = reading.pages.map((page: any) => {
    const source = page.source === 'text' ? 'the PDF\'s own text' : page.source === 'ocr' ? 'OCR' : 'nothing could be read'
    const body = page.text === '' ? (page.note ?? '') : page.text
    const unsure = page.uncertain.length > 0 ? `\nUncertain, check these: ${page.uncertain.join(' | ')}` : ''
    return `Page ${String(page.number)} (${source}):\n${body}${unsure}${page.text !== '' && page.note != null ? `\n${page.note}` : ''}`
  })
  const linked = (reading.linked_to ?? []).length > 0 ? [`Already attached to ${String(reading.linked_to.length)} transaction(s): ${reading.linked_to.join(', ')}. Check before recording it again.`] : []
  return [`Receipt ${reading.path}. ${reading.notice}`, ...linked, ...pages].join('\n\n')
}

export function setup(result: any): string {
  const items = Object.entries(result.current as Record<string, unknown>).map(([id, value]) => `  ${id}: ${JSON.stringify(value)}`)
  return [`Schema of a ${result.item}:`, JSON.stringify(result.schema), items.length === 0 ? `No ${result.item} items exist yet.` : `Existing ${result.item} items:`, ...items].join('\n')
}

export function preview(operation: any): string {
  const transaction = operation.transaction
  if (transaction === undefined) return `It would record: ${JSON.stringify(operation)}`
  const postings = transaction.postings.map((posting: any) => `  ${posting.account}  ${posting.units === null || posting.units === undefined ? '(the rest)' : `${posting.units.number} ${posting.units.currency}`}`)
  return [`It would record, on ${transaction.date}: ${[transaction.payee, transaction.narration].filter(Boolean).join(' - ')}`, ...postings, 'Nothing was saved.'].join('\n')
}
