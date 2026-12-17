"""Knowledge index: semantic recall over terms, corrections and history.

Vectors live in the local SQLite ``vectors`` table; embeddings come from an
optional OpenAI-compatible endpoint (local bge-small/base/m3 GGUF via
llama.cpp, or a cloud embeddings API).  When embeddings are disabled or the
endpoint is down, everything degrades to lexical recall (Aho-Corasick for
terms, character n-grams for corrections and history) — the workbench never
depends on the embedding service being up.
"""

from __future__ import annotations

import threading
from typing import Callable

from .backends.embeddings import EmbeddingClient, EmbeddingError, cosine
from .matcher import ngram_similarity
from .models import EmbeddingSettings
from .normalize import normalize
from .store import Store

KIND_TERM = "term"
KIND_CORRECTION = "correction"
KIND_HISTORY = "history"


class KnowledgeIndex:
    """Best-effort semantic layer; every method is safe when disabled."""

    def __init__(self, store: Store, settings: Callable[[], EmbeddingSettings]) -> None:
        self.store = store
        self._settings = settings
        self._lock = threading.Lock()
        self._cache: dict[tuple, tuple[tuple, list[tuple[str, str, list[float]]]]] = {}
        self.last_error: str = ""

    # ------------------------------------------------------------- plumbing
    def enabled(self) -> bool:
        return bool(self._settings().enabled)

    def _client(self) -> EmbeddingClient:
        return EmbeddingClient(self._settings())

    def probe(self) -> dict:
        if not self.enabled():
            return {"ok": False, "dimension": 0, "error": "语义检索未启用"}
        try:
            vectors = self._client().embed(["连通性测试"])
            return {"ok": bool(vectors and vectors[0]), "dimension": len(vectors[0]) if vectors else 0, "error": ""}
        except EmbeddingError as exc:
            return {"ok": False, "dimension": 0, "error": str(exc)}

    def _embed(self, texts: list[str]) -> list[list[float]]:
        vectors = self._client().embed(texts)
        self.last_error = ""
        return vectors

    # ------------------------------------------------------------- indexing
    def index_text(
        self, ref_id: str, kind: str, text: str, *, brand: str, version: str,
        project: str = "*", pair: str, domain: str | None = None, status: str = "approved",
    ) -> None:
        """Embed and store one knowledge item; silently skipped when disabled."""
        if not self.enabled() or not (text or "").strip():
            return
        try:
            vectors = self._embed([text])
            if vectors and vectors[0]:
                self.store.upsert_vector(
                    ref_id, kind, text, vectors[0],
                    brand=brand, version=version, project=project,
                    pair=pair, domain=domain, status=status,
                )
        except EmbeddingError as exc:
            self.last_error = str(exc)

    def index_term(self, term) -> None:
        text = "；".join(filter(None, [term.source_term, *(term.aliases or [])]))
        self.index_text(
            term.id, KIND_TERM, text,
            brand=term.brand, version=term.version,
            project=getattr(term, "project", "*"),
            pair=f"{term.source_lang}-{term.target_lang}",
            domain=term.domain, status=term.status,
        )

    def index_correction(self, correction) -> None:
        self.index_text(
            correction.id, KIND_CORRECTION, correction.source_span,
            brand=correction.brand, version=correction.version,
            project=getattr(correction, "project", "*"),
            pair=f"{correction.source_lang}-{correction.target_lang}",
            domain=correction.domain, status=correction.status,
        )

    def index_history(self, entry) -> None:
        self.index_text(
            entry.id, KIND_HISTORY, entry.source_text,
            brand=entry.brand, version=entry.version,
            project=getattr(entry, "project", "*"),
            pair=f"{entry.source_lang}-{entry.target_lang}", status="approved",
        )

    def remove(self, ref_id: str) -> None:
        self.store.delete_vector(ref_id)

    def rebuild(self) -> dict:
        """Re-embed every approved term, correction and history entry."""
        if not self.enabled():
            return {"ok": False, "error": "语义检索未启用", "terms": 0, "corrections": 0, "history": 0}
        client = self._client()
        counts = {"terms": 0, "corrections": 0, "history": 0, "ok": True, "error": ""}
        try:
            for kind, counter, items, text_of, scope_of in (
                (KIND_TERM, "terms",
                 self.store.list_terms(status="approved"),
                 lambda t: "；".join(filter(None, [t.source_term, *(t.aliases or [])])),
                 lambda t: (t.brand, t.version, getattr(t, "project", "*"),
                            f"{t.source_lang}-{t.target_lang}", t.domain)),
                (KIND_CORRECTION, "corrections",
                 self.store.list_corrections(status="approved"),
                 lambda c: c.source_span,
                 lambda c: (c.brand, c.version, getattr(c, "project", "*"),
                            f"{c.source_lang}-{c.target_lang}", c.domain)),
                (KIND_HISTORY, "history",
                 self.store.list_history(limit=100000),
                 lambda h: h.source_text,
                 lambda h: (h.brand, h.version, getattr(h, "project", "*"),
                            f"{h.source_lang}-{h.target_lang}", h.domain)),
            ):
                pending = [(item, text_of(item)) for item in items if (text_of(item) or "").strip()]
                batch = max(1, self._settings().batch_size)
                for start in range(0, len(pending), batch):
                    group = pending[start : start + batch]
                    vectors = client.embed([text for _, text in group])
                    for (item, text), vector in zip(group, vectors):
                        if not vector:
                            continue
                        brand, version, project, pair, domain = scope_of(item)
                        self.store.upsert_vector(
                            item.id, kind, text, vector,
                            brand=brand, version=version, project=project,
                            pair=pair, domain=domain,
                        )
                        counts[counter] += 1
        except EmbeddingError as exc:
            counts["ok"] = False
            counts["error"] = str(exc)
        self._cache.clear()
        return counts

    # -------------------------------------------------------------- querying
    def _scope_vectors(
        self, kind: str, brand: str, version: str, pair: str, project: str = "*"
    ) -> list[tuple[str, str, list[float]]]:
        stamp = self.store.vector_stamp(kind, brand, version, pair, project)
        if stamp[0] == 0:
            return []
        key = (kind, brand, version, project, pair)
        cached = self._cache.get(key)
        if cached and cached[0] == stamp:
            return cached[1]
        rows = self.store.list_vectors(kind, brand, version, pair, project=project)
        self._cache[key] = (stamp, rows)
        return rows

    def search(
        self, kind: str, brand: str, version: str, pair: str, query: str,
        *, top_k: int, min_score: float, project: str = "*",
    ) -> list[tuple[str, float]]:
        """Top (ref_id, score) semantic hits; empty list when embeddings are off."""
        if not self.enabled() or not (query or "").strip():
            return []
        rows = self._scope_vectors(kind, brand, version, pair, project)
        if not rows:
            return []
        try:
            query_vectors = self._embed([query])
        except EmbeddingError as exc:
            self.last_error = str(exc)
            return []
        if not query_vectors or not query_vectors[0]:
            return []
        qv = query_vectors[0]
        scored = [
            (ref_id, cosine(qv, vector))
            for ref_id, _text, vector in rows
            if cosine(qv, vector) >= min_score
        ]
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]

    def lexical_similar(
        self, query: str, candidates: list[tuple[str, str]], *, top_k: int, min_score: float = 0.25
    ) -> list[tuple[str, float]]:
        """Fallback recall with character n-grams (no embedding needed)."""
        scored = [
            (ref_id, ngram_similarity(query, text))
            for ref_id, text in candidates
            if ngram_similarity(query, text) >= min_score
        ]
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]


def term_search_text(text: str) -> str:
    return normalize(text)
