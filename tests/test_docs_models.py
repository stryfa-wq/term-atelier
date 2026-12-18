"""Tests: arbitrary document parsing, multi-model management, persona presets."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from term_atelier.web import create_app

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    plugin_root = tmp_path / "plugins"
    shutil.copytree(PROJECT_ROOT / "plugins", plugin_root)
    return TestClient(create_app(tmp_path / "data", plugin_root))


def _make_docx(path: Path) -> None:
    from docx import Document as DocxDocument

    doc = DocxDocument()
    doc.add_paragraph("成本中心 = Cost Center")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "凭证"
    table.rows[0].cells[1].text = "Voucher"
    doc.save(path)


def _make_xlsx(path: Path) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "术语"
    ws.append(["源术语", "译法"])
    ws.append(["采购订单", "Purchase Order"])
    wb.save(path)


def _make_pdf(path: Path) -> None:
    # Build a tiny PDF with a text object using only stdlib-friendly bytes.
    content = b"BT /F1 12 Tf 72 720 Td (Voucher = Cost Center) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
    ).encode()
    path.write_bytes(bytes(out))


def _make_pptx(path: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
    box.text_frame.text = "库存 = Inventory"
    prs.save(path)


def test_learn_parses_txt_and_csv(client: TestClient):
    response = client.post(
        "/api/parse-document",
        files={"file": ("terms.txt", "成本中心 = Cost Center\n".encode(), "text/plain")},
    )
    assert response.status_code == 200
    assert "Cost Center" in response.json()["text"]
    csv_resp = client.post(
        "/api/parse-document",
        files={"file": ("terms.csv", "成本中心,Cost Center\n".encode(), "text/csv")},
    )
    assert csv_resp.status_code == 200
    assert "成本中心,Cost Center" in csv_resp.json()["text"]


def test_learn_parses_docx_xlsx_pdf_pptx(client: TestClient, tmp_path: Path):
    docx_path = tmp_path / "terms.docx"
    _make_docx(docx_path)
    txt = client.post(
        "/api/parse-document",
        files={"file": ("terms.docx", docx_path.read_bytes(), "application/octet-stream")},
    )
    assert txt.status_code == 200
    assert "成本中心 = Cost Center" in txt.json()["text"]
    assert "凭证" in txt.json()["text"]

    xlsx_path = tmp_path / "terms.xlsx"
    _make_xlsx(xlsx_path)
    xlsx = client.post(
        "/api/parse-document",
        files={"file": ("terms.xlsx", xlsx_path.read_bytes(), "application/octet-stream")},
    )
    assert xlsx.status_code == 200
    assert "采购订单" in xlsx.json()["text"]

    pdf_path = tmp_path / "terms.pdf"
    _make_pdf(pdf_path)
    pdf = client.post(
        "/api/parse-document",
        files={"file": ("terms.pdf", pdf_path.read_bytes(), "application/pdf")},
    )
    assert pdf.status_code == 200
    assert "Voucher" in pdf.json()["text"]

    pptx_path = tmp_path / "terms.pptx"
    _make_pptx(pptx_path)
    pptx = client.post(
        "/api/parse-document",
        files={"file": ("terms.pptx", pptx_path.read_bytes(), "application/octet-stream")},
    )
    assert pptx.status_code == 200
    assert "库存 = Inventory" in pptx.json()["text"]


def test_parse_rejects_unknown_or_binary_file(client: TestClient):
    bad = client.post(
        "/api/parse-document",
        files={"file": ("archive.bin", b"\x00\x01\x02", "application/octet-stream")},
    )
    assert bad.status_code == 400
    assert "暂不支持" in bad.json()["detail"]
    formats = client.get("/api/parse/formats").json()["extensions"]
    assert ".pdf" in formats and ".docx" in formats and ".xlsx" in formats


def test_uploaded_file_can_flow_into_learn(client: TestClient):
    parsed = client.post(
        "/api/parse-document",
        files={"file": ("doc.txt", "调拨 = Transfer\n".encode(), "text/plain")},
    ).json()
    report = client.post(
        "/api/learn",
        json={
            "content": parsed["text"], "title": "doc.txt",
            "brand": "acme", "version": "r1",
        },
    ).json()
    assert len(report["terms_added"]) == 1


def test_models_crud_and_activation(client: TestClient, monkeypatch):
    listed = client.get("/api/models").json()
    assert listed["models"] == [] and listed["active_model"] == ""

    created = client.post(
        "/api/models",
        json={
            "name": "本地 Qwen", "base_url": "http://localhost:8082/v1",
            "model": "qwen3.8-flash", "kind": "local",
        },
    )
    assert created.status_code == 200
    model_id = created.json()["models"][0]["id"]
    assert created.json()["models"][0]["name"] == "本地 Qwen"

    # Update it.
    updated = client.put(
        f"/api/models/{model_id}",
        json={"name": "本地 Qwen (改)", "model": "qwen3.8-flash"},
    )
    assert updated.status_code == 200
    assert updated.json()["models"][0]["name"] == "本地 Qwen (改)"

    # Activate it and check the router status reflects the pinned model.
    activated = client.post(f"/api/models/{model_id}/activate")
    assert activated.status_code == 200
    assert activated.json()["active_model"] == model_id
    status = client.get("/api/backend/status").json()
    assert status["active_model"]["model"] == "qwen3.8-flash"
    assert status["mock"] is False

    # Translation should use the pinned model, not mock.
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "Pinned model reply"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    result = client.post(
        "/api/translate",
        json={"text": "保存失败", "brand": "b", "version": "v1"},
    ).json()
    assert result["translation"] == "Pinned model reply"
    assert "8082" in calls[0]

    # Deactivate goes back to auto/mock routing.
    off = client.post("/api/models/deactivate").json()
    assert off["active_model"] == ""

    # Delete.
    deleted = client.delete(f"/api/models/{model_id}")
    assert deleted.status_code == 200
    assert deleted.json()["models"] == []
    assert client.post(f"/api/models/{model_id}/activate").status_code == 404


def test_model_test_endpoint(client: TestClient, monkeypatch):
    created = client.post(
        "/api/models",
        json={"name": "X", "base_url": "http://localhost:8082/v1", "model": "m"},
    ).json()
    model_id = created["models"][0]["id"]

    def fake_get(url, headers=None, timeout=None):
        return httpx.Response(
            200, request=httpx.Request("GET", url),
            json={"data": [{"id": "m"}]},
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    tested = client.post(f"/api/models/{model_id}/test").json()
    assert tested["ok"] is True
    assert tested["models"] == ["m"]
    assert client.post("/api/models/nope/test").status_code == 404


def test_humanized_personas_are_seeded_and_editable(client: TestClient):
    personas = client.get("/api/personas").json()
    names = {p["name"] for p in personas}
    assert {"老李 · 财务老兵", "Mia · 海外客服", "陈工 · 实施顾问", "老周 · 计划与供应链", "阿杰 · 研发项目"} <= names
    mia = next(p for p in personas if p["name"] == "Mia · 海外客服")
    assert mia["readonly"] is False
    edited = client.post(
        "/api/personas",
        json={
            "id": mia["id"], "name": mia["name"], "brand": mia["brand"],
            "version": mia["version"], "lang_pair": mia["lang_pair"],
            "tone": mia["tone"], "system_prompt": mia["system_prompt"] + " 编辑测试",
        },
    )
    assert edited.status_code == 200
    assert "编辑测试" in edited.json()["system_prompt"]


def test_big_glossary_plugin_is_installed(client: TestClient):
    plugins = {p["id"]: p for p in client.get("/api/plugins").json()["plugins"]}
    assert "erp-core-en" in plugins
    assert plugins["erp-core-en"]["term_count"] > 200
    detail = client.get("/api/plugins/erp-core-en/detail").json()
    domains = {t.get("domain") for t in detail["terms"]}
    assert {"财务", "供应链", "生产制造", "计划", "报表", "研发", "平台"} <= domains


def test_scoped_model_handles_only_matching_language_pair(monkeypatch):
    from term_atelier.backends.router import RouterBackend
    from term_atelier.models import AppConfig, BackendSettings, ModelProfile

    config = AppConfig(
        backend=BackendSettings(backend="mock"),
        models=[
            ModelProfile(
                id="small", name="Small zh-en", base_url="http://small/v1",
                model="small-model", kind="local", lang_pairs=["zh-en"],
            ),
            ModelProfile(
                id="general", name="General", base_url="http://general/v1",
                model="general-model", kind="local",
            ),
        ],
        active_model="general",
    )
    router = RouterBackend(config)
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "ok"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    # zh-en goes to the specialised small model even though a general active model exists.
    router.complete([{"role": "user", "content": "x"}], source_lang="zh", target_lang="en")
    assert "small" in calls[0]
    # zh-de does not match, so the active general model handles it.
    router.complete([{"role": "user", "content": "x"}], source_lang="zh", target_lang="de")
    assert "general" in calls[1]


def test_scoped_model_by_domain(monkeypatch):
    from term_atelier.backends.router import RouterBackend
    from term_atelier.models import AppConfig, BackendSettings, ModelProfile

    config = AppConfig(
        backend=BackendSettings(backend="mock"),
        models=[
            ModelProfile(
                id="finance", name="Finance small", base_url="http://finance/v1",
                model="fin-model", kind="local", domains=["财务"],
            ),
            ModelProfile(
                id="general", name="General", base_url="http://general/v1",
                model="general-model", kind="local",
            ),
        ],
        active_model="general",
    )
    router = RouterBackend(config)
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "ok"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    router.complete([{"role": "user", "content": "x"}], source_lang="zh", target_lang="en", domain="财务")
    assert "finance" in calls[0]
    router.complete([{"role": "user", "content": "x"}], source_lang="zh", target_lang="en", domain="供应链")
    assert "general" in calls[1]


def test_wildcard_language_scope(monkeypatch):
    from term_atelier.backends.router import RouterBackend
    from term_atelier.models import AppConfig, BackendSettings, ModelProfile

    config = AppConfig(
        backend=BackendSettings(backend="mock"),
        models=[
            ModelProfile(
                id="to-en", name="To English", base_url="http://toen/v1",
                model="en-model", kind="local", lang_pairs=["*-en"],
            ),
        ],
    )
    router = RouterBackend(config)
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "ok"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    router.complete([{"role": "user", "content": "x"}], source_lang="fr", target_lang="en")
    assert "toen" in calls[0]
    # zh-de doesn't match "*-en": falls back to mock (since backend=mock).
    assert router.complete([{"role": "user", "content": "x"}], source_lang="zh", target_lang="de") != "ok"


def test_task_model_assignment_overrides_active_model(monkeypatch):
    from term_atelier.backends.router import RouterBackend
    from term_atelier.models import (
        AppConfig, BackendSettings, ModelProfile, TaskModelSettings,
    )

    config = AppConfig(
        backend=BackendSettings(backend="mock"),
        models=[
            ModelProfile(id="big", name="Big", base_url="http://big/v1", model="big-m", kind="local"),
            ModelProfile(id="small", name="Small", base_url="http://small/v1", model="small-m", kind="local"),
        ],
        active_model="big",
        task_models={"review": TaskModelSettings(model_id="small", timeout=30.0)},
    )
    router = RouterBackend(config)
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, timeout))
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "ok"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    # review task goes to the small model with its own timeout...
    router.complete([{"role": "user", "content": "x"}], task="review")
    assert "small" in calls[0][0]
    assert calls[0][1] == 30.0
    # ...while other tasks keep following the active model.
    router.complete([{"role": "user", "content": "x"}], task="draft")
    assert "big" in calls[1][0]


def test_task_timeout_applies_to_auto_endpoint(monkeypatch):
    from term_atelier.backends.router import RouterBackend
    from term_atelier.models import AppConfig, BackendSettings, TaskModelSettings

    config = AppConfig(
        backend=BackendSettings(backend="auto"),
        task_models={"learn": TaskModelSettings(timeout=45.0)},
    )
    router = RouterBackend(config)
    # Pretend a local endpoint exists.
    from term_atelier.backends.router import EndpointInfo
    router._detected = EndpointInfo(role="local", base_url="http://x/v1", model="m", models=["m"], reachable=True)
    router._cache_checked = True
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, timeout))
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "ok"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    router.complete([{"role": "user", "content": "x"}], task="learn")
    assert calls[0][1] == 45.0
    router.complete([{"role": "user", "content": "x"}])
    assert calls[1][1] != 45.0


def test_parse_segments_and_docx_export_roundtrip(client: TestClient, tmp_path: Path):
    """docx segments keep locators so translated text can be written back in place."""
    from docx import Document

    src = tmp_path / "demo.docx"
    doc = Document()
    doc.add_paragraph("Voucher approval workflow is live.")
    doc.add_paragraph("凭证审核流程已上线。")
    doc.save(str(src))

    with src.open("rb") as handle:
        parsed = client.post("/api/parse-segments", files={"file": ("demo.docx", handle)})
    assert parsed.status_code == 200, parsed.text
    payload = parsed.json()
    assert payload["can_export"] is True
    ids = [seg["id"] for seg in payload["segments"]]
    assert ids == ["p:0", "p:1"]

    mapping = {"p:0": "凭证审批流程已上线。", "p:1": "Voucher approval is live."}
    with src.open("rb") as handle:
        exported = client.post(
            "/api/export-document",
            files={"file": ("demo.docx", handle)},
            data={"translations": json.dumps(mapping, ensure_ascii=False)},
        )
    assert exported.status_code == 200, exported.text
    out = tmp_path / "out.docx"
    out.write_bytes(exported.content)
    texts = [p.text for p in Document(str(out)).paragraphs]
    assert texts == ["凭证审批流程已上线。", "Voucher approval is live."]


def test_export_rejects_unsupported_format(client: TestClient):
    response = client.post(
        "/api/export-document",
        files={"file": ("notes.txt", b"hello")},
        data={"translations": "{}"},
    )
    assert response.status_code == 400


def test_docs_glossary_prescan_returns_matching_terms(client: TestClient):
    response = client.post(
        "/api/docs/glossary",
        json={
            "text": "保存凭证时提示成本中心未启用",
            "source_lang": "zh", "target_lang": "en",
            "brand": "my_erp", "version": "v8", "project": "*",
        },
    )
    assert response.status_code == 200
    payload = response.json()
    sources = [t["source"] for t in payload["terms"]]
    assert "成本中心" in sources
    assert payload["term_total"] == len(payload["terms"])


def test_doc_session_history_roundtrip(client: TestClient):
    payload = {
        "filename": "demo.docx",
        "brand": "b", "version": "v1", "project": "*",
        "source_lang": "zh", "target_lang": "en",
        "source_text": "凭证审核流程已上线。",
        "chunks": [{
            "text": "凭证审核流程已上线。",
            "translation": "The voucher approval workflow is now live.",
            "status": "done", "error": "",
            "steps": [{"kind": "retrieve", "title": "检索", "detail": "术语 1 条"}],
            "result": {"translation": "The voucher approval workflow is now live.", "guard_status": "clean"},
        }],
    }
    created = client.post("/api/doc-sessions", json=payload)
    assert created.status_code == 200, created.text
    session = created.json()
    assert session["id"]
    assert session["filename"] == "demo.docx"

    listed = client.get("/api/doc-sessions?brand=b&version=v1&project=*&limit=5").json()["items"]
    assert any(item["id"] == session["id"] for item in listed)
    # List view omits heavy steps, detail view keeps the process.
    entry = next(item for item in listed if item["id"] == session["id"])
    assert "steps" not in entry["chunks"][0]
    detail = client.get(f"/api/doc-sessions/{session['id']}").json()
    assert detail["chunks"][0]["steps"][0]["title"] == "检索"
    assert detail["chunks"][0]["translation"].startswith("The voucher")

    # Re-saving with the same id updates instead of duplicating.
    payload["id"] = session["id"]
    payload["chunks"][0]["translation"] = "Voucher approval is live."
    updated = client.post("/api/doc-sessions", json=payload)
    assert updated.status_code == 200
    assert updated.json()["id"] == session["id"]
    assert client.get(f"/api/doc-sessions/{session['id']}").json()["chunks"][0]["translation"] == "Voucher approval is live."

    assert client.delete(f"/api/doc-sessions/{session['id']}").status_code == 200
    assert client.get(f"/api/doc-sessions/{session['id']}").status_code == 404


def test_docx_export_keeps_inline_images(client: TestClient, tmp_path: Path):
    """段内嵌图片不翻译：写回只替换文字 run，图片原位保留；纯图段不进分段。"""
    import base64
    from docx import Document

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    img = tmp_path / "dot.png"
    img.write_bytes(png)
    src = tmp_path / "img.docx"
    doc = Document()
    para = doc.add_paragraph()
    para.add_run("流程图说明如下：")
    para.add_run().add_picture(str(img))
    doc.add_picture(str(img))  # 独立图片段（无文字）
    doc.save(str(src))

    with src.open("rb") as handle:
        parsed = client.post("/api/parse-segments", files={"file": ("img.docx", handle)})
    assert parsed.status_code == 200, parsed.text
    ids = [s["id"] for s in parsed.json()["segments"]]
    assert ids == ["p:0"]

    with src.open("rb") as handle:
        exported = client.post(
            "/api/export-document",
            files={"file": ("img.docx", handle)},
            data={"translations": json.dumps({"p:0": "Flow diagram description:"}, ensure_ascii=False)},
        )
    assert exported.status_code == 200, exported.text
    out = tmp_path / "out.docx"
    out.write_bytes(exported.content)
    doc2 = Document(str(out))
    assert doc2.paragraphs[0].text == "Flow diagram description:"
    assert "<w:drawing" in doc2.paragraphs[0]._element.xml
    assert "<w:drawing" in doc2.paragraphs[1]._element.xml


def test_read_html_real_world_html5(tmp_path: Path):
    """真实 HTML5 手册形态：thead/tbody、rowspan 续行、嵌套表、script/style 噪音、语义标签。"""
    from term_atelier.docparse import _read_html

    html = """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>字段字典</title>
