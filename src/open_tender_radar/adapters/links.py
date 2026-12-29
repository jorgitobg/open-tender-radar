"""Allow-list for notice links: they come from untrusted feeds and end up in reports."""

from __future__ import annotations

import re

_PLACSP_HOSTS = r"(?:contrataciondelestado\.es|contrataciondelsectorpublico\.gob\.es)"
# Whole-string match: https, exact host, no userinfo or port, a non-empty path or query, and only
# characters that cannot break out of a Markdown <autolink> or a table cell.
_PLACSP = re.compile(rf"https://{_PLACSP_HOSTS}/[A-Za-z0-9._~%/?&=:+,;#-]+")
_TED_NUMBER = re.compile(r"[0-9]{1,8}-[0-9]{4}")


def ted_url(publication_number: str) -> str | None:
    """Canonical public notice page, only for a well-formed publication number."""
    if not _TED_NUMBER.fullmatch(publication_number):
        return None
    return f"https://ted.europa.eu/en/notice/-/detail/{publication_number}"


def placsp_url(href: str) -> str | None:
    """The href when it points to a page on an official PLACSP host, otherwise None."""
    return href if _PLACSP.fullmatch(href) else None
