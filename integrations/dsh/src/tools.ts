/**
 * The model's tools: native, calling the service's `/agent/*` surface. None of them takes a ledger, because the
 * session holds it. None of them approves anything either: `finance_review` hands the person a card and acts on the
 * answer they give, and the dock page offers the same decision for everything else pending.
 */
import type { Agent } from '@deepseek-ai/dsh-agent'
import { defineTool, type ParameterSchemaSpec, type ToolDefinition } from '@deepseek-ai/dsh-tools'
import type { AskUserQuestionAnswer, AskUserQuestionRequest } from '@deepseek-ai/dsh-user-questions'
import { AsyncLocalStorage } from 'node:async_hooks'
import { FinanceError, type Finance } from './finance.ts'
import * as format from './format.ts'
import { LANGUAGES, decisionOf, reviewId, reviewRequest } from './review.ts'
import type { BeancountView, Group, StateRecord } from './types.ts'

/** The image the user attached to the conversation, as the harness holds it. */
export interface AttachedImage {
  name: string
  type: string
  bytes: Uint8Array
}

/** Ask the person a question and wait for their answer; `ctx.userQuestions.ask` when the profile has it. */
export type CardAsk = (request: AskUserQuestionRequest) => Promise<AskUserQuestionAnswer>

/**
 * The proposal the running tool just recorded, if any. A write tool's body only knows the service call, so the
 * `card` option is applied here, around the whole call, instead of in every tool.
 */
const created = new AsyncLocalStorage<{ onProposed?: (change: format.Change) => void }>()

/** Tools that propose something, so `card` and its wording are always available on them. */
const CARDABLE = new Set([
  'finance_expense', 'finance_income', 'finance_transfer', 'finance_batch', 'finance_reconcile', 'finance_recipe',
  'finance_open_account', 'finance_close_account', 'finance_amend', 'finance_delete',
  'finance_import', 'finance_submit_statement', 'finance_record_recurring',
  'finance_propose_setup', 'finance_propose_reconciliation',
])

const CARD_PARAMS = {
  card: { type: 'boolean', description: 'Show the approval card for this proposal in the same call, when the user is there to answer it.' },
  language: { type: 'string', enum: [...LANGUAGES], description: 'The language the user writes in, for the card\'s fixed wording. Defaults to English.' },
  says: { type: 'string', description: 'An optional remark for the user, shown on the card as yours. It is not the question.' },
} as const satisfies ParameterSchemaSpec

export interface ToolDeps {
  finance: Finance
  /** The most recent image the user attached in this agent's session, when the harness can give it. */
  attachedImage?(agent: Agent): Promise<AttachedImage | undefined>
  stateOf(agent: Agent): BeancountView
  update(agent: Agent, change: StateRecord): Promise<void>
  /** Available once the profile's question service is there, so `card` can be honoured. */
  ask?(): CardAsk | undefined
}

/** A tool and the switchable group it belongs to; `core` tools are always on. */
export interface GroupedTool {
  group: 'core' | Group
  definition: ToolDefinition
  /** Offered only when the service allows it, so a deployment that cannot do it never shows the model the tool. */
  needs?: 'receipts'
}

/**
 * The names in each group, in registration order. The dock page lists them under the group switches: a group that is
 * off still says what turning it on adds, instead of expanding to an empty box. `tests/tools.test.ts` compares this
 * with what `financeTools` actually registers.
 */
export const CATALOGUE: Record<'core' | Group, readonly string[]> = {
  core: ['finance_overview', 'finance_preferences', 'finance_ledgers', 'finance_use_ledger', 'finance_create_ledger', 'finance_account_types', 'finance_accounts', 'finance_balances', 'finance_transactions', 'finance_proposals', 'finance_receipt'],
  record: ['finance_expense', 'finance_income', 'finance_transfer', 'finance_batch', 'finance_reconcile', 'finance_recipes', 'finance_recipe', 'finance_open_account', 'finance_close_account', 'finance_amend', 'finance_delete', 'finance_withdraw', 'finance_statements', 'finance_import', 'finance_record_recurring', 'finance_preview_recipe', 'finance_propose_setup', 'finance_submit_statement', 'finance_propose_reconciliation'],
  analysis: ['finance_setup', 'finance_goals', 'finance_checks', 'finance_budgets', 'finance_report', 'finance_breakdown', 'finance_forecast', 'finance_debt_plan', 'finance_holdings', 'finance_patterns', 'finance_tax', 'finance_calculate', 'finance_position', 'finance_open_items', 'finance_due', 'finance_credit_pools', 'finance_recurring'],
}

const WAITING = 'It is waiting for the user to approve it; nothing is recorded until then. Tell the user what you proposed.'

/** Drop what was not given, so the service applies its own defaults. */
function clean(values: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(Object.entries(values).filter(([, value]) => value !== undefined && value !== ''))
}

/** The service's complaints about a missing ledger, restated for the tools that can fix them. */
export function explain(error: unknown): never {
  if (error instanceof FinanceError) {
    const several = /name the ledger: (.+)$/.exec(error.message)
    if (several !== null) throw new FinanceError(`Several ledgers exist (${several[1]}). Call finance_use_ledger to choose the one to work on.`, error.status)
    if (/no ledgers exist yet/.test(error.message)) throw new FinanceError('There are no ledgers yet. Create one with finance_create_ledger.', error.status)
  }
  throw error
}

type Text = { type: 'string' }
const string = (description: string, required = false) => ({ type: 'string', description, ...(required ? { required: true as const } : {}) }) as const satisfies Text & { description: string }

