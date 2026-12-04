"""What the user tells every agent once, instead of in each conversation: other names for accounts, and standing rules."""

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

PreferenceId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
AliasName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


def alias_key(name: str) -> str:
    """How two names are compared: case and surrounding space ignored, in any script (BoC, boc, 中国银行)."""
    return " ".join(name.casefold().split())


class Preference(BaseModel):
    """A standing rule in the user's words, such as "Pay with the Barclays card unless I say otherwise"."""

    text: str = Field(min_length=1, max_length=300, description="The rule, as the user would say it.")

    @field_validator("text")
    @classmethod
    def _one_line(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("the rule is empty")
        return value


class AccountAliases(BaseModel):
    """Other names the user calls an account by, such as BoC, 中国银行 or 白金卡. Each name belongs to one account only."""

    names: list[AliasName] = Field(min_length=1, max_length=20)

    @field_validator("names")
    @classmethod
    def _distinct(cls, names: list[str]) -> list[str]:
        seen: dict[str, str] = {}
        for name in names:
            if alias_key(name) in seen:
                raise ValueError(f"{name!r} is given twice")
            seen[alias_key(name)] = name
        return names


class Guidance(BaseModel):
    """The user's standing instructions for agents. Follow them unless the user says otherwise in the conversation."""

    preferences: dict[str, str] = Field(default_factory=dict, description="Rules by id, in the user's words.")
    aliases: dict[str, list[str]] = Field(default_factory=dict, description="Other names for accounts, by account. Any of them can be passed where an account is asked for.")
    notice: str = "These are the user's own standing instructions. Apply them when recording, and ask when one does not settle the case."
