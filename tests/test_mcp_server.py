"""MCP server tests: tool registry, direct calls, and a real stdio round-trip."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

from term_atelier import mcp_server

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def data_dir(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("TERM_ATELIER_DATA", str(tmp_path / "data"))
    monkeypatch.delenv("TERM_ATELIER_BACKEND", raising=False)
    return tmp_path / "data"


def test_tool_registry_and_flat_parameters(data_dir: Path):
    tools = asyncio.run(mcp_server.mcp.list_tools())
    names = sorted(tool.name for tool in tools)
    assert names == [
        "learn_from_text",
        "list_memory",
        "list_plugins",
        "teach_correction",
        "translate_erp_text",
        "upsert_term",
    ]
    schemas = {tool.name: tool.inputSchema for tool in tools}
    assert {"text", "source_lang", "target_lang", "brand", "version"} <= set(
        schemas["translate_erp_text"]["properties"]
    )
    assert "params" not in schemas["translate_erp_text"]["properties"]


def test_translate_tool_returns_guarded_payload(data_dir: Path):
    payload = json.loads(
        mcp_server.translate_erp_text(
            text="保存凭证时提示成本中心未启用，请联系系统管理员。",
            brand="kingdee_cloud_star", version="v8",
        )
    )
    assert payload["ok"] is True
    assert "Voucher" in payload["translation"]
    assert payload["guard_status"] in ("clean", "rewritten", "degraded")
    assert payload["backend"] == "mock"


def test_teach_and_upsert_default_to_candidate_then_list(data_dir: Path):
    taught = json.loads(
        mcp_server.teach_correction(
            source_text="凭证", bad_translation="Certificate", good_translation="Voucher",
            brand="b", version="v1",
        )
    )
    assert taught["ok"] is True
    assert taught["correction"]["status"] == "candidate"
    term = json.loads(
        mcp_server.upsert_term(
            source_term="反审核", target_term="Unapprove", brand="b", version="v1",
        )
    )
    assert term["term"]["status"] == "candidate"
    memory = json.loads(mcp_server.list_memory(brand="b", version="v1", status="candidate"))
    assert len(memory["terms"]) == 1
    assert len(memory["corrections"]) == 1
    approved = json.loads(
        mcp_server.upsert_term(
            source_term="反审核", target_term="Unapprove", brand="b", version="v1", approve=True,
        )
    )
    assert approved["term"]["status"] == "approved"


def test_learn_tool_writes_candidates(data_dir: Path):
    payload = json.loads(
        mcp_server.learn_from_text(
            content="成本中心 = Cost Center\n凭证不要翻译成 Certificate，应该翻译成 Voucher",
            title="手册片段", brand="b", version="v1",
        )
    )
    assert payload["ok"] is True
    assert len(payload["terms_added"]) == 1
    assert len(payload["corrections_added"]) == 1
    assert payload["terms_added"][0]["status"] == "candidate"


def test_plugins_tool_lists_country_packs(data_dir: Path):
    payload = json.loads(mcp_server.list_plugins())
    ids = {plugin["id"] for plugin in payload["plugins"]}
    assert {"country-de-erp", "country-jp-erp", "country-es-erp"} <= ids


def test_invalid_input_returns_actionable_error(data_dir: Path):
    payload = json.loads(mcp_server.translate_erp_text(text="x", brand="", version="v1"))
    assert payload["ok"] is False
    assert "error" in payload


def test_real_stdio_client_lists_and_calls_tools(data_dir: Path, tmp_path: Path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run() -> None:
        env = dict(os.environ)
        env["TERM_ATELIER_DATA"] = str(tmp_path / "data")
        env["PYTHONPATH"] = str(PROJECT_ROOT)
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "term_atelier.mcp_server"],
            env=env,
        )
        async with stdio_client(parameters) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert "translate_erp_text" in {tool.name for tool in tools.tools}
                result = await session.call_tool(
                    "translate_erp_text",
                    {
                        "text": "保存凭证失败",
                        "brand": "kingdee_cloud_star",
                        "version": "v8",
                    },
                )
                assert result.isError is False
                payload = json.loads(result.content[0].text)
                assert payload["ok"] is True
                assert "Voucher" in payload["translation"]

    asyncio.run(run())