export function financeTools(deps: ToolDeps): GroupedTool[] {
  const { finance } = deps

  /** Define a tool whose result is text, with the agent, its session and its ledger resolved. */
  /** Tools whose proposal can carry the approval card in the same call, so the card cannot be forgotten. */
  const cardable = (name: string): boolean => CARDABLE.has(name)
  const textTool = (
    group: GroupedTool['group'],
    name: string,
    description: string,
    parameters: ParameterSchemaSpec,
    run: (call: { args: Record<string, any>; agent: Agent; session: string; ledger: string | undefined; state: BeancountView; signal: AbortSignal }) => Promise<string>,
  ): GroupedTool => ({
    group,
    definition: defineTool({
      name,
      // The tool talks to the finance service, whatever machine the conversation's commands run on.
      host: 'independent',
      description,
      parameters: cardable(name) ? { ...parameters, ...CARD_PARAMS } : parameters,
      output: { schema: { type: 'string' }, render: (_args, value) => [{ type: 'text', text: value }] },
      async execute(args, exec) {
        const agent = exec.agent
        if (agent === undefined) throw new Error('finance tools work inside a conversation')
        const state = deps.stateOf(agent)
        const values = args as Record<string, any>
        let proposed: format.Change | undefined
        try {
          const text = await created.run({ onProposed: change => { proposed = change } }, () => run({ args: values, agent, session: String(agent.session.id), ledger: state.ledger ?? undefined, state, signal: exec.signal }))
          const ask = deps.ask?.()
          if (values.card !== true || proposed === undefined || ask === undefined) return text
          return await reviewChange({
            finance,
            ask,
            change: proposed,
            agent,
            signal: exec.signal,
            language: typeof values.language === 'string' ? values.language : undefined,
            says: typeof values.says === 'string' ? values.says : undefined,
          })
        } catch (error) {
          return explain(error)
        }
      },
    }),
  })

  const read = (session: string, path: string, query: Record<string, string | number | undefined>, signal: AbortSignal) =>
    finance.agent<any>(session, 'GET', path, { query, signal })
  /**
   * A proposal, or the answer of a POST that only reads. `query` is for the service's analytics endpoints: their
   * request models carry no ledger, so a ledger in the body would be silently dropped and the call would fall back
   * to the only ledger — or fail with "name the ledger" when there are several.
   */
  const write = async (session: string, path: string, body: Record<string, unknown>, signal: AbortSignal, query?: Record<string, string | number | undefined>) => {
    const change = await finance.agent<format.Change>(session, 'POST', path, { body: clean(body), ...(query === undefined ? {} : { query }), signal })
    created.getStore()?.onProposed?.(change)
    return change
  }
  /**
   * A receipt as the service names it. "attached" means the image the user sent in the chat: the model has seen it but
   * cannot pass bytes to a tool, so the plugin stores it as the user and substitutes the stored path.
   */
  const receiptOf = async (agent: Agent, session: string, ledger: string | undefined, value: unknown, signal: AbortSignal): Promise<string | undefined> => {
    if (value === undefined || value === '') return undefined
    if (value !== 'attached') return String(value)
    const image = await deps.attachedImage?.(agent)
    if (image === undefined) {
      throw new FinanceError('No image is attached to this conversation. Ask the user to attach the receipt, or to upload it in the web interface under Receipts, then use its path.')
    }
    let target = ledger
    if (target === undefined) {
      const ledgers = await finance.agent<{ id: string }[]>(session, 'GET', '/agent/ledgers', { signal })
      if (ledgers.length !== 1 || ledgers[0] === undefined) throw new FinanceError('Several ledgers exist: choose one with finance_use_ledger before attaching a receipt.')
      target = ledgers[0].id
    }
    return (await finance.uploadReceipt(target, image, signal)).path
  }
  const proposed = (change: Parameters<typeof format.proposal>[0]) => `${format.proposal(change)}\n\n${WAITING}`

  const receiptTool: GroupedTool = {
    ...textTool('core', 'finance_receipt', 'What a stored receipt says, read once and kept. Pass "attached", a stored path, or a transaction id.', {
      receipt: string('"attached", a stored receipt\'s path or file name, or a transaction id.', true),
    }, async ({ args, agent, session, ledger, signal }) =>
      format.receipt(await read(session, '/agent/receipts/read', { ledger, receipt: await receiptOf(agent, session, ledger, args.receipt, signal) }, signal))),
    needs: 'receipts',
  }

  return [
    receiptTool,

    textTool('core', 'finance_overview', 'Start here: the ledger, its accounts, what is due, budgets, problems and pending approvals in one short read.', {}, async ({ session, ledger, state, signal }) => {
      const ledgers: { id: string }[] = await read(session, '/agent/ledgers', {}, signal)
      const chosen = ledger ?? (ledgers.length === 1 ? ledgers[0]?.id : undefined)
      if (chosen === undefined) return format.overviewLedgers(ledgers, null)
      const [accounts, due, budgets, checks, pending, guidance] = await Promise.all([
        read(session, '/agent/accounts', { ledger: chosen }, signal),
        read(session, '/agent/due', { ledger: chosen, within_days: 30 }, signal),
        read(session, '/agent/budgets', { ledger: chosen }, signal),
        read(session, '/agent/checks', { ledger: chosen }, signal),
        read(session, '/agent/proposals', { ledger: chosen, status: 'pending' }, signal),
        read(session, '/agent/preferences', { ledger: chosen }, signal).catch(() => null),
      ])
      return format.overview({ ledger: chosen, accounts, due, budgets, checks, pending: (pending as unknown[]).length, groups: state.groups }) + (guidance !== null && format.hasGuidance(guidance) ? `\n${format.preferences(guidance)}` : '')
    }),

    textTool('core', 'finance_preferences', 'The user\'s standing rules for recording (which account to use unless told otherwise, where salary goes, how foreign purchases are paid) and the other names they call accounts by. Read before recording, and follow it.', {}, async ({ session, ledger, signal }) =>
      format.preferences(await read(session, '/agent/preferences', { ledger }, signal))),

    textTool('core', 'finance_ledgers', 'List the ledgers and say which one this conversation works on.', {}, async ({ session, state, signal }) =>
      format.ledgers(await read(session, '/agent/ledgers', {}, signal), state.ledger)),

    textTool('core', 'finance_use_ledger', 'Choose the ledger this conversation works on. Call it when the user names one, or when a tool says several exist.', {
      ledger: string('The ledger id, from finance_ledgers.', true),
    }, async ({ args, agent, session, signal }) => {
      const known: { id: string }[] = await read(session, '/agent/ledgers', {}, signal)
      if (!known.some(item => item.id === args.ledger)) throw new FinanceError(`There is no ledger "${String(args.ledger)}". The ledgers are: ${known.map(item => item.id).join(', ') || 'none yet'}.`)
      await deps.update(agent, { ledger: String(args.ledger) })
      return `Now working on ledger ${String(args.ledger)}.`
    }),

    textTool('core', 'finance_create_ledger', 'Create a ledger and make it the one this conversation works on.', {
      id: string('The ledger id.', true),
      title: string('A readable name.'),
      currencies: { type: 'array', items: { type: 'string' }, description: 'The currencies the ledger is mainly kept in, such as ["GBP"].' },
    }, async ({ args, agent, session, signal }) => {
      const created: { id: string } = await write(session, '/agent/ledgers', { id: args.id, title: args.title, operating_currencies: args.currencies }, signal)
      await deps.update(agent, { ledger: created.id })
      return `Created ledger ${created.id}, now the one this conversation works on.`
    }),

    textTool('core', 'finance_accounts', 'The accounts with their type, currencies, description and the actions each supports.', {
      include_closed: { type: 'boolean', description: 'Also list closed accounts.' },
    }, async ({ args, session, ledger, signal }) =>
      format.accounts(await read(session, '/agent/accounts', { ledger, include_closed: args.include_closed === true ? 'true' : undefined }, signal))),

    textTool('core', 'finance_account_types', 'The kinds of account (checking, savings, card, loan…) and the recipes each supports. Read before opening one.', {}, async ({ session, signal }) =>
      format.accountTypes(await read(session, '/agent/account-types', {}, signal))),

    textTool('core', 'finance_balances', 'Balances per account and currency, for one account and its sub-accounts or for all of them.', {
      account: string('An account name or a prefix of one.'),
      as_of: string('A date, YYYY-MM-DD. Defaults to today.'),
    }, async ({ args, session, ledger, signal }) =>
      format.balances(await read(session, '/agent/balances', { ledger, account: args.account, as_of: args.as_of }, signal))),

    textTool('analysis', 'finance_position', 'Assets, liabilities and net position, in the original currencies plus an approximate base total.', {
      interval: { type: 'string', enum: ['week', 'month'], description: 'Weekly or monthly history. Defaults to month.' },
      points: { type: 'integer', description: 'History points, from 1 to 12. Defaults to 12.' },
    }, async ({ args, session, ledger, signal }) =>
      format.financialPosition(await read(session, '/agent/financial-position', { ledger, interval: args.interval, points: args.points }, signal))),

    textTool('core', 'finance_transactions', 'Find recorded transactions by text, account, dates or tag; each shows its id.', {
      text: string('Words in the payee or narration.'),
      account: string('An account name or a prefix of one.'),
      start: string('First date, YYYY-MM-DD.'),
      end: string('Last date, YYYY-MM-DD.'),
      tag: string('A tag.'),
      limit: { type: 'integer', description: 'How many to return, at most 100. Defaults to 20.' },
      offset: { type: 'integer', description: 'Where to start, to read the next page: use the offset a previous result gave.' },
      id: string('A transaction id, to look up that one transaction.'),
    }, async ({ args, session, ledger, signal }) => args.id === undefined
      ? format.transactions(await read(session, '/agent/transactions', { ledger, text: args.text, account: args.account, start: args.start, end: args.end, tag: args.tag, limit: args.limit, offset: args.offset }, signal))
      : format.transactions({ items: [await read(session, `/agent/transactions/${encodeURIComponent(String(args.id))}`, { ledger }, signal)], total: 1, offset: 0 })),

    textTool('core', 'finance_proposals', 'The proposals you made and whether the user approved them; give an id to see one.', {
      status: { type: 'string', enum: ['pending', 'approved', 'rejected', 'withdrawn'], description: 'Defaults to pending.' },
      id: string('A proposal id, to see just that one.'),
      full: { type: 'boolean', description: 'Show every entry of a large proposal.' },
    }, async ({ args, session, ledger, signal }) => args.id === undefined
      ? format.proposals(await read(session, '/agent/proposals', { ledger, status: args.status }, signal))
      : format.proposal(await read(session, `/agent/proposals/${encodeURIComponent(String(args.id))}`, { ledger, full: args.full === true ? 'true' : undefined }, signal))),

    textTool('record', 'finance_expense', 'Propose an expense paid from a bank, cash or card account.', {
      from_account: string('Where the money came from.', true),
      expense_account: string('What it was spent on. Leave out when giving splits.'),
      amount: string('Such as "12.50 GBP", or just "12.50" when the account holds one currency. To add up or split, write the formula instead of working it out: "18.65 + 6.60 + 7.40 GBP", "48 / 3 GBP".'),
      splits: { type: 'array', items: { type: 'object', additionalProperties: true }, description: 'To spread one payment over several expense accounts (a shop receipt with groceries and household items): each part as {account, amount}. They must add up to the total on the receipt, which you can leave out of amount. Then expense_account is not needed.' },
      date: string('YYYY-MM-DD. Defaults to today.'),
      payee: string('Who was paid.'),
      narration: string('A few words about it.'),
      note: string('Why, for the approver.'),
      open_accounts: { type: 'array', items: { type: 'object', additionalProperties: true }, description: 'Accounts this entry needs that are not open yet, each {account, type, currencies}: they are opened in the same proposal, so the user approves both at once.' },
      receipt: string('A receipt to attach: "attached" for the chat image, or a stored path or file name.'),
    }, async ({ args, agent, session, ledger, signal }) =>
      proposed(await write(session, '/agent/expenses', { ledger, ...args, receipt: await receiptOf(agent, session, ledger, args.receipt, signal) }, signal))),

    textTool('record', 'finance_income', 'Propose money received into an account.', {
      to_account: string('Where the money arrived.', true),
      income_account: string('Where it came from.', true),
      amount: string('Such as "100 GBP". A formula is accepted here too, for a total you would otherwise add up: "3 * 250 GBP".', true),
      date: string('YYYY-MM-DD. Defaults to today.'),
      payee: string('Who paid.'),
      narration: string('A few words about it.'),
      note: string('Why, for the approver.'),
      open_accounts: { type: 'array', items: { type: 'object', additionalProperties: true }, description: 'Accounts this entry needs that are not open yet, each {account, type, currencies}: they are opened in the same proposal, so the user approves both at once.' },
      receipt: string('A receipt to attach: "attached" for the chat image, or a stored path or file name.'),
    }, async ({ args, agent, session, ledger, signal }) =>
      proposed(await write(session, '/agent/income', { ledger, ...args, receipt: await receiptOf(agent, session, ledger, args.receipt, signal) }, signal))),

    textTool('record', 'finance_transfer', 'Propose moving money between two accounts; across currencies give what arrived or the rate charged.', {
      from_account: string('Where it left.', true),
      to_account: string('Where it arrived.', true),
      amount: string('What left, such as "500 GBP".', true),
      received: string('What arrived, when the currency differs, such as "4800 CNY".'),
      rate: string('Units of the received currency per one unit sent, instead of `received`. May be a formula, such as "1 / 0.1145".'),
      date: string('YYYY-MM-DD. Defaults to today.'),
      narration: string('A few words about it.'),
      note: string('Why, for the approver.'),
      open_accounts: { type: 'array', items: { type: 'object', additionalProperties: true }, description: 'Accounts this entry needs that are not open yet, each {account, type, currencies}: they are opened in the same proposal, so the user approves both at once.' },
      receipt: string('A receipt to attach: "attached" for the chat image, or a stored path or file name.'),
    }, async ({ args, agent, session, ledger, signal }) =>
      proposed(await write(session, '/agent/transfers', { ledger, ...args, receipt: await receiptOf(agent, session, ledger, args.receipt, signal) }, signal))),

    textTool('record', 'finance_batch', 'Propose several entries as one proposal, so the user approves them in one go.', {
      items: {
        type: 'array',
        description: 'The entries of this batch: {date, payee?, narration, postings: [{account, amount}]}, one object per ledger entry.',
        items: { type: 'object', additionalProperties: true },
      } as const satisfies ParameterSchemaSpec[string],
      note: string('Why, for the approver.'),
    }, async ({ args, session, ledger, signal }) => {
      if (ledger === undefined) throw new FinanceError('Choose a ledger first with finance_use_ledger.')
      const items: unknown[] = Array.isArray(args.items) ? args.items : []
      if (items.length === 0) throw new FinanceError('A batch needs at least one entry: items is a list of {date, narration, postings: [{account, amount}]}.')
      const operations = items.map((item, index) => {
        const entry = item as { date?: unknown; payee?: unknown; narration?: unknown; postings?: { account?: unknown; amount?: unknown }[] }
        const postings = Array.isArray(entry.postings) ? entry.postings : []
        if (postings.length < 2) throw new FinanceError(`Entry ${index + 1} needs at least two postings, one for each side of the entry: postings is a list of {account, amount}.`)
        return {
          kind: 'add_transaction',
          transaction: {
            date: entry.date,
            payee: entry.payee ?? null,
            narration: entry.narration,
            postings: postings.map(posting => ({ account: posting.account, units: posting.amount })),
          },
        }
      })
      const change = await write(session, `/ledgers/${encodeURIComponent(ledger)}/changes`, { operation: { kind: 'batch', operations }, note: args.note }, signal)
      return proposed(change)
    }),

    textTool('record', 'finance_reconcile', 'Propose a balance check: this account held exactly this amount on this date.', {
      account: string('The account.', true),
      amount: string('The balance, such as "1200.50 GBP", or a formula when the statement gives parts: "1100 + 100.50 GBP".', true),
      date: string('YYYY-MM-DD. Defaults to today.'),
      pad_account: string('Where a difference is booked instead of being refused, such as an adjustments expense.'),
      note: string('Why, for the approver.'),
    }, async ({ args, session, ledger, signal }) =>
      proposed(await write(session, '/agent/reconciliations', { ledger, ...args }, signal))),

    textTool('record', 'finance_recipes', 'The account-specific actions beyond plain income and expenses (card payments, loans, claims, bills, trades, salary).', {
      account: string('The account.', true),
    }, async ({ args, session, ledger, signal }) =>
      format.recipes(await read(session, '/agent/recipes', { ledger, account: args.account }, signal))),

    textTool('record', 'finance_recipe', 'Propose one of the account\'s own actions, with the parameters finance_recipes lists.', {
      account: string('The account the action is on.', true),
      recipe: string('The action id from finance_recipes.', true),
      params: { type: 'object', additionalProperties: true, description: 'The action\'s parameters. Amount-like ones take a formula, such as "18.65 + 6.60 + 7.40 GBP", so a sum is worked out exactly here.', required: true },
      note: string('Why, for the approver.'),
      open_accounts: { type: 'array', items: { type: 'object', additionalProperties: true }, description: 'Accounts this entry needs that are not open yet, each {account, type, currencies}: they are opened in the same proposal, so the user approves both at once.' },
      receipt: string('A receipt to attach: "attached" for the chat image, or a stored path or file name.'),
    }, async ({ args, agent, session, ledger, signal }) =>
      proposed(await write(session, '/agent/actions', { ledger, account: args.account, recipe: args.recipe, params: args.params ?? {}, note: args.note, open_accounts: args.open_accounts, receipt: await receiptOf(agent, session, ledger, args.receipt, signal) }, signal))),

    textTool('record', 'finance_open_account', 'Propose opening an account; the type decides which actions it gets.', {
      account: string('The full name, such as Assets:Bank:Current or Expenses:Food.', true),
      type: string('The account type, for accounts that hold money or debt.'),
      currencies: { type: 'array', items: { type: 'string' }, description: 'The currencies it may hold, such as ["GBP"].' },
      date: string('YYYY-MM-DD it opens. Defaults to today; it must not be later than the first entry on it.'),
      note: string('Why, for the approver.'),
    }, async ({ args, session, ledger, signal }) =>
      proposed(await write(session, '/agent/accounts/open', { ledger, ...args }, signal))),

    textTool('record', 'finance_close_account', 'Propose closing an account.', {
      account: string('The account.', true),
      date: string('YYYY-MM-DD. Defaults to today.'),
      note: string('Why, for the approver.'),
    }, async ({ args, session, ledger, signal }) =>
      proposed(await write(session, '/agent/accounts/close', { ledger, ...args }, signal))),

    textTool('record', 'finance_amend', 'Propose correcting a transaction\'s date, payee, narration or tags.', {
      id: string('The transaction id.', true),
      date: string('The new date, YYYY-MM-DD.'),
      payee: string('The new payee.'),
      narration: string('The new narration.'),
      tags: { type: 'array', items: { type: 'string' }, description: 'The new tags, replacing the old ones.' },
      note: string('Why, for the approver.'),
    }, async ({ args, session, ledger, signal }) =>
      proposed(await write(session, `/agent/transactions/${encodeURIComponent(String(args.id))}/amend`, { ledger, date: args.date, payee: args.payee, narration: args.narration, tags: args.tags, note: args.note }, signal))),

    textTool('record', 'finance_delete', 'Propose removing a recorded transaction.', {
      id: string('The transaction id.', true),
      note: string('Why, for the approver.'),
    }, async ({ args, session, ledger, signal }) =>
      proposed(await write(session, `/agent/transactions/${encodeURIComponent(String(args.id))}/deletion`, { ledger, note: args.note }, signal))),

    textTool('record', 'finance_preview_recipe', 'Try a recipe you drafted on an account: the transaction it would record. Nothing is saved.', {
      id: string('The recipe id you would give it: lowercase letters, digits and underscores.', true),
      definition: { type: 'object', additionalProperties: true, description: 'The recipe as finance_setup describes it.', required: true },
      account: string('The account to try it on.', true),
      params: { type: 'object', additionalProperties: true, description: 'The parameters to try it with.' },
    }, async ({ args, session, ledger, signal }) =>
      format.preview(await write(session, '/agent/recipes/preview', { ledger, id: args.id, definition: args.definition, account: args.account, params: args.params ?? {} }, signal))),

    textTool('record', 'finance_propose_setup', 'Propose a recipe, recurring item, budget, goal or tax mark for the user to approve.', {
      item: { type: 'string', enum: ['recipe', 'recurring', 'budget', 'goal', 'tax_mark', 'preference', 'aliases'], description: 'What kind of thing.', required: true },
      id: string('The item id.', true),
      value: { type: 'object', additionalProperties: true, description: 'The item as finance_setup describes it. Leave out to propose removing it.' },
      note: string('Why, for the approver.'),
    }, async ({ args, session, ledger, signal }) =>
      proposed(await write(session, '/agent/setup', { ledger, item: args.item, id: args.id, value: args.value ?? null, note: args.note }, signal))),

    textTool('record', 'finance_withdraw', 'Withdraw one of your pending proposals.', {
      id: string('The proposal id.', true),
      note: string('Why.'),
    }, async ({ args, session, ledger, signal }) => {
      const change = await write(session, `/agent/proposals/${encodeURIComponent(String(args.id))}/withdraw`, { ledger, note: args.note }, signal)
      return format.proposal(change)
    }),

    textTool('record', 'finance_statements', 'Bank statements the user uploaded; with an id, its numbered lines marked new, imported or possible duplicate.', {
      id: string('A statement id from the list, to see its lines.'),
      all: { type: 'boolean', description: 'Also show lines already in the ledger. Defaults to new lines only.' },
      limit: { type: 'integer', description: 'How many lines to show, at most 500. Defaults to 40; the rest are counted as not shown.' },
    }, async ({ args, session, ledger, signal }) =>
      args.id === undefined
        ? format.statements(await read(session, '/agent/imports', { ledger }, signal))
        : format.statement(await read(session, `/agent/imports/${encodeURIComponent(String(args.id))}`, { ledger, only_new: args.all === true ? 'false' : 'true', limit: args.limit === undefined ? 40 : args.limit }, signal))),

    textTool('record', 'finance_submit_statement', 'Keep the lines of a statement you read from a document, so the account can be reconciled.', {
      account: string('The bank, card or loan account the statement is for.', true),
      currency: string('The statement\'s currency, such as GBP.', true),
      lines: { type: 'array', items: { type: 'object', additionalProperties: true }, description: 'Each line: date (YYYY-MM-DD), amount, description, and payee or reference when the document shows them.', required: true },
      opening_balance: string('The opening balance, when the document shows one.'),
      closing_balance: string('The closing balance, when the document shows one.'),
      start: string('First day of the statement, YYYY-MM-DD.'),
      end: string('Last day of the statement, YYYY-MM-DD.'),
      label: string('What to call it, such as "Barclays March 2026".'),
      document: string('The document you read it from: "attached" for the file the user attached, or a stored receipt\'s path or file name.'),
    }, async ({ args, agent, session, ledger, signal }) =>
      format.statement(await write(session, '/agent/statements', {
        ledger, account: args.account, currency: args.currency, lines: args.lines, opening_balance: args.opening_balance,
        closing_balance: args.closing_balance, start: args.start, end: args.end, label: args.label,
        document: await receiptOf(agent, session, ledger, args.document, signal),
      }, signal))),

    textTool('record', 'finance_propose_reconciliation', 'Propose marking the entries a statement confirms as cleared.', {
      id: string('The statement id.', true),
      assert_balance: { type: 'boolean', description: 'Also assert the closing balance.' },
      note: string('Why, for the approver.'),
    }, async ({ args, session, ledger, signal }) =>
      proposed(await write(session, `/agent/imports/${encodeURIComponent(String(args.id))}/reconciliation/proposal`, { ledger, assert_balance: args.assert_balance, note: args.note }, signal))),

    textTool('record', 'finance_import', 'Propose the new lines of a statement as one batch for the user to approve.', {
      id: string('The statement id.', true),
      categories: { type: 'object', additionalProperties: true, description: 'Line number to the account on the other side of it, such as {"1": "Expenses:Food", "2": "Income:Salary"}.' },
      default_account: string('The other account for every line not in categories.'),
      skip: { type: 'array', items: { type: 'integer' }, description: 'Line numbers to leave out.' },
      include: { type: 'array', items: { type: 'integer' }, description: 'Line numbers to add although they look already entered.' },
      assert_balance: { type: 'boolean', description: 'Also assert the statement\'s closing balance the day after it ends.' },
      note: string('Why, for the approver.'),
    }, async ({ args, session, ledger, signal }) =>
      proposed(await write(session, `/agent/imports/${encodeURIComponent(String(args.id))}/proposal`, {
        ledger, categories: args.categories, default_account: args.default_account, skip: args.skip, include: args.include,
        assert_balance: args.assert_balance, note: args.note,
      }, signal))),

    textTool('record', 'finance_record_recurring', 'Propose recording one occurrence of a recurring item (rent, a subscription, salary).', {
      item: string('The recurring item id.', true),
      amount: string('Required when the item\'s amount varies. Such as "78.35 GBP", or a formula.'),
      date: string('When it happened, YYYY-MM-DD. Defaults to today.'),
      due: string('Which occurrence it settles, YYYY-MM-DD. Defaults to the earliest one not yet recorded.'),
      note: string('Why, for the approver.'),
    }, async ({ args, session, ledger, signal }) =>
      proposed(await write(session, `/agent/recurring/${encodeURIComponent(String(args.item))}/proposal`, {
        ledger, amount: args.amount, date: args.date, due: args.due, note: args.note,
      }, signal))),

    textTool('analysis', 'finance_recurring', 'The recurring items (rent, subscriptions, salary) and when each is next due; with suggest, what the ledger looks like it repeats.', {
      within_days: { type: 'integer', description: 'How far ahead to look. Defaults to 14.' },
      lookback_days: { type: 'integer', description: 'How far back to look for overdue ones. Defaults to 45.' },
      suggest: { type: 'boolean', description: 'Instead of the items, the ones the ledger looks like it repeats.' },
    }, async ({ args, session, ledger, signal }) => args.suggest === true
      ? format.recurringSuggestions(await read(session, '/agent/recurring/suggestions', { ledger }, signal))
      : format.recurring(await read(session, '/agent/recurring', { ledger, within_days: args.within_days, lookback_days: args.lookback_days }, signal))),

    textTool('analysis', 'finance_setup', 'What is set up in this ledger: recipes, recurring items, budgets, goals and tax marks.', {
      item: { type: 'string', enum: ['recipe', 'recurring', 'budget', 'goal', 'tax_mark', 'preference', 'aliases'], description: 'What kind of thing.', required: true },
    }, async ({ args, session, ledger, signal }) =>
      format.setup(await read(session, `/agent/setup/${String(args.item)}`, { ledger }, signal))),

    textTool('analysis', 'finance_goals', 'Progress towards the user\'s goals: saved, remaining, and whether they are on track.', {},
      async ({ session, ledger, signal }) => format.goals(await read(session, '/agent/goals', { ledger }, signal))),

    textTool('analysis', 'finance_checks', 'Things worth a look: errors, overdrawn accounts, unreconciled balances.', {
      stale_days: { type: 'integer', description: 'How old a balance check may be before it is called stale. Defaults to 45.' },
    }, async ({ args, session, ledger, signal }) =>
      format.checks(await read(session, '/agent/checks', { ledger, stale_days: args.stale_days }, signal))),

    textTool('analysis', 'finance_budgets', 'How spending is going against the budgets this period, and what is left; with suggest, the budgets the last months of spending imply.', {
      suggest: { type: 'boolean', description: 'Instead of the budgets, the ones the ledger suggests.' },
    }, async ({ args, session, ledger, signal }) => args.suggest === true
      ? format.budgetSuggestions(await read(session, '/agent/budgets/suggestions', { ledger }, signal))
      : format.budgets(await read(session, '/agent/budgets', { ledger }, signal))),

    textTool('analysis', 'finance_report', 'Income statement for a period: income, expenses, net and savings rate, compared with the period before.', {
      start: string('First day, YYYY-MM-DD.'),
      end: string('Last day, YYYY-MM-DD.'),
      account: string('Only this group, such as "Expenses:Food"; its sub-accounts are then shown.'),
      interval: { type: 'string', enum: ['week', 'month'], description: 'Also break the totals down per week or month.' },
      compare: { type: 'boolean', description: 'Also give each account\'s total for the equal period before.' },
    }, async ({ args, session, ledger, signal }) =>
      format.incomeStatement(await read(session, '/agent/reports/income-statement', {
        ledger, start: args.start, end: args.end, account: args.account, interval: args.interval, compare: args.compare === true ? 'true' : undefined,
      }, signal))),

    textTool('analysis', 'finance_breakdown', 'Totals over chosen days, grouped by account, month, weekday and so on.', {
      measure: { type: 'string', enum: ['spending', 'income', 'net'], description: 'What to add up. net can only be grouped by time.' },
      group_by: { type: 'string', enum: ['account', 'payee', 'tag', 'year', 'month', 'week', 'weekday', 'none'], description: 'How to split the totals.' },
      samples: { type: 'array', items: { type: 'object', additionalProperties: true }, description: 'The days to look at, each as {label, months: [1-12], years, days: [from, to] (negative counts from the month end: [1,7] first week, [-7,-1] last week), weekdays: ["sat","sun"], start, end}. Every field given must hold. Leave out for everything.' },
      account: string('Only this account or group, such as "Food".'),
      text: string('Only entries whose payee or narration contains this.'),
      tag: string('Only entries with this tag.'),
      top: { type: 'number', description: 'Keep this many groups and add up the rest. Default 15.' },
    }, async ({ args, session, ledger, signal }) =>
      format.breakdown(await write(session, '/agent/analytics/breakdown', clean({ measure: args.measure, group_by: args.group_by, samples: args.samples, account: args.account, text: args.text, tag: args.tag, top: args.top }), signal, { ledger }))),

    textTool('analysis', 'finance_forecast', 'Expected balances of the cash accounts over the coming days, as a range with planned items.', {
      horizon_days: { type: 'number', description: 'How many days ahead. Default 90, at most 365.' },
      one_offs: { type: 'array', items: { type: 'object', additionalProperties: true }, description: 'Payments or receipts to test, each {date, amount: {number, currency}, direction: "out" or "in", label}.' },
      buffer: string('The lowest balance the user wants to stay above, such as "200".'),
      accounts: { type: 'array', items: { type: 'string' }, description: 'Cash accounts to include. Leave out for all checking, savings and cash accounts.' },
      method: { type: 'string', enum: ['auto', 'median', 'ewma', 'seasonal', 'budget', 'run_rate'], description: 'How ordinary spending is projected. Leave as auto.' },
      include_irregular_income: { type: 'boolean', description: 'Also expect the usual unplanned income. Off by default.' },
    }, async ({ args, session, ledger, signal }) =>
      format.forecast(await write(session, '/agent/analytics/forecast', clean({ horizon_days: args.horizon_days, one_offs: args.one_offs, buffer: args.buffer, accounts: args.accounts, method: args.method, include_irregular_income: args.include_irregular_income }), signal, { ledger }))),

    textTool('analysis', 'finance_debt_plan', 'A month-by-month plan to pay off loans and credit cards: when each is cleared, the interest, and what it saves over paying only the minimums.', {
      monthly_budget: string('The most the user can put towards all debts each month, such as "400". Leave out to see the minimums only.'),
      strategy: { type: 'string', enum: ['avalanche', 'snowball', 'minimum'], description: 'avalanche: highest rate first (least interest). snowball: smallest balance first. Default avalanche.' },
      debts: { type: 'array', items: { type: 'object', additionalProperties: true }, description: 'Rates and minimum payments the ledger does not hold, each {account, rate (annual percent), minimum}. Ask the user rather than guessing.' },
    }, async ({ args, session, ledger, signal }) =>
      format.debtPlan(await write(session, '/agent/analytics/debt-plan', clean({ monthly_budget: args.monthly_budget, strategy: args.strategy, debts: args.debts }), signal, { ledger }))),

    textTool('analysis', 'finance_holdings', 'Investments held: units, cost, value at the latest recorded price, unrealised gain and the annual return.', {},
      async ({ session, ledger, signal }) => format.holdings(await read(session, '/agent/holdings', { ledger }, signal))),

    textTool('analysis', 'finance_patterns', 'Recurring patterns: what repeats, when, and how much.', {
      kind: { type: 'string', enum: ['anomalies', 'trends', 'seasonality'], description: 'Default anomalies.' },
      account: string('Only this group, such as "Food".'),
    }, async ({ args, session, ledger, signal }) =>
      format.patterns(await read(session, '/agent/analytics/patterns', { ledger, kind: args.kind, account: args.account }, signal))),

    textTool('analysis', 'finance_tax', 'A tax year summary: income by kind, tax already paid, the estimate and the allowances used.', {
      year: string('The tax year, such as "2026-27".'),
    }, async ({ args, session, ledger, signal }) =>
      format.tax(await read(session, '/agent/tax', { ledger, year: args.year }, signal))),

    textTool('analysis', 'finance_calculate', 'Work out an arithmetic expression exactly, so you never add up money by hand.', {
      expression: string('Such as "1250 * 12 / 365".', true),
    }, async ({ args, session, signal }) => {
      const result = await read(session, '/agent/calculate', { expression: args.expression }, signal)
      return `${result.expression} = ${result.value}`
    }),

    textTool('analysis', 'finance_open_items', 'Money owed to the user or by the user: unpaid invoices, bills and claims.', {
      account: string('Only this receivable or payable account.'),
    }, async ({ args, session, ledger, signal }) =>
      format.openItems(await read(session, '/agent/open-items', { ledger, account: args.account }, signal))),

    textTool('analysis', 'finance_due', 'What falls due soon: cards, bills and loans, with dates and amounts.', {
      within_days: { type: 'integer', description: 'How far ahead to look. Defaults to 14.' },
    }, async ({ args, session, ledger, signal }) =>
      format.due(await read(session, '/agent/due', { ledger, within_days: args.within_days }, signal))),

    textTool('analysis', 'finance_credit_pools', 'Credit limits and what is used on cards and loans.', {}, async ({ session, ledger, signal }) =>
      format.pools(await read(session, '/agent/credit-pools', { ledger }, signal))),
  ]
}

