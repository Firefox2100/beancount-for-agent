import hashlib
import os
import tomllib
from pathlib import Path

import tomli_w

from beancount_mcp.ledger.errors import StaleVersion, UnsupportedProfile
from beancount_mcp.ledger.sidecar import sidecar_dir
from beancount_mcp.models import Profile
from beancount_mcp.models.profile import PROFILE_SCHEMA

PROFILE_FILE = "profile.toml"


def migrate(raw: dict) -> dict:
    """Bring a profile read from disk up to the current format. A file with no version is version 1.

    Each step takes the file of one version and returns the next. Version 2 added `preferences` and `aliases`, which
    default to empty, so 1 to 2 needs no change to the content; the number still moves so an older service refuses the file
    instead of reading it and dropping them on its next save.
    """
    version = raw.get("schema_version", 1)
    if not isinstance(version, int) or version < 1:
        raise UnsupportedProfile(f"the profile declares schema_version {version!r}, which is not a version")
    if version > PROFILE_SCHEMA:
        raise UnsupportedProfile(
            f"the profile is format version {version} but this service understands up to {PROFILE_SCHEMA}: update the service "
            "rather than editing it, or the settings in it could be dropped on the next save"
        )
    return {**raw, "schema_version": PROFILE_SCHEMA}


class ProfileStore:
    """The service-side configuration of one ledger, kept in its sidecar."""

    def __init__(self, ledger_root: Path):
        self._path = sidecar_dir(ledger_root) / PROFILE_FILE

    def load(self) -> tuple[Profile, str]:
        data = self._path.read_bytes() if self._path.is_file() else b""
        profile = Profile.model_validate(migrate(tomllib.loads(data.decode()))) if data else Profile()
        return profile, hashlib.sha256(data).hexdigest()

    def save(self, profile: Profile, expected_version: str | None) -> str:
        _, current = self.load()
        if expected_version is not None and expected_version != current:
            raise StaleVersion(f"profile is at version {current}, not {expected_version}")
        content = tomli_w.dumps(profile.model_dump(mode="json", exclude_none=True)).encode()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp = self._path.with_suffix(".tmp")
        temp.write_bytes(content)
        os.replace(temp, self._path)
        return hashlib.sha256(content).hexdigest()
