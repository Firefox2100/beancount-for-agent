<div align="center">
  <img src="docs/static/img/brand-mark.svg" alt="Beancount for agents" width="88" height="88">
  <h1>Beancount for agents</h1>
  <p>Give AI agents useful financial tools without handing them a text editor for your ledger.</p>
  <p><a href="README.zh-cn.md">简体中文</a> · <a href="https://firefox2100.github.io/beancount-for-agent/">Documentation</a></p>
</div>

[![Quality gate status](https://sonarcloud.io/api/project_badges/measure?project=Firefox2100_beancount-for-agent&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=Firefox2100_beancount-for-agent) [![Reliability Rating](https://sonarcloud.io/api/project_badges/measure?project=Firefox2100_beancount-for-agent&metric=reliability_rating)](https://sonarcloud.io/summary/new_code?id=Firefox2100_beancount-for-agent) [![Security Rating](https://sonarcloud.io/api/project_badges/measure?project=Firefox2100_beancount-for-agent&metric=security_rating)](https://sonarcloud.io/summary/new_code?id=Firefox2100_beancount-for-agent)

Beancount for agents is a self-hosted service and set of integrations for working with a [Beancount](https://beancount.github.io/) ledger through AI agents. An agent can record an expense, reconcile an account or pay a card bill through a purpose-built operation. The service turns the request into Beancount entries, validates them, and shows you the exact result.

The ledger remains ordinary Beancount text. You can continue to use it with other tools, keep it in version control, edit it yourself or move it elsewhere.

> [!IMPORTANT]
> The project is still young, but it handles financial records. Keep backups that you know how to restore, and begin with a disposable ledger. Reference valuations, forecasts and tax summaries are estimates. They are not instructions to move money or professional advice.

## Why use it?

- Agents work with financial intent instead of raw files. No API or MCP tool exposes arbitrary ledger reads or writes.
- Agent writes are proposals by default. A person reviews the exact postings before approval.
- Every change is parsed, booked and validated before it replaces ledger files. A failed change leaves the ledger untouched.
- REST, MCP and native integrations share the same asynchronous service layer, so the rules do not drift between clients.
- Multiple ledgers, currencies, account types and file layouts are supported.
- Accounts can expose small recipes for common tasks, including spending, income, transfers, card statements, loan repayments, invoices and trades.

## What's in the repository?

| Component | Purpose |
| --- | --- |
| FastAPI service | Full REST API, browser interface and human approval flow. |
| FastMCP endpoint | Curated tools for agents that support streamable HTTP MCP. |
| Agent HTTP API | The same agent operations over HTTP for native harness plugins. |
| Web interface | Create ledgers, review proposals, inspect accounts and manage user-only settings. |
| Integrations | Native or packaged support for Codex, Claude Code and DeepSeek Harness. |
| Documentation site | Concepts, deployment guides, worked examples and generated API references. |

Every write follows the same path:

```text
agent or plugin
      │
      ▼
REST API / MCP tools
      │
      ▼
service layer -> proposal and human review
      │
      ▼
Beancount parse, booking and validation
      │
      ▼
atomic ledger write
```

## Quick start with Docker

The service is published on Docker Hub as [`firefox2100/beancount-mcp`](https://hub.docker.com/r/firefox2100/beancount-mcp).

### 1. Pull the image

```bash
docker pull firefox2100/beancount-mcp:latest
```

For a reproducible deployment, replace `latest` with a release version. Images whose tag ends in `-ocr` include receipt and scanned-document reading. You can still build locally with the repository's `Dockerfile` when you need a modified image.

### 2. Prepare the data and configuration

```bash
mkdir -p ~/finance/data ~/finance/service
openssl rand -hex 24
```

Save the generated value in `~/finance/service/.env`:

```dotenv
BEANCOUNT_MCP_AUTH_TOKEN=replace-with-the-generated-token
BEANCOUNT_MCP_MCP_ENABLED=true
BEANCOUNT_MCP_LAYOUT=yearly
BEANCOUNT_MCP_AGENT_APPROVAL_REQUIRED=true
```

Protect the file with `chmod 600 ~/finance/service/.env`. The token belongs in the service and client credential stores, never in an agent's prompt, shell environment or accessible files.

### 3. Run the service

Create `~/finance/service/compose.yaml`, replacing `/home/you` with your home directory:

```yaml
services:
  beancount-mcp:
    image: firefox2100/beancount-mcp:latest
    restart: unless-stopped
    env_file: .env
    ports:
      - "127.0.0.1:8421:8000"
    volumes:
      - /home/you/finance/data:/data
```

The container runs as uid `1000`, so the mounted data directory must be writable by that user.

```bash
cd ~/finance/service
docker compose up -d
```

Open `http://127.0.0.1:8421/ui/` and sign in with the token. The service begins with no ledgers; create one in the web interface or copy an existing supported ledger directory into `~/finance/data`.

The port is bound to loopback deliberately. If you make it reachable from another machine, put it behind TLS and suitable access control.

For the complete walkthrough, see the [quickstart](docs/docs/getting-started/quickstart.md), [first-ledger guide](docs/docs/getting-started/first-ledger.md) and [backup and upgrade guide](docs/docs/getting-started/backup-and-upgrade.md).

## Run from source

You need Python 3.12 and [uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/Firefox2100/beancount-for-agent.git
cd beancount-for-agent
uv sync
cp .env.example .env
# Edit .env and set at least BEANCOUNT_MCP_AUTH_TOKEN.
uv run beancount-mcp
```

The default address is `http://127.0.0.1:8000`. MCP is disabled until `BEANCOUNT_MCP_MCP_ENABLED=true` is set. See the [configuration reference](docs/docs/getting-started/configuration.md) for authentication, optional OIDC for MCP, tool groups, receipt OCR and reference-rate settings.

## Connect an agent

- [Codex](docs/docs/guides/codex.md) uses the packaged plugin and can use the service's MCP elicitation flow for user-approved changes.
- [Claude Code](docs/docs/guides/claude-code.md) provides an MCP connection, ledger guard, session briefing and review commands.
- [DeepSeek Harness](docs/docs/guides/deepseek-harness.md) uses native tools, keeps the active ledger in the session and provides approval UI in the harness.
- [Other MCP clients](docs/docs/guides/other-agents.md) can connect to the streamable HTTP endpoint at `/mcp`.

The bearer token authorises the service; it is not an approval credential. Agent proposals still require a separate human decision unless you explicitly disable that boundary.

## Documentation

The hosted documentation is available at [firefox2100.github.io/beancount-for-agent](https://firefox2100.github.io/beancount-for-agent/), in English and Simplified Chinese.

To preview it locally, install Node.js 20 or newer and pnpm 12:

```bash
pnpm install
pnpm --filter beancount-mcp-docs start
```

Build both locales with:

```bash
pnpm --filter beancount-mcp-docs build
```

## Development

The Python package uses `uv`; the integrations and documentation form a pnpm workspace.

```bash
uv sync
uv run pytest

pnpm install
pnpm test
```

Generated REST and MCP contracts live in `integrations/contract/`. After changing a route, tool or schema, regenerate them and the reference documentation:

```bash
uv run python scripts/export_contract.py
uv run python scripts/generate_docs.py
```

Useful starting points:

- [`src/beancount_mcp/`](src/beancount_mcp/) contains the service, domain models, ledger engine, APIs and web UI.
- [`integrations/`](integrations/) contains the shared JavaScript client and harness integrations.
- [`docs/`](docs/) contains the Docusaurus site and translations.
- [`tests/`](tests/) contains unit and integration tests.
- [`AGENTS.md`](AGENTS.md) documents the architectural constraints for contributors and coding agents.

Contributions and bug reports are welcome through [GitHub issues](https://github.com/Firefox2100/beancount-for-agent/issues) and pull requests. Please include tests for behavioural changes and keep the generated contracts and reference pages current.

## Security and privacy

- Keep `BEANCOUNT_MCP_AGENT_APPROVAL_REQUIRED=true` unless you deliberately want agent proposals applied immediately.
- Leave the service on a trusted loopback unless it is protected by TLS and access control.
- Keep bearer tokens, bank details and ledger files outside the agent's reach.
- Back up the whole ledger directory, including its `.sidecar` data, before upgrades.
- Report a suspected vulnerability privately to the repository owner rather than opening a public issue with exploit details.

Read the full [security model](docs/docs/concepts/security.md) before using real financial data.

## Project status

The service and integrations are usable and tested, but the project is still evolving. APIs, MCP tool names and plugin compatibility may change before a stable release. DeepSeek Harness is itself a public beta and can break between patch releases.

This project is independent and is not endorsed by or affiliated with the Beancount or Fava projects.

## License

The code written specifically for this project is licensed under the **GNU General Public License, version 2 or, at your option, any later version** (`GPL-2.0-or-later`). Beancount itself is licensed under GPL version 2 only. Any part of this project that is considered a derivative work of Beancount therefore remains under **GPL version 2 only** (`GPL-2.0-only`).

The full GPL version 2 text is provided in [`LICENSE`](LICENSE). Bundled third-party material retains its own licence notices. The software comes without warranty; review the applicable terms before redistributing modified versions.
