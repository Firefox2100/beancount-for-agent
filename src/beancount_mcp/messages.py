"""Text the services write for a person, keyed so the web interface can show it in the reader's language.

`say` returns plain English, the only thing an agent or the API ever sees, and remembers which message it came from
and with what values. The web interface looks the text up again (`keyed`) and translates the template. Keeping the
key beside the text, and not inside the models, leaves every schema and tool result exactly as it was.

The template is a gettext message with named `%(value)s` fields, written as a literal at the call so extraction
finds it; a literal percent sign is `%%`. Values are filled in the same way in every language, so numbers, dates and
account names are never translated.
"""

from collections import OrderedDict

LIMIT = 20_000

_fixed: dict[str, str] = {}
_recent: OrderedDict[str, tuple[str, dict]] = OrderedDict()


def say(template: str, **values) -> str:
    text = template % values if values else template.replace("%%", "%")
    if not values:
        _fixed[text] = template
        return text
    _recent[text] = (template, values)
    _recent.move_to_end(text)
    while len(_recent) > LIMIT:
        _recent.popitem(last=False)
    return text


def keyed(text: str) -> tuple[str, dict] | None:
    """The template and values a text was made from, or None for anything else (ledger content, say)."""
    if text in _fixed:
        return _fixed[text], {}
    return _recent.get(text)


def static(text: str) -> str:
    """Register a text that comes from data (a rates file) and is its own message: the translation script reads those files."""
    _fixed[text] = text
    return text
