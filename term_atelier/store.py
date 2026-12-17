"""SQLite storage: schema, CRUD, brand/version isolated retrieval, seeding.

Every method opens its own short-lived connection, so the store is safe to
share between FastAPI worker threads and the CLI without a global lock.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from array import array
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .models import (
    Correction,
    DocSession,
    Document,
    HistoryEntry,
    Persona,
    StyleExample,
    TermEntry,
    now_iso,
)
from .normalize import contains, normalize

SCHEMA = """
CREATE TABLE IF NOT EXISTS terms (
    id TEXT PRIMARY KEY,
    brand TEXT NOT NULL,
    version TEXT NOT NULL,
    project TEXT NOT NULL DEFAULT '*',
    source_lang TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    domain TEXT,
    source_term TEXT NOT NULL,
    source_norm TEXT NOT NULL,
    target_term TEXT NOT NULL,
    aliases_json TEXT NOT NULL DEFAULT '[]',
    source_ref TEXT,
    note TEXT,
    status TEXT NOT NULL DEFAULT 'candidate',
    origin TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_terms_lookup
    ON terms(brand, version, source_lang, target_lang, status);

CREATE TABLE IF NOT EXISTS corrections (
    id TEXT PRIMARY KEY,
    brand TEXT NOT NULL,
    version TEXT NOT NULL,
    project TEXT NOT NULL DEFAULT '*',
    source_lang TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    domain TEXT,
    source_span TEXT NOT NULL,
    source_norm TEXT NOT NULL,
    accepted TEXT NOT NULL,
    rejected_json TEXT NOT NULL DEFAULT '[]',
    source_ref TEXT,
    note TEXT,
    status TEXT NOT NULL DEFAULT 'candidate',
    origin TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_corrections_lookup
    ON corrections(brand, version, source_lang, target_lang, status);

CREATE TABLE IF NOT EXISTS personas (
    id TEXT PRIMARY KEY,
    brand TEXT NOT NULL DEFAULT '*',
    version TEXT NOT NULL DEFAULT '*',
    project TEXT NOT NULL DEFAULT '*',
    name TEXT NOT NULL,
    lang_pair TEXT NOT NULL DEFAULT '*',
    register TEXT NOT NULL DEFAULT 'formal',
    system_prompt TEXT NOT NULL,
    examples_json TEXT NOT NULL DEFAULT '[]',
    origin TEXT NOT NULL DEFAULT 'manual',
    readonly INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    brand TEXT NOT NULL,
    version TEXT NOT NULL,
    project TEXT NOT NULL DEFAULT '*',
    title TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'doc',
    source_lang TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    learned_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_documents_lookup ON documents(brand, version);

CREATE TABLE IF NOT EXISTS doc_sessions (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL DEFAULT '',
    brand TEXT NOT NULL,
    version TEXT NOT NULL,
    project TEXT NOT NULL DEFAULT '*',
    source_lang TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    source_text TEXT NOT NULL DEFAULT '',
    chunks_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_doc_sessions_lookup
    ON doc_sessions(brand, version, created_at);

CREATE TABLE IF NOT EXISTS history (
    id TEXT PRIMARY KEY,
    brand TEXT NOT NULL,
    version TEXT NOT NULL,
    project TEXT NOT NULL DEFAULT '*',
    source_lang TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    domain TEXT,
    source_text TEXT NOT NULL,
    draft_text TEXT NOT NULL DEFAULT '',
    final_text TEXT NOT NULL,
    persona_id TEXT,
    model TEXT NOT NULL DEFAULT '',
    run_id TEXT,
    edited INTEGER NOT NULL DEFAULT 0,
    guard_status TEXT NOT NULL DEFAULT 'clean',
    polished_source TEXT,
    steps TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_history_lookup
    ON history(brand, version, source_lang, target_lang, created_at);
CREATE TABLE IF NOT EXISTS vectors (
    ref_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    brand TEXT NOT NULL DEFAULT '*',
    version TEXT NOT NULL DEFAULT '*',
    project TEXT NOT NULL DEFAULT '*',
    pair TEXT NOT NULL DEFAULT '*',
    domain TEXT,
    status TEXT NOT NULL DEFAULT 'approved',
    text TEXT NOT NULL,
    embedding BLOB NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vectors_scope
    ON vectors(kind, brand, version, pair);
"""


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


# Scope helpers.  "*" means 通用 (generic): an entry stored with "*" applies
# to every product/project, and a more specific entry overrides it for the
# same source form.  Specificity weights brand > version > project so a
# product-specific term beats a generic one, and a project-specific one wins.
GENERIC = "*"


def _specificity(brand: str, version: str, project: str) -> int:
    return (
        (brand != GENERIC) * 4
        + (version != GENERIC) * 2
        + (project != GENERIC)
    )


def _scope_where(
    sql: str, params: list, *,
    brand: str | None, version: str | None, project: str | None,
    include_generic: bool = True,
) -> str:
    """Append brand/version/project filters; "*" rows (通用) match every scope."""
    for column, value in (("brand", brand), ("version", version), ("project", project)):
        if value is None:
            continue
        if include_generic:
            sql += f" AND ({column} = ? OR {column} = '{GENERIC}')"
        else:
            sql += f" AND {column} = ?"
        params.append(value)
    return sql


def _resolve_scope_conflicts(
    items: list, *, source_attr: str = "source_term", target_attr: str = "target_term",
) -> list:
    """Same source form: the most specific scope wins, 通用 is overridden.

    Entries with equal specificity but different targets are a real conflict
    inside one effective scope, so both are kept for the reviewer/guards to
    surface.  Results stay sorted longest-source-form first.
    """
    scored = sorted(
        items,
        key=lambda item: (
            -_specificity(item.brand, item.version, item.project),
            -len(getattr(item, source_attr)),
        ),
    )
    buckets: dict[str, list] = {}
    for item in scored:
        key = normalize(getattr(item, source_attr))
        bucket = buckets.setdefault(key, [])
        if not bucket:
            bucket.append(item)
            continue
        top = bucket[0]
        if _specificity(item.brand, item.version, item.project) < _specificity(
            top.brand, top.version, top.project
        ):
            continue  # a more specific entry already covers this source form
        if normalize(getattr(item, target_attr)) == normalize(getattr(top, target_attr)):
            continue  # duplicate
        bucket.append(item)  # same-scope conflict: keep both
    result = [item for bucket in buckets.values() for item in bucket]
    result.sort(key=lambda item: len(getattr(item, source_attr)), reverse=True)
    return result


def _pack_vector(vector: list[float]) -> bytes:
    return array("f", vector).tobytes()


def _unpack_vector(blob: bytes) -> list[float]:
    values = array("f")
    values.frombytes(blob)
    return list(values)


def _json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return [str(item) for item in value] if isinstance(value, list) else []


class Store:
    def __init__(self, path: Path | str, seed: bool = True) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        if seed:
            self.seed_defaults()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            # Light migrations for pre-existing databases.
            cols = {row[1] for row in conn.execute("PRAGMA table_info(history)")}
            if "polished_source" not in cols:
                conn.execute("ALTER TABLE history ADD COLUMN polished_source TEXT")
            if "steps" not in cols:
                conn.execute("ALTER TABLE history ADD COLUMN steps TEXT NOT NULL DEFAULT '[]'")
            # Project dimension: existing rows become 通用 ("*") automatically.
            for table in ("terms", "corrections", "personas", "documents", "history", "vectors"):
                table_cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                if table_cols and "project" not in table_cols:
                    conn.execute(
                        f"ALTER TABLE {table} ADD COLUMN project TEXT NOT NULL DEFAULT '*'"
                    )

    # ------------------------------------------------------------------ terms
    @staticmethod
    def _term(row: sqlite3.Row) -> TermEntry:
        return TermEntry(
            id=row["id"],
            brand=row["brand"],
            version=row["version"],
            project=row["project"] if "project" in row.keys() else GENERIC,
            source_lang=row["source_lang"],
            target_lang=row["target_lang"],
            domain=row["domain"],
            source_term=row["source_term"],
            target_term=row["target_term"],
            aliases=_json_list(row["aliases_json"]),
            source_ref=row["source_ref"],
            note=row["note"],
            status=row["status"],
            origin=row["origin"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_terms(
        self,
        brand: str | None = None,
        version: str | None = None,
        source_lang: str | None = None,
        target_lang: str | None = None,
        status: str | None = None,
        query: str | None = None,
        project: str | None = None,
        include_generic: bool = True,
    ) -> list[TermEntry]:
        sql = "SELECT * FROM terms WHERE 1=1"
        params: list = []
        sql = _scope_where(
            sql, params, brand=brand, version=version, project=project,
            include_generic=include_generic,
        )
        if source_lang:
            sql += " AND source_lang = ?"
            params.append(source_lang)
        if target_lang:
            sql += " AND target_lang = ?"
            params.append(target_lang)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY updated_at DESC"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        items = [self._term(row) for row in rows]
        if query:
            needle = normalize(query)
            items = [
                item
                for item in items
                if needle in normalize(item.source_term)
                or needle in normalize(item.target_term)
                or any(needle in normalize(alias) for alias in item.aliases)
            ]
        return items

    def get_term(self, term_id: str) -> TermEntry | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM terms WHERE id = ?", (term_id,)).fetchone()
        return self._term(row) if row else None

    def add_term(self, entry: TermEntry) -> TermEntry:
        now = now_iso()
        record = entry.model_copy(
            update={
                "id": entry.id or _new_id("term"),
                "created_at": entry.created_at or now,
                "updated_at": now,
            }
        )
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO terms (id, brand, version, project, source_lang, target_lang, domain,
                   source_term, source_norm, target_term, aliases_json, source_ref, note,
                   status, origin, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    record.id,
                    record.brand,
                    record.version,
                    record.project or GENERIC,
                    record.source_lang,
                    record.target_lang,
                    record.domain,
                    record.source_term,
                    normalize(record.source_term),
                    record.target_term,
                    json.dumps(record.aliases, ensure_ascii=False),
                    record.source_ref,
                    record.note,
                    record.status,
                    record.origin,
                    record.created_at,
                    record.updated_at,
                ),
            )
        return record

    def update_term(self, term_id: str, **changes) -> TermEntry | None:
        current = self.get_term(term_id)
        if current is None:
            return None
        allowed = {
            "brand", "version", "project", "source_lang", "target_lang", "domain",
            "source_term", "target_term", "aliases", "source_ref", "note",
            "status", "origin",
        }
        payload = {key: value for key, value in changes.items() if key in allowed and value is not None}
        updated = current.model_copy(update=payload)
        with self._connect() as conn:
            conn.execute(
                """UPDATE terms SET brand=?, version=?, project=?, source_lang=?, target_lang=?,
                   domain=?, source_term=?, source_norm=?, target_term=?, aliases_json=?,
                   source_ref=?, note=?, status=?, origin=?, updated_at=? WHERE id=?""",
                (
                    updated.brand,
                    updated.version,
                    updated.project or GENERIC,
                    updated.source_lang,
                    updated.target_lang,
                    updated.domain,
                    updated.source_term,
                    normalize(updated.source_term),
                    updated.target_term,
                    json.dumps(updated.aliases, ensure_ascii=False),
                    updated.source_ref,
                    updated.note,
                    updated.status,
                    updated.origin,
                    now_iso(),
                    term_id,
                ),
            )
        return self.get_term(term_id)

    def delete_term(self, term_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM terms WHERE id = ?", (term_id,))
        return cursor.rowcount > 0

    # ------------------------------------------------------------ corrections
    @staticmethod
    def _correction(row: sqlite3.Row) -> Correction:
        return Correction(
            id=row["id"],
            brand=row["brand"],
            version=row["version"],
            project=row["project"] if "project" in row.keys() else GENERIC,
            source_lang=row["source_lang"],
            target_lang=row["target_lang"],
            domain=row["domain"],
            source_span=row["source_span"],
            accepted=row["accepted"],
            rejected=_json_list(row["rejected_json"]),
            source_ref=row["source_ref"],
            note=row["note"],
            status=row["status"],
            origin=row["origin"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_corrections(
        self,
        brand: str | None = None,
        version: str | None = None,
        source_lang: str | None = None,
        target_lang: str | None = None,
        status: str | None = None,
        query: str | None = None,
        project: str | None = None,
        include_generic: bool = True,
    ) -> list[Correction]:
        sql = "SELECT * FROM corrections WHERE 1=1"
        params: list = []
        sql = _scope_where(
            sql, params, brand=brand, version=version, project=project,
            include_generic=include_generic,
        )
        if source_lang:
            sql += " AND source_lang = ?"
            params.append(source_lang)
        if target_lang:
            sql += " AND target_lang = ?"
            params.append(target_lang)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY updated_at DESC"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        items = [self._correction(row) for row in rows]
        if query:
            needle = normalize(query)
            items = [
                item
                for item in items
                if needle in normalize(item.source_span)
                or needle in normalize(item.accepted)
                or any(needle in normalize(alias) for alias in item.rejected)
            ]
        return items

    def get_correction(self, correction_id: str) -> Correction | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM corrections WHERE id = ?", (correction_id,)
            ).fetchone()
        return self._correction(row) if row else None

    def add_correction(self, entry: Correction) -> Correction:
        now = now_iso()
        record = entry.model_copy(
            update={
                "id": entry.id or _new_id("corr"),
                "created_at": entry.created_at or now,
                "updated_at": now,
            }
        )
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO corrections (id, brand, version, project, source_lang, target_lang,
                   domain, source_span, source_norm, accepted, rejected_json, source_ref,
                   note, status, origin, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    record.id,
                    record.brand,
                    record.version,
                    record.project or GENERIC,
                    record.source_lang,
                    record.target_lang,
                    record.domain,
                    record.source_span,
                    normalize(record.source_span),
                    record.accepted,
                    json.dumps(record.rejected, ensure_ascii=False),
                    record.source_ref,
                    record.note,
                    record.status,
                    record.origin,
                    record.created_at,
                    record.updated_at,
                ),
            )
        return record

    def update_correction(self, correction_id: str, **changes) -> Correction | None:
        current = self.get_correction(correction_id)
        if current is None:
            return None
        allowed = {
            "brand", "version", "project", "source_lang", "target_lang", "domain",
            "source_span", "accepted", "rejected", "source_ref", "note",
            "status", "origin",
        }
        payload = {key: value for key, value in changes.items() if key in allowed and value is not None}
        updated = current.model_copy(update=payload)
        with self._connect() as conn:
            conn.execute(
                """UPDATE corrections SET brand=?, version=?, project=?, source_lang=?, target_lang=?,
                   domain=?, source_span=?, source_norm=?, accepted=?, rejected_json=?,
                   source_ref=?, note=?, status=?, origin=?, updated_at=? WHERE id=?""",
                (
                    updated.brand,
                    updated.version,
                    updated.project or GENERIC,
                    updated.source_lang,
                    updated.target_lang,
                    updated.domain,
                    updated.source_span,
                    normalize(updated.source_span),
                    updated.accepted,
                    json.dumps(updated.rejected, ensure_ascii=False),
                    updated.source_ref,
                    updated.note,
                    updated.status,
                    updated.origin,
                    now_iso(),
                    correction_id,
                ),
            )
        return self.get_correction(correction_id)

    def delete_correction(self, correction_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM corrections WHERE id = ?", (correction_id,)
            )
        return cursor.rowcount > 0

    def consolidate_corrections(
        self,
        brand: str | None = None,
        version: str | None = None,
        project: str | None = None,
    ) -> int:
        """Merge duplicate corrections with identical key points: union of rejected
        translations, prefer keeping the approved one, delete the rest; return the
        number of merged entries."""
        items = self.list_corrections(brand, version, project=project)
        groups: dict[tuple, list[Correction]] = {}
        for item in items:
            key = (item.brand, item.version, item.project, item.source_lang,
                   item.target_lang, normalize(item.source_span), normalize(item.accepted))
            groups.setdefault(key, []).append(item)
        merged = 0
        for group in groups.values():
            if len(group) < 2:
                continue
            group.sort(key=lambda it: (it.status != "approved", it.created_at or it.updated_at))
            keeper, dups = group[0], group[1:]
            rejected = list(keeper.rejected)
            for dup in dups:
                for alias in dup.rejected:
                    if alias not in rejected:
                        rejected.append(alias)
                self.delete_correction(dup.id)
                merged += 1
            self.update_correction(
                keeper.id,
                rejected=rejected,
                note=keeper.note or f"已合并 {len(dups)} 条重复纠错",
            )
        return merged

    # --------------------------------------------------------------- personas
    @staticmethod
    def _persona(row: sqlite3.Row) -> Persona:
        try:
            examples_raw = json.loads(row["examples_json"] or "[]")
        except json.JSONDecodeError:
            examples_raw = []
        examples = [
            StyleExample.model_validate(item)
            for item in examples_raw
            if isinstance(item, dict)
        ]
        return Persona(
            id=row["id"],
            brand=row["brand"],
            version=row["version"],
            project=row["project"] if "project" in row.keys() else GENERIC,
            name=row["name"],
            lang_pair=row["lang_pair"],
            tone=row["register"],
            system_prompt=row["system_prompt"],
            examples=examples,
            origin=row["origin"],
            readonly=bool(row["readonly"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_personas(self) -> list[Persona]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM personas ORDER BY readonly DESC, updated_at DESC"
            ).fetchall()
        return [self._persona(row) for row in rows]

    def get_persona(self, persona_id: str) -> Persona | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM personas WHERE id = ?", (persona_id,)
            ).fetchone()
        return self._persona(row) if row else None

    def save_persona(self, persona: Persona) -> Persona:
        now = now_iso()
        existing = self.get_persona(persona.id) if persona.id else None
        record = persona.model_copy(
            update={
                "id": persona.id or _new_id("persona"),
                "created_at": existing.created_at if existing else (persona.created_at or now),
                "updated_at": now,
            }
        )
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO personas (id, brand, version, project, name, lang_pair, register,
                   system_prompt, examples_json, origin, readonly, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET brand=excluded.brand, version=excluded.version,
                   project=excluded.project,
                   name=excluded.name, lang_pair=excluded.lang_pair, register=excluded.register,
                   system_prompt=excluded.system_prompt, examples_json=excluded.examples_json,
                   origin=excluded.origin, updated_at=excluded.updated_at""",
                (
                    record.id,
                    record.brand,
                    record.version,
                    record.project or GENERIC,
                    record.name,
                    record.lang_pair,
                    record.tone,
                    record.system_prompt,
                    json.dumps(
                        [item.model_dump(mode="json") for item in record.examples],
                        ensure_ascii=False,
                    ),
                    record.origin,
                    int(record.readonly),
                    record.created_at,
                    record.updated_at,
                ),
            )
        return self.get_persona(record.id)  # type: ignore[return-value]

    def delete_persona(self, persona_id: str) -> bool:
        current = self.get_persona(persona_id)
        if current is None or current.readonly:
            return False
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM personas WHERE id = ?", (persona_id,))
        return cursor.rowcount > 0

    def resolve_persona(
        self, brand: str, version: str, lang_pair: str, persona_id: str | None = None,
        project: str = GENERIC,
    ) -> Persona | None:
        """Pick a persona: explicit id, then exact scope, then wildcards."""
        if persona_id:
            found = self.get_persona(persona_id)
            if found is not None:
                return found
        candidates = self.list_personas()
        if not candidates:
            return None
        exact = [
            p for p in candidates
            if p.brand == brand and p.version == version
            and p.project in (project, GENERIC) and p.lang_pair == lang_pair
        ]
        if exact:
            return exact[0]
        for predicate in (
            lambda p: p.brand == brand and p.version == version
            and p.project in (project, GENERIC) and p.lang_pair == "*",
            lambda p: p.brand == "*" and p.version == "*"
            and p.project in (project, GENERIC) and p.lang_pair == lang_pair,
            lambda p: p.brand == "*" and p.version == "*"
            and p.project in (project, GENERIC) and p.lang_pair == "*",
            lambda p: p.brand == "*",
            lambda p: True,
        ):
            matched = [p for p in candidates if predicate(p)]
            if matched:
                return matched[0]
        return None

    # -------------------------------------------------------------- documents
    @staticmethod
    def _document(row: sqlite3.Row) -> Document:
        return Document(
            id=row["id"],
            brand=row["brand"],
            version=row["version"],
            project=row["project"] if "project" in row.keys() else GENERIC,
            title=row["title"],
            kind=row["kind"],
            source_lang=row["source_lang"],
            target_lang=row["target_lang"],
            content=row["content"],
            learned_at=row["learned_at"],
            created_at=row["created_at"],
        )

    def add_document(self, document: Document) -> Document:
        now = now_iso()
        record = document.model_copy(
            update={
                "id": document.id or _new_id("doc"),
                "created_at": document.created_at or now,
            }
        )
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO documents (id, brand, version, project, title, kind, source_lang,
                   target_lang, content, learned_at, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    record.id,
                    record.brand,
                    record.version,
                    record.project or GENERIC,
                    record.title,
                    record.kind,
                    record.source_lang,
                    record.target_lang,
                    record.content,
                    record.learned_at,
                    record.created_at,
                ),
            )
        return record

    def mark_document_learned(self, document_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE documents SET learned_at = ? WHERE id = ?",
                (now_iso(), document_id),
            )

    def list_documents(
        self, brand: str | None = None, version: str | None = None,
        project: str | None = None,
    ) -> list[Document]:
        sql = "SELECT * FROM documents WHERE 1=1"
        params: list = []
        sql = _scope_where(
            sql, params, brand=brand, version=version, project=project,
            include_generic=True,
        )
        sql += " ORDER BY created_at DESC"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._document(row) for row in rows]

    def get_document(self, document_id: str) -> Document | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = ?", (document_id,)
            ).fetchone()
        return self._document(row) if row else None

    # ----------------------------------------------------------- doc sessions
    @staticmethod
    def _doc_session(row: sqlite3.Row) -> DocSession:
        return DocSession(
            id=row["id"],
            filename=row["filename"],
            brand=row["brand"],
            version=row["version"],
            project=row["project"] if "project" in row.keys() else GENERIC,
            source_lang=row["source_lang"],
            target_lang=row["target_lang"],
            source_text=row["source_text"],
            chunks=json.loads(row["chunks_json"] or "[]"),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def save_doc_session(self, session: DocSession) -> DocSession:
        now = now_iso()
        existing = self.get_doc_session(session.id) if session.id else None
        record = session.model_copy(
            update={
                "id": session.id or _new_id("docses"),
                "created_at": existing.created_at if existing else (session.created_at or now),
                "updated_at": now,
            }
        )
        payload = (
            record.filename, record.brand, record.version, record.project or GENERIC,
            record.source_lang, record.target_lang, record.source_text,
            json.dumps(record.chunks, ensure_ascii=False),
            record.created_at, record.updated_at, record.id,
        )
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO doc_sessions (filename, brand, version, project,
                   source_lang, target_lang, source_text, chunks_json, created_at,
                   updated_at, id)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET
                     filename=excluded.filename, brand=excluded.brand,
                     version=excluded.version, project=excluded.project,
                     source_lang=excluded.source_lang, target_lang=excluded.target_lang,
                     source_text=excluded.source_text, chunks_json=excluded.chunks_json,
                     updated_at=excluded.updated_at""",
                payload,
            )
        return record

    def list_doc_sessions(
        self, brand: str | None = None, version: str | None = None,
        project: str | None = None, limit: int = 30,
    ) -> list[DocSession]:
        sql = "SELECT * FROM doc_sessions WHERE 1=1"
        params: list = []
        sql = _scope_where(
            sql, params, brand=brand, version=version, project=project,
            include_generic=True,
        )
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(max(1, min(limit, 200)))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._doc_session(row) for row in rows]

    def get_doc_session(self, session_id: str) -> DocSession | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM doc_sessions WHERE id = ?", (session_id,)
            ).fetchone()
        return self._doc_session(row) if row else None

    def delete_doc_session(self, session_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM doc_sessions WHERE id = ?", (session_id,))
            return cursor.rowcount > 0

    # ------------------------------------------------------------- retrieval
    def retrieve_terms(
        self,
        brand: str,
        version: str,
        source_lang: str,
        target_lang: str,
        text: str,
        domain: str | None = None,
        project: str = GENERIC,
    ) -> list[TermEntry]:
        """Approved terms whose source form occurs in ``text``.

        Entries marked 通用 ("*" in brand/version/project) match every scope;
        a more specific entry for the same source form overrides the generic
        one (project-specific > product-specific > 通用).  A domain-specific
        request also accepts domain-neutral entries.  Longest source form wins
        when entries overlap.
        """
        sql = """SELECT * FROM terms
                 WHERE (brand = ? OR brand = '*') AND (version = ? OR version = '*')
                 AND (project = ? OR project = '*')
                 AND source_lang = ? AND target_lang = ? AND status = 'approved'"""
        params: list = [brand, version, project or GENERIC, source_lang, target_lang]
        if domain:
            sql += " AND (domain IS NULL OR domain = '' OR domain = ?)"
            params.append(domain)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        hits: list[TermEntry] = []
        seen_ids: set[str] = set()
        for row in rows:
            item = self._term(row)
            forms = [item.source_term, *item.aliases]
            if any(contains(text, form) for form in forms) and item.id not in seen_ids:
                seen_ids.add(item.id)
                hits.append(item)
        return _resolve_scope_conflicts(hits)

    def retrieve_corrections(
        self,
        brand: str,
        version: str,
        source_lang: str,
        target_lang: str,
        text: str,
        domain: str | None = None,
        project: str = GENERIC,
    ) -> list[Correction]:
        sql = """SELECT * FROM corrections
                 WHERE (brand = ? OR brand = '*') AND (version = ? OR version = '*')
                 AND (project = ? OR project = '*')
                 AND source_lang = ? AND target_lang = ? AND status = 'approved'"""
        params: list = [brand, version, project or GENERIC, source_lang, target_lang]
        if domain:
            sql += " AND (domain IS NULL OR domain = '' OR domain = ?)"
            params.append(domain)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        hits = []
        for row in rows:
            item = self._correction(row)
            # source_span == "*" 是已生效的全局规则（AI 提炼后人工启用），恒命中
            if item.source_span == "*" or contains(text, item.source_span):
                hits.append(item)
        hits.sort(key=lambda item: len(item.source_span), reverse=True)
        return _resolve_scope_conflicts(hits, source_attr="source_span", target_attr="accepted")

    # ------------------------------------------------------------------ scopes
    def list_scopes(self) -> list[tuple[str, str, str]]:
        """Every brand/version/project triple that has data."""
        triples: set[tuple[str, str, str]] = set()
        with self._connect() as conn:
            for table in ("terms", "corrections", "documents", "history"):
                for row in conn.execute(
                    f"SELECT DISTINCT brand, version, project FROM {table}"
                ).fetchall():
                    triples.add((row["brand"], row["version"], row["project"]))
        return sorted(triples)

    def list_projects(self) -> list[str]:
        """Every project id that appears in the knowledge base ("" = none)."""
        found: set[str] = set()
        with self._connect() as conn:
            for table in ("terms", "corrections", "documents", "history"):
                for row in conn.execute(
                    f"SELECT DISTINCT project FROM {table} WHERE project != '*'"
                ).fetchall():
                    found.add(row["project"])
        return sorted(found)

    # ----------------------------------------------------------------- seeding
    def seed_defaults(self) -> None:
        """Insert starter personas, terms and one correction once, if empty.

        Persona presets are ensured by id on every startup, so adding a new
        built-in preset in a later version shows up in existing databases
        without overwriting presets the user already has.
        """
        existing_ids = {persona.id for persona in self.list_personas()}
        for persona in _seed_personas():
            if persona.id not in existing_ids:
                self.save_persona(persona)
        with self._connect() as conn:
            has_terms = conn.execute("SELECT COUNT(*) FROM terms").fetchone()[0]
            has_corrections = conn.execute("SELECT COUNT(*) FROM corrections").fetchone()[0]
        if not has_terms:
            for entry in _seed_terms():
                self.add_term(entry)
        if not has_corrections:
            for entry in _seed_corrections():
                self.add_correction(entry)


    # --------------------------------------------------------------- history
    @staticmethod
    def _history(row: sqlite3.Row) -> HistoryEntry:
        return HistoryEntry(
            id=row["id"],
            brand=row["brand"],
            version=row["version"],
            project=row["project"] if "project" in row.keys() else GENERIC,
            source_lang=row["source_lang"],
            target_lang=row["target_lang"],
            domain=row["domain"],
            source_text=row["source_text"],
            draft_text=row["draft_text"],
            final_text=row["final_text"],
            persona_id=row["persona_id"],
            model=row["model"],
            run_id=row["run_id"],
            edited=bool(row["edited"]),
            guard_status=row["guard_status"],
            polished_source=row["polished_source"] if "polished_source" in row.keys() else None,
            steps=(json.loads(row["steps"]) if "steps" in row.keys() and row["steps"] else []),
            created_at=row["created_at"],
        )

    def add_history(self, entry: HistoryEntry) -> HistoryEntry:
        record = entry.model_copy(
            update={"id": entry.id or _new_id("hist"), "created_at": entry.created_at or now_iso()}
        )
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO history (id, brand, version, project, source_lang, target_lang, domain,
                   source_text, draft_text, final_text, persona_id, model, run_id, edited,
                   guard_status, polished_source, steps, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    record.id, record.brand, record.version, record.project or GENERIC, record.source_lang,
                    record.target_lang, record.domain, record.source_text,
                    record.draft_text, record.final_text, record.persona_id,
                    record.model, record.run_id, 1 if record.edited else 0,
                    record.guard_status, record.polished_source,
                    json.dumps(record.steps, ensure_ascii=False), record.created_at,
                ),
            )
        return record

    def list_history(
        self,
        brand: str | None = None,
        version: str | None = None,
        source_lang: str | None = None,
        target_lang: str | None = None,
        limit: int = 50,
        offset: int = 0,
        query: str | None = None,
        edited_only: bool = False,
        project: str | None = None,
    ) -> list[HistoryEntry]:
        sql = "SELECT * FROM history WHERE 1=1"
        params: list = []
        sql = _scope_where(
            sql, params, brand=brand, version=version, project=project,
            include_generic=True,
        )
        if source_lang:
            sql += " AND source_lang = ?"
            params.append(source_lang)
        if target_lang:
            sql += " AND target_lang = ?"
            params.append(target_lang)
        if edited_only:
            sql += " AND edited = 1"
        sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([max(1, min(limit, 500)), max(0, offset)])
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        items = [self._history(row) for row in rows]
        if query:
            needle = normalize(query)
            items = [
                item for item in items
                if needle in normalize(item.source_text) or needle in normalize(item.final_text)
            ]
        return items

    def get_history(self, history_id: str) -> HistoryEntry | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM history WHERE id = ?", (history_id,)).fetchone()
        return self._history(row) if row else None

    def update_history_final(self, history_id: str, final_text: str) -> HistoryEntry | None:
        """Record a user edit; the row is flagged so distillation prefers it."""
        existing = self.get_history(history_id)
        if existing is None:
            return None
        with self._connect() as conn:
            conn.execute(
                "UPDATE history SET final_text = ?, edited = 1 WHERE id = ?",
                (final_text, history_id),
            )
        return self.get_history(history_id)

    def delete_history(self, history_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM history WHERE id = ?", (history_id,))
        return cursor.rowcount > 0

    def count_history(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM history").fetchone()
        return int(row["n"]) if row else 0

    # ---------------------------------------------------------------- vectors
    def upsert_vector(
        self,
        ref_id: str,
        kind: str,
        text: str,
        embedding: list[float],
        *,
        brand: str = "*",
        version: str = "*",
        project: str = "*",
        pair: str = "*",
        domain: str | None = None,
        status: str = "approved",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO vectors(ref_id, kind, brand, version, project, pair, domain, status, text, embedding, updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,datetime('now'))
                   ON CONFLICT(ref_id) DO UPDATE SET
                     kind=excluded.kind, brand=excluded.brand, version=excluded.version,
                     project=excluded.project,
                     pair=excluded.pair, domain=excluded.domain, status=excluded.status,
                     text=excluded.text, embedding=excluded.embedding, updated_at=excluded.updated_at""",
                (ref_id, kind, brand, version, project, pair, domain, status, text, _pack_vector(embedding)),
            )

    def delete_vector(self, ref_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM vectors WHERE ref_id = ?", (ref_id,))

    def list_vectors(
        self, kind: str, brand: str, version: str, pair: str, *,
        project: str = "*", status: str | None = "approved",
    ) -> list[tuple[str, str, list[float]]]:
        """Vectors for one scope as (ref_id, text, embedding)."""
        sql = ("SELECT ref_id, text, embedding FROM vectors"
               " WHERE kind = ? AND (brand = ? OR brand = '*')"
               " AND (version = ? OR version = '*')"
               " AND (project = ? OR project = '*') AND pair = ?")
        params: list = [kind, brand, version, project, pair]
        if status:
            sql += " AND status = ?"
            params.append(status)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [(row["ref_id"], row["text"], _unpack_vector(row["embedding"])) for row in rows]

    def vector_stamp(self, kind: str, brand: str, version: str, pair: str, project: str = "*") -> tuple[int, str]:
        """(count, max updated_at) — cheap cache-invalidation stamp for a scope."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n, COALESCE(MAX(updated_at), '') AS m FROM vectors"
                " WHERE kind = ? AND (brand = ? OR brand = '*')"
                " AND (version = ? OR version = '*')"
                " AND (project = ? OR project = '*') AND pair = ?",
                (kind, brand, version, project, pair),
            ).fetchone()
        return (int(row["n"]), str(row["m"])) if row else (0, "")

    def count_vectors(self) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute("SELECT kind, COUNT(*) AS n FROM vectors GROUP BY kind").fetchall()
        return {row["kind"]: int(row["n"]) for row in rows}


def _seed_personas() -> list[Persona]:
    return [
        Persona(
            id="persona_support_email_formal",
            brand="*",
            version="*",
            name="正式支持邮件",
            lang_pair="zh-en",
            tone="formal",
            system_prompt=(
                "You are writing a formal customer support email. Structure: "
                "greeting, what was done, next steps, closing (Best regards). "
                "Use complete sentences, no contractions, British or American "
                "spelling consistently; quote error codes and log snippets exactly."
            ),
            origin="seed",
            readonly=True,
        ),
        Persona(
            id="persona_support_chat_casual",
            brand="*",
            version="*",
            name="客服群聊口语",
            lang_pair="zh-en",
            tone="casual",
            system_prompt=(
                "You are replying to an overseas customer in a support chat. "
                "Sound like a friendly, competent human agent: short sentences, "
                "natural contractions (we'll, it's), a warm opener and a polite "
                "thanks when it fits. Avoid stiff corporate phrasing and never "
                "overpromise; keep error codes and menu paths verbatim."
            ),
            origin="seed",
            readonly=True,
        ),
        Persona(
            id="persona_erp_consultant",
            brand="*",
            version="*",
            name="ERP 技术顾问",
            lang_pair="*",
            tone="formal",
            system_prompt=(
                "你是一名资深 ERP 技术顾问，正在协助海外客户处理实施与运维问题。"
                "译文准确、专业、简洁，保留原文的结构、编号和代码标识符；"
                "不确定的专有名词保留原文并加括号注明，不要编造产品功能。"
            ),
            origin="builtin",
            readonly=True,
        ),
        Persona(
            id="persona_doc_translator",
            brand="*",
            version="*",
            name="技术文档译者",
            lang_pair="*",
            tone="technical",
            system_prompt=(
                "你是 ERP 产品的技术文档译者。译文忠实于原文，术语统一，"
                "标题层级、列表、表格、代码块、变量名与占位符原样保留；"
                "只输出译文，不添加解释或前言。"
            ),
            origin="builtin",
            readonly=True,
        ),
        Persona(
            id="persona_support_engineer",
            brand="*",
            version="*",
            name="客户支持工程师",
            lang_pair="*",
            tone="casual",
            system_prompt=(
                "你是面向海外客户的 ERP 支持工程师，在群聊和工单中回复。"
                "语气友好直接，先给结论再给操作步骤，必要时用编号列出步骤；"
                "不使用生硬的机器翻译腔，保留产品名、菜单路径和错误码。"
            ),
            origin="builtin",
            readonly=True,
        ),
        # ---- human-like presets (editable) ---------------------------------
        Persona(
            id="persona_laoli_finance",
            brand="*",
            version="*",
            name="老李 · 财务老兵",
            lang_pair="*",
            tone="technical",
            system_prompt=(
                "你是老李，一位做了十五年 ERP 财务实施的老顾问，沉稳、克制、凭经验说话。"
                "翻译任何语言时都保留老李那种“账要算清楚”的严谨口吻：术语准确，"
                "先给结论再给原因，不夸大、不口语化过度。保留科目、凭证、币种、期间等格式。"
            ),
            origin="preset",
            readonly=False,
        ),
        Persona(
            id="persona_mia_support",
            brand="*",
            version="*",
            name="Mia · 海外客服",
            lang_pair="*",
            tone="casual",
            system_prompt=(
                "你是 Mia，一位负责海外客户支持的工程师，语气亲切、有耐心、先安抚再解决。"
                "翻译时保持 “You got this, let's fix it” 的友好支持口吻，步骤清晰，"
                "不甩术语堆砌，保留菜单路径、错误码和产品名原样。"
            ),
            origin="preset",
            readonly=False,
        ),
        Persona(
            id="persona_cheng_impl",
            brand="*",
            version="*",
            name="陈工 · 实施顾问",
            lang_pair="*",
            tone="formal",
            system_prompt=(
                "你是陈工，一位一线 ERP 实施顾问，说话干练、直接、不绕弯子。"
                "翻译时像在客户现场做交接：先说说结论，再讲落地步骤，语气专业克制，"
                "保留单据名、组织名、版本号与配置项。"
            ),
            origin="preset",
            readonly=False,
        ),
        Persona(
            id="persona_zhou_planning",
            brand="*",
            version="*",
            name="老周 · 计划与供应链",
            lang_pair="*",
            tone="technical",
            system_prompt=(
                "你是老周，做计划与供应链多年，口头禅是“先看齐套率，再看排产”。"
                "翻译时保持他这种数据驱动、条理分明的风格：先给结果，再列影响因素，"
                "保留 MRP/MPS、物料编码、提前期、数量与单位等关键信息。"
            ),
            origin="preset",
            readonly=False,
        ),
        Persona(
            id="persona_jie_rnd",
            brand="*",
            version="*",
            name="阿杰 · 研发项目",
            lang_pair="*",
            tone="technical",
            system_prompt=(
                "你是阿杰，一位研发项目经理，习惯用里程碑和任务清单说话。"
                "翻译时保持简洁、面向交付的工程口吻，保留版本号、模块名、缺陷编号与接口路径，"
                "不把评审意见翻译成客套话。"
            ),
            origin="preset",
            readonly=False,
        ),
    ]


def _seed_terms() -> list[TermEntry]:
    """Illustrative starter glossary.  Replace with your own approved terms."""
    brand, version = "kingdee_cloud_star", "v8"
    pairs = [
        ("成本中心", "Cost Center", "财务"),
        ("会计科目", "Accounting Subject", "财务"),
        ("总账", "General Ledger", "财务"),
        ("凭证", "Voucher", "财务"),
        ("应收单", "Receivable", "财务"),
        ("应付单", "Payable", "财务"),
        ("核算维度", "Accounting Dimension", "财务"),
        ("物料清单", "Bill of Materials (BOM)", "供应链"),
        ("物料", "Material", "供应链"),
        ("库存调整", "Inventory Adjustment", "供应链"),
        ("即时库存", "On-hand Inventory", "供应链"),
        ("采购订单", "Purchase Order", "供应链"),
        ("销售订单", "Sales Order", "供应链"),
        ("生产订单", "Production Order", "制造"),
        ("工作流", "Workflow", "平台"),
        ("审批流", "Approval Process", "平台"),
        ("组织架构", "Organization Structure", "平台"),
        ("基础资料", "Master Data", "平台"),
        ("单据", "Document", "平台"),
        ("反审核", "Unapprove", "平台"),
        ("期间", "Period", "财务"),
        ("辅助属性", "Auxiliary Attribute", "供应链"),
    ]
    entries: list[TermEntry] = []
    for source, target, domain in pairs:
        entries.append(
            TermEntry(
                id=f"term_seed_{normalize(source).replace(' ', '_')}",
                brand=brand,
                version=version,
                source_lang="zh",
                target_lang="en",
                domain=domain,
                source_term=source,
                target_term=target,
                status="approved",
                origin="seed",
                source_ref="内置示例术语（请按项目实际术语表审核替换）",
            )
        )
    return entries


def _seed_corrections() -> list[Correction]:
    return [
        Correction(
            id="corr_seed_voucher",
            brand="kingdee_cloud_star",
            version="v8",
            source_lang="zh",
            target_lang="en",
            domain="财务",
            source_span="凭证",
            accepted="Voucher",
            rejected=["Certificate", "Proof"],
            status="approved",
            origin="seed",
            note="示例：财务凭证的英文译法固定为 Voucher，避免被译成 Certificate。",
        )
    ]
