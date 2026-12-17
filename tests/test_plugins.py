"""Plugin discovery tests: manifests, language filtering, toggles, bad plugins."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from term_atelier.models import TranslationRequest
from term_atelier.orchestrator import Orchestrator
from term_atelier.plugins import PluginManager

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _copy_plugins(tmp_path: Path) -> Path:
    target = tmp_path / "plugins"
    shutil.copytree(PROJECT_ROOT / "plugins", target)
    return target


def test_builtin_country_plugins_are_discovered():
    manager = PluginManager(PROJECT_ROOT / "plugins", None)
    ids = {plugin.id for plugin in manager.all()}
    assert {"country-de-erp", "country-en-erp", "country-jp-erp", "country-es-erp"} <= ids
    assert all(plugin.error is None for plugin in manager.all())
    de = next(plugin for plugin in manager.all() if plugin.id == "country-de-erp")
    assert de.countries == ["DE", "AT", "CH"]
    assert any(term.target_term == "Kostenstelle" for term in de.terms)


def test_english_pack_injected_for_zh_en_but_not_zh_de():
    manager = PluginManager(PROJECT_ROOT / "plugins", None)
    en = manager.enabled_for(
        brand="b", version="v1", source_lang="zh", target_lang="en"
    )
    de = manager.enabled_for(
        brand="b", version="v1", source_lang="zh", target_lang="de"
    )
    assert "country-en-erp" in {plugin.id for plugin in en}
    assert "country-en-erp" not in {plugin.id for plugin in de}
    en_terms = manager.terms_for(
        brand="b", version="v1", source_lang="zh", target_lang="en"
    )
    assert any(term.target_term == "Master Data" and "Basic Data" in (term.note or "") for term in en_terms)
    # The English pack's persona only appears for English translations.
    en_personas = manager.personas(brand="b", version="v1", source_lang="zh", target_lang="en")
    de_personas = manager.personas(brand="b", version="v1", source_lang="zh", target_lang="de")
    assert any(p.name == "英语 ERP 支持工程师" for p in en_personas)
    assert all("英语" not in p.name for p in de_personas)


def test_wildcard_persona_matches_language_pair(store, fake_backend):
    from term_atelier.models import Persona
    from term_atelier.normalize import pair_matches

    store.save_persona(
        Persona(
            id="p_en_wild", brand="*", version="*", name="English any source",
            lang_pair="*-en", system_prompt="All-to-English persona",
        )
    )
    orchestrator = Orchestrator(store, fake_backend, plugin_root=PROJECT_ROOT / "plugins")
    fake_backend.reply = "ok"
    result = orchestrator.translate(
        TranslationRequest(text="hello", brand="b", version="v1", source_lang="fr", target_lang="en")
    )
    # The wildcard persona is eligible; an exact-pair persona (or plugin persona)
    # may win by score, but the wildcard must never be filtered out as incompatible.
    assert result.persona is not None and result.persona.id == "p_en_wild"
    assert pair_matches("*-en", "fr-en")
    assert pair_matches("zh-*", "zh-de")
    assert not pair_matches("*-en", "zh-de")


def test_plugin_terms_filter_by_target_language():
    manager = PluginManager(PROJECT_ROOT / "plugins", None)
    de_terms = manager.terms_for(
        brand="kingdee_cloud_star", version="v8", source_lang="zh", target_lang="de"
    )
    en_terms = manager.terms_for(
        brand="kingdee_cloud_star", version="v8", source_lang="zh", target_lang="en"
    )
    assert any(term.target_term == "Kostenstelle" for term in de_terms)
    assert any(term.target_term == "Unapprove" for term in en_terms)


def test_translate_injects_country_plugin_terms_and_prompt(tmp_path, store, fake_backend):
    plugin_root = _copy_plugins(tmp_path)
    orchestrator = Orchestrator(
        store, fake_backend, plugin_root=plugin_root
    )
    fake_backend.reply = "Bitte prüfen Sie die Kostenstelle."
    result = orchestrator.translate(
        TranslationRequest(
            text="请检查成本中心", brand="b", version="v1",
            source_lang="zh", target_lang="de",
        )
    )
    system = fake_backend.calls[0][0]["content"]
    assert "成本中心 => Kostenstelle" in system
    assert "Sie 尊称" in system
    assert "country-de-erp" in result.used_plugins
    assert result.persona is not None and result.persona.name == "德语 ERP 顾问"
    assert result.translation == "Bitte prüfen Sie die Kostenstelle."
    assert result.guard_status == "clean"


def test_disabled_plugin_is_not_used(tmp_path, store, fake_backend):
    plugin_root = _copy_plugins(tmp_path)
    orchestrator = Orchestrator(
        store, fake_backend, plugin_root=plugin_root
    )
    orchestrator.plugins = PluginManager(plugin_root, [])
    fake_backend.reply = "Check Cost Center"
    result = orchestrator.translate(
        TranslationRequest(
            text="请检查成本中心", brand="b", version="v1",
            source_lang="zh", target_lang="de",
        )
    )
    assert result.used_plugins == []
    assert "Kostenstelle" not in fake_backend.calls[0][0]["content"]


def test_broken_plugin_is_reported_without_breaking_others(tmp_path):
    plugin_root = _copy_plugins(tmp_path)
    (plugin_root / "broken-pack").mkdir()
    (plugin_root / "broken-pack" / "plugin.json").write_text("{ not json", encoding="utf-8")
    manager = PluginManager(plugin_root, None)
    plugins = manager.all()
    broken = [plugin for plugin in plugins if plugin.id == "broken-pack"]
    assert len(broken) == 1 and broken[0].error
    assert "country-de-erp" in {plugin.id for plugin in plugins if plugin.error is None}
    # Broken plugin must not be considered enabled.
    assert "broken-pack" not in manager.enabled_ids()


def test_plugin_hook_addendum_is_used_and_errors_are_contained(tmp_path, store, fake_backend):
    plugin_root = _copy_plugins(tmp_path)
    folder = plugin_root / "hook-pack"
    folder.mkdir()
    (folder / "plugin.json").write_text(
        json.dumps({"id": "hook-pack", "name": "钩子包", "target_langs": ["en"]}),
        encoding="utf-8",
    )
    (folder / "hooks.py").write_text(
        "def on_prompt(context):\n"
        "    return {'system_addendum': f\"TARGET={context['target_lang']}\"}\n",
        encoding="utf-8",
    )
    orchestrator = Orchestrator(store, fake_backend, plugin_root=plugin_root)
    fake_backend.reply = "ok"
    orchestrator.translate(
        TranslationRequest(text="保存失败", brand="b", version="v1")
    )
    assert "TARGET=en" in fake_backend.calls[0][0]["content"]

    (folder / "hooks.py").write_text(
        "def on_prompt(context):\n    raise RuntimeError('boom')\n", encoding="utf-8"
    )
    orchestrator2 = Orchestrator(store, fake_backend, plugin_root=plugin_root)
    result = orchestrator2.translate(
        TranslationRequest(text="保存失败", brand="b", version="v1")
    )
    assert result.translation == "ok"
    assert "boom" in fake_backend.calls[-1][0]["content"]


@pytest.mark.parametrize("manifest", [{"id": "x", "terms": [{"source_term": "a"}]}])
def test_plugin_with_incomplete_term_is_skipped(tmp_path, manifest):
    folder = tmp_path / "plugins" / "x"
    folder.mkdir(parents=True)
    (folder / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    plugins = PluginManager(tmp_path / "plugins", None).all()
    assert plugins[0].terms == []
