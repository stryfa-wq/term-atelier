"""Text normalisation helpers shared by retrieval, learning and guards.

Deliberately small: NFKC, whitespace folding, edge-punctuation trimming and
case folding.  No fuzzy matching, no third-party tokenizer.
"""

from __future__ import annotations

import re
import unicodedata

_WHITESPACE = re.compile(r"\s+")
_EDGE_PUNCTUATION = " \t\r\n.,;:!?。，；：！？、…\"'“”‘’()（）[]【】{}《》<>-—–_/\\|*`~"
_DIGITS = re.compile(r"\d+(?:[.,]\d+)*")


def normalize(text: str | None) -> str:
    """Return a stable comparison form for a phrase or sentence."""
    value = unicodedata.normalize("NFKC", text or "")
    value = _WHITESPACE.sub(" ", value).strip()
    value = value.strip(_EDGE_PUNCTUATION)
    return value.casefold()


def squeeze(text: str | None) -> str:
    """Collapse whitespace without changing case (for display and storage)."""
    return _WHITESPACE.sub(" ", text or "").strip()


def contains(haystack: str | None, needle: str | None) -> bool:
    """Normalised substring test.  An empty needle never matches."""
    n = normalize(needle)
    if not n:
        return False
    return n in normalize(haystack)


def extract_numbers(text: str | None) -> list[str]:
    """Numbers in order of appearance, with thousands/decimal separators kept."""
    return _DIGITS.findall(text or "")


def has_cjk(text: str | None) -> bool:
    return any("\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" for ch in (text or ""))


def lang_pair(source_lang: str, target_lang: str) -> str:
    return f"{source_lang}-{target_lang}"


def split_pair(pair: str | None) -> tuple[str, str] | None:
    if not pair or "-" not in pair:
        return None
    source, target = pair.split("-", 1)
    if not source or not target:
        return None
    return source, target


def pair_matches(pattern: str | None, pair: str) -> bool:
    """Match a lang-pair pattern against a concrete ``zh-en`` pair.

    A pattern may be exact (``zh-en``), fully generic (``*``), or use a
    single-side wildcard (``*-en``, ``zh-*``).  This lets one persona or
    plugin serve all translations into English, for example.
    """
    value = (pattern or "*").strip()
    if value in ("*", "", pair):
        return True
    parts = split_pair(value)
    actual = split_pair(pair)
    if parts is None or actual is None:
        return False
    source, target = actual
    return (source == parts[0] or parts[0] == "*") and (
        target == parts[1] or parts[1] == "*"
    )
