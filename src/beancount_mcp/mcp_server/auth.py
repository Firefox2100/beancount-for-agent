"""OIDC authentication for the MCP transport.

FastMCP implements the OAuth proxy and protocol endpoints.  This module adds the
single-user boundary: only an upstream token whose configured identity claim
matches the configured value may be exchanged for an MCP token.
"""

from __future__ import annotations

import hmac
from typing import Any

from fastmcp.server.auth import OIDCProxy
from fastmcp.server.auth.auth import TokenVerifier
from key_value.aio.stores.filetree import FileTreeStore
from mcp.server.auth.provider import AccessToken


class ClaimMatchingVerifier(TokenVerifier):
    """Accept a verified token only when one top-level claim matches exactly."""

    def __init__(self, verifier: TokenVerifier, claim: str, expected: str):
        super().__init__(required_scopes=verifier.required_scopes)
        self._verifier = verifier
        self._claim = claim
        self._expected = expected

    async def verify_token(self, token: str) -> AccessToken | None:
        access = await self._verifier.verify_token(token)
        if access is None:
            return None
        actual: Any = (access.claims or {}).get(self._claim)
        if actual is None:
            return None
        if not hmac.compare_digest(str(actual).encode(), self._expected.encode()):
            return None
        return access


class SingleUserOIDCProxy(OIDCProxy):
    """Generic OIDC proxy restricted to one configured upstream identity."""

    def __init__(self, *, identity_claim: str, identity_value: str, **kwargs: Any):
        self._identity_claim = identity_claim
        self._identity_value = identity_value
        super().__init__(**kwargs)

    def get_token_verifier(self, **kwargs: Any) -> TokenVerifier:
        verifier = super().get_token_verifier(**kwargs)
        return ClaimMatchingVerifier(verifier, self._identity_claim, self._identity_value)


def oidc_provider(
    *,
    config_url: str,
    client_id: str,
    client_secret: str,
    public_url: str,
    audience: str | None,
    verify_id_token: bool,
    required_scopes: list[str],
    identity_claim: str,
    identity_value: str,
    signing_key: str | None,
    storage_directory: str,
) -> SingleUserOIDCProxy:
    """Build the FastMCP OAuth proxy from validated service configuration."""

    return SingleUserOIDCProxy(
        config_url=config_url,
        client_id=client_id,
        client_secret=client_secret,
        base_url=public_url.rstrip("/"),
        resource_base_url=public_url.rstrip("/"),
        audience=audience,
        verify_id_token=verify_id_token,
        required_scopes=required_scopes,
        valid_scopes=required_scopes,
        identity_claim=identity_claim,
        identity_value=identity_value,
        jwt_signing_key=signing_key,
        client_storage=FileTreeStore(data_directory=storage_directory),
        require_authorization_consent=True,
        enable_cimd=True,
    )
