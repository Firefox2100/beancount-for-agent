/**
 * The service publishes its MCP tools as `integrations/contract/mcp-tools.json`; the plugin answers them with native
 * tools. This test is the guard that the two stay in step: a tool the service gains fails here until the plugin covers
 * it, and a name that drifts out of `CATALOGUE` fails here too.
 */
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { CATALOGUE } from '../src/tools.ts'

interface ContractTool {
  name: string
}

/** Which MCP tools each plugin tool answers. Two names on one line means both read or write the same thing. */
const COVERS: Record<string, readonly string[]> = {
  finance_amend: ['amend_transaction'],
  finance_calculate: ['calculate'],
  finance_close_account: ['close_account'],
  finance_create_ledger: ['create_ledger'],
  finance_delete: ['delete_transaction'],
  finance_balances: ['get_balances'],
  finance_breakdown: ['get_breakdown'],
  finance_budgets: ['get_budgets', 'suggest_budgets'],
  finance_checks: ['get_checks'],
  finance_credit_pools: ['get_credit_pools'],
  finance_due: ['get_due'],
  finance_position: ['get_financial_position'],
  finance_forecast: ['get_forecast'],
  finance_preferences: ['get_preferences'],
  finance_holdings: ['get_holdings'],
  finance_debt_plan: ['get_debt_plan'],
  finance_goals: ['get_goals'],
  finance_statements: ['list_imports', 'get_import'],
  finance_report: ['get_income_statement'],
  finance_open_items: ['get_open_items'],
  finance_patterns: ['get_patterns'],
  finance_proposals: ['list_my_proposals', 'get_proposal'],
  finance_receipt: ['get_receipt'],
  finance_recurring: ['get_recurring', 'suggest_recurring'],
  finance_setup: ['get_setup'],
  finance_tax: ['get_tax_summary'],
  finance_transactions: ['search_transactions', 'get_transaction'],
  finance_account_types: ['list_account_types'],
  finance_accounts: ['list_accounts'],
  finance_ledgers: ['list_ledgers'],
  finance_recipes: ['list_recipes'],
  finance_open_account: ['open_account'],
  finance_recipe: ['perform_recipe'],
  finance_preview_recipe: ['preview_recipe'],
  finance_import: ['propose_import'],
  finance_propose_reconciliation: ['propose_reconciliation'],
  finance_propose_setup: ['propose_setup'],
  finance_reconcile: ['reconcile_account'],
  finance_expense: ['record_expense'],
  finance_income: ['record_income'],
  finance_record_recurring: ['record_recurring'],
  finance_transfer: ['record_transfer'],
  finance_submit_statement: ['submit_statement'],
  finance_withdraw: ['withdraw_proposal'],
}

const contract = JSON.parse(
  readFileSync(new URL('../../contract/mcp-tools.json', import.meta.url), 'utf8'),
) as ContractTool[]

/** Answered by a tool the plugin registers on its own (the approval card), not through the catalogue. */
const ELSEWHERE: Record<string, string> = { request_approval: 'finance_review' }

const registered = [...CATALOGUE.core, ...CATALOGUE.record, ...CATALOGUE.analysis]

describe('coverage of the service tools', () => {
  it('names only tools the plugin actually registers', () => {
    const unknown = Object.keys(COVERS).filter(name => !registered.includes(name))
    expect(unknown).toEqual([])
  })

  it('answers every tool the service publishes', () => {
    const covered = new Set([...Object.values(COVERS).flat(), ...Object.keys(ELSEWHERE)])
    const missing = contract.map(tool => tool.name).filter(name => !covered.has(name))
    expect(missing).toEqual([])
  })

  it('does not claim a tool the service does not publish', () => {
    const published = new Set(contract.map(tool => tool.name))
    const invented = [...new Set(Object.values(COVERS).flat())].filter(name => !published.has(name))
    expect(invented).toEqual([])
  })

  it('leaves the tools that only make sense in a conversation uncovered', () => {
    const uncovered = registered.filter(name => !(name in COVERS))
    expect(uncovered.sort()).toEqual([
      'finance_batch',
      'finance_overview',
      'finance_use_ledger',
    ])
  })

  it('keeps the two skills in step: what one tells the model about a tool, the other does too', () => {
    const dsh = readFileSync(new URL('../skills/finance/SKILL.md', import.meta.url), 'utf8')
    const claude = readFileSync(new URL('../../claude-code/skills/beancount/SKILL.md', import.meta.url), 'utf8')
    const only: string[] = []
    for (const [tool, answers] of Object.entries(COVERS)) {
      const inDsh = dsh.includes(tool)
      const inClaude = answers.some(name => claude.includes(name))
      if (inDsh !== inClaude) only.push(`${tool} ${inDsh ? 'is in the DSH skill only' : 'is in the Claude skill only'}`)
    }
    expect(only).toEqual([])
  })
})
