"""Text folding shared by screening and filtering."""

from __future__ import annotations

import unicodedata


def _strip_marks(part: str) -> str:
    decomposed = unicodedata.normalize("NFKD", part)
    return unicodedata.normalize(
        "NFC", "".join(c for c in decomposed if not unicodedata.combining(c))
    )


def fold(text: str) -> str:
    """Casefold and strip accents so 'análisis' matches 'analisis'.

    The letter ñ is a distinct letter in Spanish (año vs ano) and is kept as is.
    """
    cased = unicodedata.normalize("NFC", text).casefold()
    return "ñ".join(_strip_marks(p) for p in cased.split("ñ"))
