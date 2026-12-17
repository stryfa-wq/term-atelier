"""Plugin discovery: country/industry term packs as folders with a JSON manifest.

A plugin is ``plugins/<id>/plugin.json`` (metadata + terms + personas + prompt
addendum) and optionally ``hooks.py`` with ``on_prompt(context)``.  Plugins are
pure data by default; a bad plugin never breaks the app.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .models import Persona, StyleExample, TermEntry
from .normalize import normalize, pair_matches


@dataclass
class PluginTerm:
    source_term: str
    target_term: str
    source_lang: str = "zh"
    target_lang: str = "en"
    domain: str | None = None
    note: str | None = None
    aliases: list[str] = field(default_factory=list)


@dataclass
class PluginBanned:
    word: str
    country: str = "*"
    note: str = ""


@dataclass
class Plugin:
    id: str
    name: str
    version: str = "0.1.0"
    description: str = ""
    countries: list[str] = field(default_factory=list)
    brands: list[str] = field(default_factory=lambda: ["*"])
    versions: list[str] = field(default_factory=lambda: ["*"])
    source_langs: list[str] = field(default_factory=lambda: ["*"])
    target_langs: list[str] = field(default_factory=lambda: ["*"])
    prompt: str = ""
    terms: list[PluginTerm] = field(default_factory=list)
    personas: list[Persona] = field(default_factory=list)
    # ids of locally-maintained personas this plugin bundles (references, not
    # copies: the personas stay editable in the persona library).
    persona_refs: list[str] = field(default_factory=list)
    banned: list[PluginBanned] = field(default_factory=list)
    path: str = ""
    error: str | None = None
    hook: Callable[[dict[str, Any]], Any] | None = None

    def matches(self, *, brand: str, version: str, source_lang: str, target_lang: str) -> bool:
        return (
            ("*" in self.brands or brand in self.brands)
            and ("*" in self.versions or version in self.versions)
            and ("*" in self.source_langs or source_lang in self.source_langs)
            and ("*" in self.target_langs or target_lang in self.target_langs)
        )

    def term_entries(self, *, brand: str, version: str, source_lang: str, target_lang: str) -> list[TermEntry]:
        entries: list[TermEntry] = []
        for item in self.terms:
            if not ("*" in self.source_langs or source_lang in self.source_langs):
                continue
            if not ("*" in self.target_langs or target_lang in self.target_langs):
                continue
            entries.append(
                TermEntry(
                    id=f"plugin:{self.id}:{normalize(item.source_term)}",
                    brand=brand,
                    version=version,
                    source_lang=source_lang,
                    target_lang=target_lang,
                    domain=item.domain,
                    source_term=item.source_term,
                    target_term=item.target_term,
                    aliases=list(item.aliases),
                    source_ref=f"plugin:{self.id}",
                    note=item.note,
                    status="approved",
                    origin=f"plugin:{self.id}",
                )
            )
        return entries

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "countries": self.countries,
            "brands": self.brands,
            "versions": self.versions,
            "source_langs": self.source_langs,
            "target_langs": self.target_langs,
            "prompt": self.prompt,
            "term_count": len(self.terms),
            "persona_count": len(self.personas),
            "has_hook": self.hook is not None,
            "path": self.path,
            "error": self.error,
        }

    def detail(self) -> dict[str, Any]:
        """Full editable representation shown by the marketplace detail view."""
        return {
            **self.to_public_dict(),
            "terms": [
                {
                    "source_term": t.source_term,
                    "target_term": t.target_term,
                    "source_lang": t.source_lang,
                    "target_lang": t.target_lang,
                    "domain": t.domain,
                    "aliases": t.aliases,
                    "note": t.note,
                }
                for t in self.terms
            ],
            "persona_refs": list(self.persona_refs),
            "banned": [
                {"word": b.word, "country": b.country, "note": b.note} for b in self.banned
            ],
            "personas": [
                {
                    "name": p.name,
                    "brand": p.brand,
                    "version": p.version,
                    "lang_pair": p.lang_pair,
                    "register": p.tone,
                    "system_prompt": p.system_prompt,
                    "examples": [e.model_dump(mode="json") for e in p.examples],
                }
                for p in self.personas
            ],
        }


def _str_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return []


def _load_plugin(manifest_path: Path) -> Plugin:
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("plugin.json 顶层必须是对象")
    plugin_id = str(raw.get("id") or manifest_path.parent.name)
    name = str(raw.get("name") or plugin_id)
    terms: list[PluginTerm] = []
    for item in raw.get("terms") or []:
        if not isinstance(item, dict):
            continue
        source = str(item.get("source_term") or "").strip()
        target = str(item.get("target_term") or "").strip()
        if not source or not target:
            continue
        terms.append(
            PluginTerm(
                source_term=source,
                target_term=target,
                source_lang=str(item.get("source_lang") or "zh"),
                target_lang=str(item.get("target_lang") or "en"),
                domain=item.get("domain"),
                note=item.get("note"),
                aliases=_str_list(item.get("aliases")),
            )
        )
    personas: list[Persona] = []
    for item in raw.get("personas") or []:
        if not isinstance(item, dict):
            continue
        try:
            examples = [
                StyleExample.model_validate(example)
                for example in item.get("examples") or []
                if isinstance(example, dict)
            ]
            personas.append(
                Persona(
                    id=f"plugin:{plugin_id}:{normalize(str(item.get('name') or ''))}",
                    brand=str(item.get("brand") or "*"),
                    version=str(item.get("version") or "*"),
                    name=str(item.get("name") or f"{name} 人设"),
                    lang_pair=str(item.get("lang_pair") or "*"),
                    tone=item.get("register") or "formal",
                    system_prompt=str(item.get("system_prompt") or ""),
                    examples=examples,
                    origin=f"plugin:{plugin_id}",
                    readonly=True,
                )
            )
        except Exception:
            continue
    plugin = Plugin(
        id=plugin_id,
        name=name,
        version=str(raw.get("version") or "0.1.0"),
        description=str(raw.get("description") or ""),
        countries=_str_list(raw.get("countries")),
        brands=_str_list(raw.get("brands")) or ["*"],
        versions=_str_list(raw.get("versions")) or ["*"],
        source_langs=_str_list(raw.get("source_langs")) or ["*"],
        target_langs=_str_list(raw.get("target_langs")) or ["*"],
        prompt=str(raw.get("prompt") or ""),
        terms=terms,
        personas=personas,
        persona_refs=_str_list(raw.get("persona_refs")),
        banned=[
            PluginBanned(
                word=str(item.get("word") or "").strip(),
                country=str(item.get("country") or "*").strip().upper() or "*",
                note=str(item.get("note") or ""),
            )
            for item in (raw.get("banned") or [])
            if isinstance(item, dict) and str(item.get("word") or "").strip()
        ],
        path=str(manifest_path.parent),
    )
    hooks_path = manifest_path.parent / "hooks.py"
    if hooks_path.exists():
        try:
            spec = importlib.util.spec_from_file_location(
                f"term_atelier_plugin_{plugin_id.replace('-', '_')}", hooks_path
            )
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = module
                spec.loader.exec_module(module)
                hook = getattr(module, "on_prompt", None)
                if callable(hook):
                    plugin.hook = hook
        except Exception as exc:  # a broken hook must not break translation
            plugin.error = f"hooks.py 加载失败：{type(exc).__name__}: {exc}"
    return plugin


def discover_plugins(plugin_root: Path) -> list[Plugin]:
    """Load every valid plugin folder.  Invalid folders become error cards."""
    plugins: list[Plugin] = []
    if not plugin_root.is_dir():
        return plugins
    for folder in sorted(plugin_root.iterdir()):
        if not folder.is_dir() or folder.name.startswith((".", "_")):
            continue
        manifest = folder / "plugin.json"
        if not manifest.exists():
            continue
        try:
            plugins.append(_load_plugin(manifest))
        except Exception as exc:
            plugins.append(
                Plugin(
                    id=folder.name,
                    name=folder.name,
                    path=str(folder),
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
    return plugins


class PluginManager:
    def __init__(self, plugin_root: Path, enabled: list[str] | None = None) -> None:
        self.plugin_root = plugin_root
        self._explicit = enabled

    def all(self) -> list[Plugin]:
        return discover_plugins(self.plugin_root)

    def enabled_ids(self) -> set[str]:
        available = {plugin.id for plugin in self.all() if plugin.error is None}
        if self._explicit is None:
            return available
        return {plugin_id for plugin_id in self._explicit if plugin_id in available}

    def enabled(self) -> list[Plugin]:
        ids = self.enabled_ids()
        return [plugin for plugin in self.all() if plugin.id in ids and plugin.error is None]

    def set_enabled(self, plugin_ids: list[str]) -> None:
        self._explicit = list(plugin_ids)

    def enabled_for(
        self, *, brand: str, version: str, source_lang: str, target_lang: str
    ) -> list[Plugin]:
        return [
            plugin
            for plugin in self.enabled()
            if plugin.matches(
                brand=brand, version=version, source_lang=source_lang, target_lang=target_lang
            )
        ]

    def terms_for(
        self, *, brand: str, version: str, source_lang: str, target_lang: str
    ) -> list[TermEntry]:
        entries: list[TermEntry] = []
        for plugin in self.enabled_for(
            brand=brand, version=version, source_lang=source_lang, target_lang=target_lang
        ):
            entries.extend(
                plugin.term_entries(
                    brand=brand, version=version, source_lang=source_lang, target_lang=target_lang
                )
            )
        return entries

    def personas(
        self,
        *,
        brand: str | None = None,
        version: str | None = None,
        source_lang: str | None = None,
        target_lang: str | None = None,
    ) -> list[Persona]:
        """Return personas from enabled plugins, filtered by scope.

        With no arguments this keeps the old behaviour (every enabled plugin's
        personas).  When a language pair is supplied, only personas from plugins
        whose scope matches that pair are returned, so ``zh-de`` never picks up
        an English-only persona.
        """
        result: list[Persona] = []
        for plugin in self.enabled():
            if source_lang is not None and target_lang is not None:
                effective_brand = brand if brand is not None else "*"
                effective_version = version if version is not None else "*"
                if not plugin.matches(
                    brand=effective_brand,
                    version=effective_version,
                    source_lang=source_lang,
                    target_lang=target_lang,
                ):
                    continue
                result.extend(
                    p for p in plugin.personas if pair_matches(p.lang_pair, f"{source_lang}-{target_lang}")
                )
                continue
            result.extend(plugin.personas)
        return result

    def all_personas(self) -> list[Persona]:
        """Personas from every loadable plugin, including disabled ones."""
        result: list[Persona] = []
        for plugin in self.all():
            if plugin.error is None:
                result.extend(plugin.personas)
        return result

    def prompt_addenda(self, plugins: list[Plugin], context: dict[str, Any]) -> list[tuple[str, str]]:
        addenda: list[tuple[str, str]] = []
        for plugin in plugins:
            parts = []
            if plugin.prompt:
                parts.append(plugin.prompt)
            if plugin.hook is not None:
                try:
                    outcome = plugin.hook(dict(context))
                except Exception as exc:  # pragma: no cover - defensive
                    parts.append(f"（插件钩子执行失败：{type(exc).__name__}: {exc}）")
                else:
                    if isinstance(outcome, str):
                        parts.append(outcome)
                    elif isinstance(outcome, dict):
                        parts.append(str(outcome.get("system_addendum") or ""))
            text = "\n".join(part for part in parts if part and part.strip())
            if text.strip():
                addenda.append((plugin.name, text))
        return addenda


# --------------------------------------------------------------- marketplace
def _safe_plugin_id(value: str) -> str:
    """Only allow filesystem-safe ids (letters, digits, dash, underscore)."""
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", (value or "").strip()).strip("-")
    if not slug:
        raise ValueError("插件 id 不能为空，只能包含字母、数字、-、_")
    return slug


def _contained_folder(plugin_root: Path, safe_id: str) -> Path:
    """Join a sanitised id onto plugin_root and refuse to leave the root.

    Defence in depth: even if an id slipped past sanitisation, a resolved path
    outside plugin_root (or plugin_root itself) must never be deleted or read.
    """
    root = plugin_root.resolve()
    folder = (root / safe_id).resolve()
    if folder == root or root not in folder.parents:
        raise ValueError("插件路径越界")
    return folder


def get_plugin_detail(plugin_root: Path, plugin_id: str) -> dict[str, Any] | None:
    try:
        safe_id = _safe_plugin_id(plugin_id)
    except ValueError:
        return None
    folder = _contained_folder(plugin_root, safe_id)
    manifest = folder / "plugin.json"
    if not manifest.is_file():
        return None
    return _load_plugin(manifest).detail()


def save_plugin_manifest(plugin_root: Path, payload: dict[str, Any], *, original_id: str | None = None) -> dict[str, Any]:
    """Create or update a plugin from a manifest dict.  Returns the new detail."""
    plugin_id = _safe_plugin_id(str(payload.get("id") or original_id or ""))
    raw = dict(payload)
    raw["id"] = plugin_id
    folder = plugin_root / plugin_id
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / "plugin.json"
    manifest.write_text(
        json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # Validate by loading it back; if invalid, remove the broken manifest.
    try:
        plugin = _load_plugin(manifest)
    except Exception:
        manifest.unlink(missing_ok=True)
        raise
    if plugin.error:
        # A hook error is non-fatal; keep the plugin but surface the message.
        pass
    # Rename old folder if the id changed.  original_id comes straight from the
    # URL, so it must be sanitised and confined to plugin_root before any delete.
    if original_id and original_id != plugin_id:
        try:
            old_folder = _contained_folder(plugin_root, _safe_plugin_id(original_id))
        except ValueError:
            old_folder = None
        if old_folder is not None and old_folder.is_dir() and old_folder != folder:
            shutil.rmtree(old_folder)
    return plugin.detail()


def delete_plugin(plugin_root: Path, plugin_id: str) -> bool:
    folder = _contained_folder(plugin_root, _safe_plugin_id(plugin_id))
    if not folder.is_dir():
        return False
    shutil.rmtree(folder)
    return True


def install_plugin(plugin_root: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    """Install an entry from the marketplace catalog."""
    return save_plugin_manifest(plugin_root, manifest)
