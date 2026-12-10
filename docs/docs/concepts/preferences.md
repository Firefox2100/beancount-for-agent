---
title: What agents should know
---

Some facts should not need repeating in every conversation. `BoC`, `中国银行` and `白金卡` might all mean the same card; one card might be your usual choice for purchases; your salary might always land in one account. Tell the service once and every agent reads it before recording.

## Other names for an account

An account can have any number of other names (aliases), such as `BoC`, `中国银行` or `白金卡` for `Liabilities:BoC:Platinum`. Wherever an agent is asked for an account, any of those names works: case and spacing do not matter, and a name you gave outranks any guess the service would make from the account's full name.

- A name belongs to one account only. Giving it to a second account is refused with the account that already has it.
- A name is short: something that looks like a full account name (with a `:`) is refused.

## Standing rules

A standing rule is a sentence in your own words, such as `Pay with the Barclays Rewards card unless I say otherwise`, `Foreign purchases go on the BoC Platinum card` or `Salary always goes into Barclays Current`. Agents follow it unless you say otherwise in the conversation. When the rule does not settle the case, they ask. A rule guides the agent; it never records anything by itself, and every entry remains a proposal for you to review.

## Where they are kept and who sets them

Both live in the service's profile for the ledger (`preferences` and `aliases`), not in the ledger files.

- Set them yourself in the web interface. Rules are under *What agents should know* on the **Accounts** page; other names are on each account's page. The REST API provides `PUT` and `DELETE` at `/ledgers/{id}/preferences/{rule}` and `/ledgers/{id}/aliases/{account}`.
- Agents read rules with `get_preferences` (or `finance_preferences` in DeepSeek Harness) and see aliases in `list_accounts`. `finance_overview` also includes them, and the Claude Code plugin adds them to its session briefing.
- When you say that something should apply from now on, an agent can submit `propose_setup` with item `preference` or `aliases`. The proposal waits in the inbox, written in plain language, until you approve it.

The DeepSeek Harness dock shows them on its Overview tab.
