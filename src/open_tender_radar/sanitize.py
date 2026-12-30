"""The one sanitiser for untrusted feed text, applied when a report is rendered."""

from __future__ import annotations

import re
import unicodedata

# Control, format (bidi overrides, zero-width) and lone surrogate characters.
_DROPPED = {"Cc", "Cf", "Cs"}
# Anything that can open inline Markdown, GFM or raw HTML. Ordinary punctuation is left alone.
_MARKUP = re.compile(r"[\\`*_\[\]<>|~$]")
_ENTITY = re.compile(r"&(?=#?\w+;)")


def clean(text: str) -> str:
    """One line of printable text: line breaks and tabs become spaces, the rest is dropped."""
    joined = " ".join(text.splitlines()).replace("\t", " ")
    return "".join(c for c in joined if unicodedata.category(c) not in _DROPPED)


def markdown(text: str) -> str:
    """``clean`` text that renders literally in Markdown: no HTML, links, images or emphasis."""
    escaped = _MARKUP.sub(r"\\\g<0>", clean(text))
    escaped = _ENTITY.sub(r"\\&", escaped)
    # GFM also links bare URLs, www. hosts and e-mail addresses.
    escaped = escaped.replace("://", "\\://")
    escaped = re.sub(r"(?i)(www)\.", r"\1\\.", escaped)
    # A final run of "#" would be eaten as the closing sequence of a heading.
    escaped = re.sub(r"(?<![^ ])#(?=#*\s*$)", r"\\#", escaped)
    # GFM finds e-mail addresses after unescaping, so "\@" is not enough: split with a comment.
    return re.sub(r"(?<=[\w.+-])@", "<!-- -->@", escaped)