export interface ReviewDeps {
  finance: Finance
  stateOf(agent: Agent): BeancountView
  ask(request: AskUserQuestionRequest): Promise<AskUserQuestionAnswer>
}

/**
 * The one tool that ends a proposal's wait without the dock page: it shows the person a card with the exact postings
 * and acts on their answer. It is registered only when this profile has the user-question service, and it blocks
 * until the person chooses or dismisses, so the model learns nothing before that.
 */
export interface ReviewCall {
  finance: Finance
  ask: CardAsk
  change: format.Change
  agent: Agent
  signal: AbortSignal
  language?: string | undefined
  says?: string | undefined
}

/** Put one proposal in front of the person as a card, then record their answer as them. */
export async function reviewChange(call: ReviewCall): Promise<string> {
  const { finance, change, language, says } = call
  const answer = await call.ask({ questions: [reviewRequest(change, language, says)], agent: call.agent, signal: call.signal })
  const id = reviewId(change)
  const decision = decisionOf(answer, id, language)
  if (decision === 'dismiss') {
    const said = answer.answers.find(item => item.id === id)?.custom
    return said === undefined || said.trim() === ''
      ? 'The card was dismissed without an answer, so nothing changed. Ask the user what they want to do with the proposal.'
      : `The user answered "${said.trim()}" instead of choosing, so nothing changed. Ask them whether to approve or reject it.`
  }
  const verb = decision === 'approve' ? 'approve' : 'reject'
  const path = `/ledgers/${encodeURIComponent(String(change.ledger_id))}/changes/${encodeURIComponent(change.id)}/${verb}`
  const result = await finance.user<{ status: string }>('POST', path, { body: { note: null }, signal: call.signal })
  return decision === 'approve'
    ? `Approved: ${result.status}. The ledger records it now.`
    : `Rejected: ${result.status}. Nothing was recorded.`
}

