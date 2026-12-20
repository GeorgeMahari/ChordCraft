"""Text normalization used for song identity and search."""

from __future__ import annotations

import re
import unicodedata


def normalize(text: str) -> str:
    """Lowercase, strip diacritics and punctuation, collapse whitespace.

    >>> normalize("  Ciocârlia — (Live) ")
    'ciocarlia live'
    """
    decomposed = unicodedata.normalize("NFKD", text)
    without_marks = "".join(c for c in decomposed if not unicodedata.combining(c))
    cleaned = re.sub(r"[^\w\s]", " ", without_marks.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def like_escape(text: str) -> str:
    """Escape LIKE wildcards; used with `escape='\\'` in parameterized queries."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
