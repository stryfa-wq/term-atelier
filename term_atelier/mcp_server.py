"""MCP stdio server exposing the translation workbench to chat clients.

Run with ``ta-mcp`` or ``python -m term_atelier.mcp_server``.  The server is
a thin adapter: it validates flat arguments, calls the orchestrator, and
returns JSON text so any MCP client can consume it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from .models import LearnRequest, TranslationRequest
from .orchestrator import create_app_context
from .store import Store

mcp = FastMCP("term_atelier")


def _context():
    return create_app_context()


def _error(message: str) -> str:
    import json

    return json.dumps({"ok": False, "error": message}, ensure_ascii=False)


@mcp.tool(name="translate_erp_text", annotations={"readOnlyHint": True, "openWorldHint": False})
def translate_erp_text(
    text: Annotated[str, Field(description="待翻译的原文")],
    source_lang: Annotated[str, Field(description="源语言代码，如 zh")] = "zh",
    target_lang: Annotated[str, Field(description="目标语言代码，如 en")] = "en",
    brand: Annotated[str, Field(description="品牌，如 kingdee_cloud_star")] = "kingdee_cloud_star",
    version: Annotated[str, Field(description="版本，如 v8")] = "v8",
    project: Annotated[str, Field(description="项目 id；* = 通用（默认）")] = "*",
    domain: Annotated[str | None, Field(description="可选业务域，如 财务")] = None,
    persona_id: Annotated[str | None, Field(description="可选人设 id")] = None,
) -> str:
    """翻译 ERP 文本，返回译文、命中的术语/纠错、守卫状态与说明。"""
    import json

    try:
        _, orchestrator = _context()
        result = orchestrator.translate(
            TranslationRequest(
                text=text,
                source_lang=source_lang,
                target_lang=target_lang,
                brand=brand,
                version=version,
                project=project,
                domain=domain,
                persona_id=persona_id,
            )
        )
        payload = result.model_dump(mode="json")
        payload["ok"] = True
        return json.dumps(payload, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001
        return _error(f"{type(exc).__name__}: {exc}")


@mcp.tool(name="teach_correction", annotations={"readOnlyHint": False, "openWorldHint": False})
def teach_correction(
    source_text: Annotated[str, Field(description="源片段")],
    bad_translation: Annotated[str, Field(description="被拒绝的译法")],
    good_translation: Annotated[str, Field(description="认可译法")],
    brand: Annotated[str, Field(description="品牌")] = "kingdee_cloud_star",
    version: Annotated[str, Field(description="版本")] = "v8",
    project: Annotated[str, Field(description="项目 id；* = 通用")] = "*",
    source_lang: Annotated[str, Field(description="源语言")] = "zh",
    target_lang: Annotated[str, Field(description="目标语言")] = "en",
    domain: Annotated[str | None, Field(description="可选业务域")] = None,
    approve: Annotated[bool, Field(description="是否直接审核通过；默认 false 进入候选")] = False,
) -> str:
    """写入一条纠错记忆（默认进入候选队列，需人工审核）。"""
    import json

    try:
        _, orchestrator = _context()
        item = orchestrator.teach(
            source_text=source_text,
            bad_translation=bad_translation,
            good_translation=good_translation,
            brand=brand,
            version=version,
            project=project,
            source_lang=source_lang,
            target_lang=target_lang,
            domain=domain,
            approve=approve,
        )
        return json.dumps({"ok": True, "correction": item.model_dump(mode="json")}, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001
        return _error(f"{type(exc).__name__}: {exc}")


@mcp.tool(name="upsert_term", annotations={"readOnlyHint": False, "openWorldHint": False})
def upsert_term(
    source_term: Annotated[str, Field(description="源术语")],
    target_term: Annotated[str, Field(description="目标术语")],
    brand: Annotated[str, Field(description="品牌")] = "kingdee_cloud_star",
    version: Annotated[str, Field(description="版本")] = "v8",
    project: Annotated[str, Field(description="项目 id；* = 通用")] = "*",
    source_lang: Annotated[str, Field(description="源语言")] = "zh",
    target_lang: Annotated[str, Field(description="目标语言")] = "en",
    domain: Annotated[str | None, Field(description="可选业务域")] = None,
    aliases: Annotated[list[str] | None, Field(description="可选目标语别名")] = None,
    note: Annotated[str | None, Field(description="备注")] = None,
    approve: Annotated[bool, Field(description="是否直接审核通过")] = False,
) -> str:
    """新增术语（默认 candidate，不参与翻译检索直到审核通过）。"""
    import json

    try:
        _, orchestrator = _context()
        item = orchestrator.add_term(
            source_term=source_term,
            target_term=target_term,
            brand=brand,
            version=version,
            project=project,
            source_lang=source_lang,
            target_lang=target_lang,
            domain=domain,
            aliases=aliases,
            note=note,
            approve=approve,
        )
        return json.dumps({"ok": True, "term": item.model_dump(mode="json")}, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001
        return _error(f"{type(exc).__name__}: {exc}")


@mcp.tool(name="list_memory", annotations={"readOnlyHint": True, "openWorldHint": False})
def list_memory(
    brand: Annotated[str, Field(description="品牌")] = "kingdee_cloud_star",
    version: Annotated[str, Field(description="版本")] = "v8",
    project: Annotated[str, Field(description="项目 id；* = 通用")] = "*",
    source_lang: Annotated[str | None, Field(description="源语言")] = None,
    target_lang: Annotated[str | None, Field(description="目标语言")] = None,
    status: Annotated[str | None, Field(description="candidate/approved/retired")] = None,
    query: Annotated[str | None, Field(description="按原文/译文筛选")] = None,
) -> str:
    """查看某品牌版本的术语与纠错记忆。"""
    import json

    try:
        store, _ = _context()
        terms = store.list_terms(
            brand, version, source_lang, target_lang, status, query, project=project
        )
        corrections = store.list_corrections(
            brand, version, source_lang, target_lang, status, query, project=project
        )
        return json.dumps(
            {
                "ok": True,
                "terms": [item.model_dump(mode="json") for item in terms],
                "corrections": [item.model_dump(mode="json") for item in corrections],
            },
            ensure_ascii=False,
        )
    except Exception as exc:  # noqa: BLE001
        return _error(f"{type(exc).__name__}: {exc}")


@mcp.tool(name="learn_from_text", annotations={"readOnlyHint": False, "openWorldHint": False})
def learn_from_text(
    content: Annotated[str, Field(description="技术文档或群聊文本")],
    title: Annotated[str, Field(description="来源标题")] = "MCP 导入",
    kind: Annotated[str, Field(description="doc/chat/other")] = "doc",
    brand: Annotated[str, Field(description="品牌")] = "kingdee_cloud_star",
    version: Annotated[str, Field(description="版本")] = "v8",
    project: Annotated[str, Field(description="项目 id；* = 通用")] = "*",
    source_lang: Annotated[str, Field(description="源语言")] = "zh",
    target_lang: Annotated[str, Field(description="目标语言")] = "en",
) -> str:
    """从文本中抽取候选术语与纠错，写入待审核队列。"""
    import json

    try:
        _, orchestrator = _context()
        report = orchestrator.learn(
            LearnRequest(
                content=content,
                title=title,
                kind=kind,  # type: ignore[arg-type]
                brand=brand,
                version=version,
                project=project,
                source_lang=source_lang,
                target_lang=target_lang,
            )
        )
        return json.dumps({"ok": True, **report.model_dump(mode="json")}, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001
        return _error(f"{type(exc).__name__}: {exc}")


@mcp.tool(name="list_plugins", annotations={"readOnlyHint": True, "openWorldHint": False})
def list_plugins() -> str:
    """列出已发现的国家/行业术语插件及其启停状态。"""
    import json

    try:
        store, orchestrator = _context()
        manager = orchestrator.plugins
        enabled = manager.enabled_ids()
        return json.dumps(
            {
                "ok": True,
                "plugins": [
                    {**plugin.to_public_dict(), "enabled": plugin.id in enabled}
                    for plugin in manager.all()
                ],
            },
            ensure_ascii=False,
        )
    except Exception as exc:  # noqa: BLE001
        return _error(f"{type(exc).__name__}: {exc}")


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
