---
title: What agents should know
---

Some things you would otherwise have to repeat in every conversation: that "BoC", "中国银行" and "白金卡" all mean one card, that you pay with one card unless you say otherwise, that foreign purchases always go on another, that your salary always lands in one account. You tell the service once, and every agent, in every harness, reads it before recording.

## Other names for an account

An account can have any number of other names (aliases), such as `BoC`, `中国银行` or `白金卡` for `Liabilities:BoC:Platinum`. Wherever an agent is asked for an account, any of those names works: case and spacing do not matter, and a name you gave outranks any guess the service would make from the account's full name.

- A name belongs to one account only. Giving it to a second account is refused with the account that already has it.
- A name is short: something that looks like a full account name (with a `:`) is refused.

## Standing rules

A standing rule is a sentence in your own words, such as "Pay with the Barclays Rewards card unless I say otherwise", "Foreign purchases go on the BoC Platinum card" or "Salary always goes into Barclays Current". Agents follow them unless you say otherwise in the conversation, and ask when a rule does not settle the case. They are instructions to the agent, not to the service: nothing is recorded automatically, and every entry is still a proposal you review.

## Where they are kept and who sets them

Both live in the service's profile for the ledger (`preferences` and `aliases`), not in the ledger files.

- **You** set them in the web interface: rules on the **Accounts** page under *What agents should know*, other names on each account's own page. The REST API has `PUT` and `DELETE` on `/ledgers/{id}/preferences/{rule}` and `/ledgers/{id}/aliases/{account}`.
- **An agent** reads them with `get_preferences` (DeepSeek Harness: `finance_preferences`, and at the end of `finance_overview`), and sees each account's other names in `list_accounts`. The Claude Code plugin puts them in the briefing at the start of every session.
- **An agent proposes** new ones when you tell it something that should last ("from now on…"): `propose_setup` with item `preference` or `aliases`. Like every setup change it waits in the inbox, shown in plain words, and is never applied without you.

The DeepSeek Harness dock shows them on its Overview tab.
