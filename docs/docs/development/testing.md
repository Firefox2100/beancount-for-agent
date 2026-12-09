---
title: Testing
---

## Python

```bash
uv run pytest
```

Tests live under `tests/`, which is not a package, in one folder per kind:

- `tests/unit_test/`: pure logic (models, rendering, layout, configuration, recipe helpers, views, details, resolution) with no HTTP.
- `tests/integration_test/`: the API, the agent API, the MCP tools and the web interface against real **temporary** ledgers. `integration_test` is a package because it has shared helpers.

Never test against a real ledger. Shared fixtures go in the `conftest.py` of the level they serve, and helper modules sit beside it, never imported from `conftest`. Tests use `httpx2` (the replacement for `httpx`) through FastAPI's test client, and a MCP client from `fastmcp` for the tool layer.

New behaviour needs a test at the layer it lives in. A web page needs a case in `test_ui.py`; a recipe needs cases for the lenient input paths and a check that the ledger is still healthy afterwards.

## Translating the web interface

The interface's text is written in English in the templates (`{% trans %}`, `_()`) and in Python (`gettext_`, `ngettext_`; `_N` marks a word for the catalogue without translating it where it stands), and a gettext catalogue per language translates it (`src/beancount_mcp/ui/locale/<language>/LC_MESSAGES/messages.po`). Babel is a development dependency; the service reads the compiled `messages.mo`, which is committed.

```bash
uv run python scripts/i18n.py extract   # find the strings, update every language's .po
uv run python scripts/i18n.py compile   # write the .mo files
uv run python scripts/i18n.py check     # stale .mo or untranslated string: fails
```

Text a service writes for a person (a check finding, a forecast note, a tax caveat) is written with `say` from `beancount_mcp/messages.py`: `say("%(n)s transaction(s) are flagged as pending", n=3)`. It returns the English text, which is all an agent or the API ever sees, and remembers the template and values. The interface looks the text up again and translates the template, so no model or tool schema changes. Write the template as a literal with named `%(value)s` fields (a literal percent is `%%`), and put numbers, dates and account names in values, not in the template. Prose that lives in a data file (the tax rates' `unverified` lists) is registered with `messages.static` and picked up by the extract command.

A test runs the check, so a new string needs its translation in the same change. To add a language, add its code to `LANGUAGES` in `scripts/i18n.py` and in `ui/i18n.py`, then extract and translate.

## The generated files are tested

Two generated artefacts are checked for staleness:

```bash
uv run python scripts/export_contract.py --check   # integrations/contract/
uv run python scripts/generate_docs.py --check     # docs/docs/reference/
```

The contract check also runs inside `pytest`. Regenerate by running the scripts without `--check` and commit the result.

## JavaScript

```bash
pnpm install
pnpm test
```

This runs every package in `integrations/`:

- `client`: the shared REST client, against a stub fetch.
- `claude-code`: the plugin's scripts and hooks, against a stub HTTP service. The skill is checked against the contract: every tool it names must exist, and it must mention every write tool.
- `dsh`: the DeepSeek Harness plugin, against a stub service: state, guard, tools, routes and the service wrapper. No DSH installation is needed.

## Checking the DSH plugin against DSH

The unit tests cannot prove the plugin loads in the harness. `integrations/dsh/scripts/dev.sh` runs a development profile (`beancount-dev`) on its own port, in its own DSH home (`~/workspace/dsh-dev-home`, or `DSH_HOME`) so `~/.dsh` stays clean. Point the profile's `beancount` entry at a throwaway service, never at real ledgers. A rebuilt `lib/` hot-reloads; a manifest change needs a restart.

## Documentation

```bash
cd docs
pnpm build
```

The build fails on a broken link. See [Integrations](integrations.md) for what the `reference/` pages are generated from.
