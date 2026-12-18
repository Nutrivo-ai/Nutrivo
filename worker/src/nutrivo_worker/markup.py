"""Raw HTML in stored wordings (T-231 (c)): the EU Register of Feed Additives serves some values with markup in them
(`<b>Vitamin</b> B2`, `All animal species <b>with the exception of</b> …`, a trailing `<br>&nbsp;`). A stored
wording keeps the source text verbatim except for that markup: each tag is removed, a line break tag becomes one
space, character references (`&nbsp;`, `&amp;`) become the characters they stand for, and whitespace left at either
end by a removed tag is trimmed. A string with neither a tag nor a character reference is returned unchanged."""
from __future__ import annotations

import html
import re

_BREAK = re.compile(r"[ \t]*<br\s*/?>[ \t]*", re.IGNORECASE)
_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>]*)?/?>")
_REF = re.compile(r"&(?:[A-Za-z][A-Za-z0-9]{1,31}|#[0-9]{1,7}|#[xX][0-9A-Fa-f]{1,6});")


def has_markup(text: str) -> bool:
    return bool(_TAG.search(text) or _REF.search(text))


def strip_markup(text: str) -> str:
    if not has_markup(text):
        return text
    return html.unescape(_TAG.sub("", _BREAK.sub(" ", text))).strip()
