"""The web interface's language: one per request, chosen by a cookie, then the browser, then English.

Strings are written in English in the templates (`{% trans %}`) and in Python (`_()`), and a gettext catalogue per
language translates them. A string with no translation shows as written. Only text the interface itself writes is
translated: ledger content (account names, narrations, a person's own rules) never is.
"""

import gettext
from contextvars import ContextVar
from pathlib import Path

from beancount_mcp.messages import keyed

LOCALES = Path(__file__).parent / "locale"
DEFAULT = "en"
# Language tag -> (name written in that language, `lang` attribute). English needs no catalogue.
LANGUAGES = {"en": "English", "zh_Hans": "简体中文"}
HTML_LANG = {"en": "en", "zh_Hans": "zh-Hans"}
COOKIE = "ui_lang"

_current: ContextVar[str] = ContextVar("ui_language", default=DEFAULT)
_catalogues: dict[str, gettext.NullTranslations] = {}


def catalogue(language: str) -> gettext.NullTranslations:
    if language not in _catalogues:
        _catalogues[language] = gettext.translation("messages", LOCALES, languages=[language], fallback=True)
    return _catalogues[language]


def current() -> str:
    return _current.get()


def use(language: str):
    """Make `language` the one for the rest of this request. Returns the token for `reset`."""
    return _current.set(language if language in LANGUAGES else DEFAULT)


def reset(token) -> None:
    _current.reset(token)


def gettext_(message: str) -> str:
    return catalogue(current()).gettext(message)


def ngettext_(singular: str, plural: str, n: int) -> str:
    return catalogue(current()).ngettext(singular, plural, n)


def translate(text: str) -> str:
    """A text a service wrote through `messages.say`, in the reader's language; anything else as it is."""
    found = keyed(text)
    if found is None or current() == DEFAULT:
        return text
    template, values = found
    values = {name: translate(value) if type(value) is str else value for name, value in values.items()}
    return gettext_(template) % values if values else gettext_(template).replace("%%", "%")


_ = gettext_


def choose(cookie: str | None, accept: str | None) -> str:
    """The cookie if it names a language we have, else the first language in `Accept-Language` we have, else English."""
    if cookie in LANGUAGES:
        return cookie
    ranked = []
    for index, part in enumerate((accept or "").split(",")):
        tag, _, rest = part.strip().partition(";")
        weight = 1.0
        if rest.strip().startswith("q="):
            try:
                weight = float(rest.strip()[2:])
            except ValueError:
                weight = 0.0
        if tag:
            ranked.append((-weight, index, tag.lower()))
    for _weight, _index, tag in sorted(ranked):
        if tag.startswith("zh") and "-hant" not in tag and tag not in ("zh-tw", "zh-hk", "zh-mo"):
            return "zh_Hans"
        if tag == "en" or tag.startswith("en-"):
            return DEFAULT
    return DEFAULT


class LanguageMiddleware:
    """Sets the request's language for everything that runs under it (pure ASGI, so the context reaches the handlers)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope.get("path", "").startswith("/ui"):
            await self.app(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"] if k.lower() in (b"cookie", b"accept-language")}
        cookies = {}
        for pair in headers.get("cookie", "").split(";"):
            name, _, value = pair.strip().partition("=")
            cookies[name] = value
        token = use(choose(cookies.get(COOKIE), headers.get("accept-language")))
        try:
            await self.app(scope, receive, send)
        finally:
            reset(token)
