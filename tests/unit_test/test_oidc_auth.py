import asyncio

from fastmcp.server.auth.auth import TokenVerifier
from mcp.server.auth.provider import AccessToken

from beancount_mcp.mcp_server.auth import ClaimMatchingVerifier


class StubVerifier(TokenVerifier):
    def __init__(self, access: AccessToken | None):
        super().__init__(required_scopes=["openid"])
        self.access = access

    async def verify_token(self, token: str) -> AccessToken | None:
        return self.access


def access(claims: dict) -> AccessToken:
    return AccessToken(token="upstream", client_id="client", scopes=["openid"], claims=claims)


def verify(claims: dict | None, claim: str = "sub", expected: str = "owner") -> AccessToken | None:
    wrapped = ClaimMatchingVerifier(StubVerifier(access(claims) if claims is not None else None), claim, expected)
    return asyncio.run(wrapped.verify_token("token"))


def test_matching_identity_claim_is_accepted():
    assert verify({"sub": "owner"}) is not None


def test_missing_or_different_identity_claim_is_refused():
    assert verify({"sub": "someone-else"}) is None
    assert verify({"email": "owner@example.com"}) is None
    assert verify(None) is None


def test_identity_claim_name_is_configurable():
    assert verify({"employee_id": 42}, "employee_id", "42") is not None