export function reviewTool(deps: ReviewDeps): ToolDefinition {
  const { finance } = deps
  return defineTool({
    name: 'finance_review',
    host: 'independent',
    description: 'Offer one of your pending proposals to the user as a card in the conversation, and act on their answer. The card shows the exact postings, and only the user can answer it: you cannot approve your own proposal, and you cannot word its question or buttons. Use it right after proposing a change while the user is there, instead of telling them to open the page.',
    parameters: {
      change: string('The proposal id from the proposal you just made. Defaults to your latest pending proposal.'),
      language: { type: 'string', enum: LANGUAGES, description: 'The language the user writes in, for the card\'s fixed wording. Defaults to English.' },
      says: string('An optional remark for the user, shown on the card as yours. It is not the question.'),
    },
    timeoutMs: 600_000,
    output: { schema: { type: 'string' }, render: (_args, value) => [{ type: 'text', text: value }] },
    async execute(args, exec) {
      const agent = exec.agent
      if (agent === undefined) throw new Error('finance tools work inside a conversation')
      const session = String(agent.session.id)
      const values = args as Record<string, unknown>
      try {
        const ledger = deps.stateOf(agent).ledger ?? undefined
        const pending = await finance.agent<format.Change[]>(session, 'GET', '/agent/proposals', {
          query: { ledger, status: 'pending' },
          signal: exec.signal,
        })
        const wanted = typeof values.change === 'string' && values.change !== '' ? values.change : undefined
        // Prefer this conversation's own proposal: another session's pending change must not be the default card.
        const mine = pending.filter(item => (item as { caller?: { session_id?: string } }).caller?.session_id === session)
        const chosen = wanted === undefined ? (mine.at(-1) ?? pending.at(-1)) : pending.find(item => item.id === wanted)
        if (chosen === undefined) {
          throw new FinanceError(wanted === undefined
            ? 'There is no pending proposal to review. Propose the change first, then offer the card.'
            : `There is no pending proposal "${wanted}". finance_proposals lists the pending ones.`)
        }
        const language = typeof values.language === 'string' ? values.language : undefined
        const says = typeof values.says === 'string' ? values.says : undefined
        return await reviewChange({ finance, ask: deps.ask, change: chosen, agent, signal: exec.signal, language, says })
      } catch (error) {
        return explain(error)
      }
    },
  })
}
