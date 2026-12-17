"""Multi-pattern matching and lightweight lexical similarity for retrieval.

Aho-Corasick built from scratch (no dependencies): one pass over the source
text finds every glossary form that occurs in it, which replaces the old
O(terms x text) substring scans once the glossary grows past a few thousand
entries.  The n-gram helpers give corrections and past conversations a
"near-duplicate ticket" recall without any embedding model.
"""

from __future__ import annotations

from collections import deque
from typing import Iterable

from .normalize import normalize


class AhoCorasick:
    """Classic goto/fail automaton; ``search`` yields (start, end, value)."""

    def __init__(self) -> None:
        self._goto: list[dict[str, int]] = [{}]
        self._fail: list[int] = [0]
        self._out: list[list[tuple[str, object]]] = [[]]
        self._built = False

    def add(self, pattern: str, value: object = None) -> None:
        if not pattern:
            return
        self._built = False
        node = 0
        for ch in pattern:
            nxt = self._goto[node].get(ch)
            if nxt is None:
                nxt = len(self._goto)
                self._goto.append({})
                self._fail.append(0)
                self._out.append([])
                self._goto[node][ch] = nxt
            node = nxt
        self._out[node].append((pattern, value))

    def build(self) -> None:
        queue = deque(self._goto[0].values())
        while queue:
            node = queue.popleft()
            for ch, nxt in self._goto[node].items():
                fail = self._fail[node]
                while fail and ch not in self._goto[fail]:
                    fail = self._fail[fail]
                cand = self._goto[fail].get(ch, 0)
                self._fail[nxt] = cand if cand != nxt else 0
                self._out[nxt] = self._out[nxt] + self._out[self._fail[nxt]]
                queue.append(nxt)
        self._built = True

    def search(self, text: str) -> list[tuple[int, int, object]]:
        """Return every match as (start, end, value) over ``text``."""
        if not self._built:
            self.build()
        matches: list[tuple[int, int, object]] = []
        node = 0
        for index, ch in enumerate(text):
            while node and ch not in self._goto[node]:
                node = self._fail[node]
            node = self._goto[node].get(ch, 0)
            for pattern, value in self._out[node]:
                matches.append((index - len(pattern) + 1, index + 1, value))
        return matches


def non_overlapping_longest(
    matches: Iterable[tuple[int, int, object]],
) -> list[tuple[int, int, object]]:
    """Keep the longest match at every position, dropping nested overlaps."""
    ordered = sorted(matches, key=lambda m: (m[0], -(m[1] - m[0]), m[1]))
    kept: list[tuple[int, int, object]] = []
    occupied_until = -1
    for start, end, value in ordered:
        if start >= occupied_until:
            kept.append((start, end, value))
            occupied_until = end
    return kept


def char_ngrams(text: str, n: int = 3) -> set[str]:
    """Character n-grams of the normalized text (CJK-friendly, no tokenizer)."""
    value = normalize(text)
    if len(value) < n:
        return {value} if value else set()
    return {value[i : i + n] for i in range(len(value) - n + 1)}


def ngram_similarity(a: str, b: str, n: int = 3) -> float:
    """Jaccard similarity over character n-grams, 0..1."""
    ga, gb = char_ngrams(a, n), char_ngrams(b, n)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)
