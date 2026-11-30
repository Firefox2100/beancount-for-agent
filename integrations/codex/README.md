# Codex plugin

This desktop-local Agent Plugin connects Codex to the locally published beancount-mcp service at `http://127.0.0.1:8421/mcp`. Its portable and current-Codex compatibility manifests declare OAuth discovery. Codex signs the user in through the service's configured OIDC provider and stores the resulting MCP tokens; upstream credentials are not stored in this package, a project file or the agent's environment.

Enable and configure OIDC on the service first. Add the repository as a marketplace (`codex plugin marketplace add Firefox2100/beancount-for-agent --ref vX.Y.Z`, no clone needed), install `beancount-mcp` (`codex plugin add beancount-mcp@beancount-for-agent`), complete its OAuth login and run the setup skill. If the service uses another address, change both MCP manifests before installing. Start a new chat after changing or reinstalling the plugin because existing chats do not reload tools.

Approval uses MCP elicitation. The service supplies the exact stored proposal, and Codex must be configured with `mcp_elicitations = true` and `approvals_reviewer = "user"`. Cancellation or an unavailable prompt leaves the proposal pending.
