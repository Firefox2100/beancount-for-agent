import os
from pathlib import Path

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from beancount_mcp.models import Layout

ENV_FILE_VAR = "BEANCOUNT_MCP_ENV_FILE"
SECRETS_DIR_VAR = "BEANCOUNT_MCP_SECRETS_DIR"
DEFAULT_ENV_FILE = ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BEANCOUNT_MCP_", extra="ignore")

    data_dir: Path = Path("data")
    layout: Layout = Layout.YEARLY
    host: str = "127.0.0.1"
    port: int = 8000
    mcp_enabled: bool = False
    mcp_raw_transactions: bool = False
    mcp_tool_groups: str = "all"
    mcp_request_approval: bool = True
    agent_approval_required: bool = True
    auth_token: SecretStr | None = None
    approval_token: SecretStr | None = Field(
        default=None,
        description=(
            "A second secret that a request must present in X-Approval-Token to speak as the user. Set it when agents "
            "hold the bearer token: without it the bearer token alone is enough to approve what an agent proposed."
        ),
    )
    oidc_enabled: bool = False
    public_url: str | None = None
    oidc_config_url: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: SecretStr | None = None
    oidc_audience: str | None = None
    oidc_verify_id_token: bool = False
    oidc_required_scopes: list[str] = Field(default_factory=lambda: ["openid", "profile"])
    oidc_identity_claim: str = "sub"
    oidc_identity_value: SecretStr | None = None
    oidc_signing_key: SecretStr | None = None
    import_max_bytes: int = 5_000_000
    receipts_max_bytes: int = 15_000_000
    receipts_ocr_enabled: bool = False
    receipts_ocr_backend: str = "rapidocr"
    receipts_agent_images: bool = False
    receipts_max_pages: int = 10
    reference_rates_enabled: bool = False
    reference_rates_url: str = "https://api.frankfurter.dev/v2"
    reference_rates_fresh_hours: int = 24
    reference_rates_stale_hours: int = 12

    @field_validator("auth_token", "approval_token", mode="after")
    @classmethod
    def _blank_means_unset(cls, value: SecretStr | None) -> SecretStr | None:
        return value if value is not None and value.get_secret_value().strip() else None

    @field_validator("oidc_identity_claim")
    @classmethod
    def _valid_identity_claim(cls, value: str) -> str:
        value = value.strip()
        if not value or any(character.isspace() for character in value):
            raise ValueError("OIDC identity claim must be a non-empty top-level claim name without whitespace")
        return value

    @model_validator(mode="after")
    def _complete_oidc_configuration(self) -> "Settings":
        if not self.oidc_enabled:
            return self
        missing = [
            name
            for name, value in {
                "AUTH_TOKEN": self.auth_token,
                "PUBLIC_URL": self.public_url,
                "OIDC_CONFIG_URL": self.oidc_config_url,
                "OIDC_CLIENT_ID": self.oidc_client_id,
                "OIDC_CLIENT_SECRET": self.oidc_client_secret,
                "OIDC_IDENTITY_VALUE": self.oidc_identity_value,
            }.items()
            if value is None
        ]
        if missing:
            raise ValueError("OIDC is enabled but these settings are missing: " + ", ".join(missing))
        if not self.oidc_verify_id_token and self.oidc_audience is None:
            raise ValueError("OIDC_AUDIENCE is required unless OIDC_VERIFY_ID_TOKEN is true")
        if not self.oidc_required_scopes:
            raise ValueError("OIDC_REQUIRED_SCOPES must contain at least one scope")
        return self


def load_settings() -> Settings:
    """Build settings from the environment, an env file and optional secrets.

    The env file defaults to `.env` in the working directory and can be moved
    with BEANCOUNT_MCP_ENV_FILE. Secrets are read from BEANCOUNT_MCP_SECRETS_DIR
    when set, as Docker mounts them.
    """
    env_file = Path(os.environ.get(ENV_FILE_VAR, DEFAULT_ENV_FILE))
    secrets_dir = os.environ.get(SECRETS_DIR_VAR)
    return Settings(_env_file=env_file, _secrets_dir=secrets_dir)
