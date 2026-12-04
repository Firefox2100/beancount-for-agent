import type { SidebarsConfig } from '@docusaurus/plugin-content-docs'

const sidebars: SidebarsConfig = {
  main: [
    'intro',
    {
      type: 'category',
      label: 'Getting started',
      items: ['getting-started/quickstart', 'getting-started/configuration', 'getting-started/first-ledger', 'getting-started/backup-and-upgrade'],
    },
    {
      type: 'category',
      label: 'Concepts',
      items: [
        'concepts/ledgers',
        'concepts/proposals',
        'concepts/accounts',
        'concepts/recipes',
        'concepts/setup',
        'concepts/preferences',
        'concepts/responses',
        'concepts/views',
        'concepts/goals',
        'concepts/checks',
        'concepts/budgets',
        'concepts/reports',
        'concepts/analytics',
        'concepts/forecasting',
        'concepts/debt',
        'concepts/tax',
        'concepts/recurring',
        'concepts/receipts',
        'concepts/reconciliation',
        'concepts/imports',
        'concepts/security',
        'concepts/stability',
      ],
    },
    {
      type: 'category',
      label: 'Guides',
      items: [
        'guides/web-interface',
        'guides/claude-code',
        'guides/codex',
        'guides/deepseek-harness',
        'guides/other-agents',
        'guides/fava',
        'guides/worked-examples',
      ],
    },
    {
      type: 'category',
      label: 'Reference',
      items: ['reference/mcp-tools', 'reference/agent-api', 'reference/rest-api', 'reference/recipes'],
    },
    {
      type: 'category',
      label: 'Development',
      items: ['development/architecture', 'development/testing', 'development/integrations', 'development/releasing'],
    },
  ],
}

export default sidebars
