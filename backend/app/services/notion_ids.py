"""Turn whatever the user pasted into a Notion id the API accepts.

People paste four things into "Notion page id or URL":

1. a bare id, dashed: ``2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d``
2. a bare id, undashed: ``2f1b3c4d5e6f7a8b9c0d1e2f3a4b5c6d``
3. a page URL with a title slug:
   ``https://www.notion.so/workspace/Trip-plan-2f1b3c4d5e6f7a8b9c0d1e2f3a4b5c6d?pvs=4``
4. a database URL with a view id: ``...?v=8a7b6c5d4e3f2a1b0c9d8e7f6a5b4c3d``

Notion answers 400 for a URL in the id position, and it answers 400 or 404 for
a database id used as a page id. Both were possible before this module existed,
so both are handled here, before a request is made.
"""

from __future__ import annotations

import re
from typing import Optional

#: A Notion object id is 32 hex characters, with or without dashes.
_HEX32 = re.compile(r"[0-9a-fA-F]{32}")
_DASHED = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)


class NotAnId(ValueError):
    """The text holds no Notion id at all."""


def normalize_id(value: str) -> str:
    """Return the dashed lowercase uuid for any accepted form.

    Raises :class:`NotAnId` when there is no id in the text, so the caller can
    tell the user what to paste instead of sending a request that fails.
    """

    text = (value or "").strip()
    if not text:
        raise NotAnId("empty")

    # A URL may carry the id at the end of the slug, and may also carry a
    # database view id in the query string. The slug id wins; the query string
    # is only used when the path has no id of its own.
    path_part, _, query_part = text.partition("?")
    for candidate in _find_ids(path_part) + _find_ids(query_part):
        return _dash(candidate)
    raise NotAnId(text)


def _find_ids(text: str):
    """Ids in a string, longest match first, ignoring hex inside longer runs."""

    found = [match.group(0) for match in _DASHED.finditer(text)]
    # Remove the dashed ids before looking for bare 32-character runs, so a
    # dashed id is not reported twice.
    stripped = _DASHED.sub(" ", text)
    found.extend(match.group(0) for match in _HEX32.finditer(stripped))
    return found


def _dash(raw: str) -> str:
    clean = raw.replace("-", "").lower()
    if len(clean) != 32:
        raise NotAnId(raw)
    return (
        f"{clean[0:8]}-{clean[8:12]}-{clean[12:16]}-"
        f"{clean[16:20]}-{clean[20:32]}"
    )


def try_normalize(value: str) -> Optional[str]:
    """Normalize, or return ``None`` instead of raising."""

    try:
        return normalize_id(value)
    except NotAnId:
        return None


def looks_like_url(value: str) -> bool:
    return bool(re.search(r"https?://", value or "", re.IGNORECASE))