<style>table { border: ScriptJunkBorder; }</style>
<script>var tip = "ScriptJunkText";</script></head>
<body><article><h2>销售模块</h2>
<table><thead><tr><th>代码</th><th>中文名</th><th>英文名</th></tr></thead>
<tbody>
<tr><td rowspan="2">FSale</td><td>销售订单号</td><td>Sales Order Number</td></tr>
<tr><td>客户编码</td><td>Customer Code</td></tr>
</tbody></table>
<table><tbody><tr><td>外层左</td><td><table><tbody><tr><td>内层中文</td><td>Inner English</td></tr></tbody></table></td><td>外层右</td></tr></tbody></table>
</article><footer>FooterJunk 页脚</footer></body></html>"""
    f = tmp_path / "manual.html"
    f.write_text(html, encoding="utf-8")
    text = _read_html(f)
    assert "销售订单号 | Sales Order Number" in text
    assert "客户编码 | Customer Code" in text          # rowspan 续行仍相邻可配
    assert "内层中文 | Inner English" in text          # 嵌套表格行不丢
    assert "ScriptJunkText" not in text                # script 内容不进候选
    assert "ScriptJunkBorder" not in text              # style 内容不进候选
    assert "FooterJunk" not in text                    # footer 版权噪音不进候选


def test_read_html_gbk_encoded_dictionary(tmp_path: Path):
    """国产手册常见 GBK/GB2312 导出：解码回退后照样逐行配对。"""
    from term_atelier.docparse import _read_html

    html = ('<html><head><meta charset="gb2312"></head><body>'
            '<table><tr><td>税额</td><td>Tax Amount</td></tr>'
            '<tr><td>价税合计</td><td>Total With Tax</td></tr></table></body></html>')
    f = tmp_path / "gbk_dict.html"
    f.write_bytes(html.encode("gb18030"))
    text = _read_html(f)
    assert "税额 | Tax Amount" in text
    assert "价税合计 | Total With Tax" in text


def test_read_text_gbk_not_mistaken_for_utf16(tmp_path: Path):
    """GBK 字节流会被无 BOM 的 utf-16 意外解码成乱码：utf-16 只认 BOM。"""
    from term_atelier.docparse import _read_text

    html = (
        '<!DOCTYPE html><html lang="zh"><head><meta charset="gb2312"><title>字段字典</title>'
        '<style>.t{border:1px}</style></head><body><table>'
        '<tr><td>采购订单号</td><td>Purchase Order Number</td></tr></table></body></html>'
    )
    f = tmp_path / "gbk_dict.html"
    f.write_bytes(html.encode("gb18030"))
    text = _read_text(f)
    assert "采购订单号" in text
    assert "\u217c" not in text  # ℼ：utf-16 误读的标志性乱码
