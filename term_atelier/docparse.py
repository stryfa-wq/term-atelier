"""Extract plain text from arbitrary uploaded files for learning.

Supported: .txt/.md/.csv/.json/.log/.xml/.html (built-in), .xlsx/.xlsm
(openpyxl), .pdf (pypdf), .docx (python-docx), .pptx (python-pptx), .eml/.msg.
Missing optional libraries produce an actionable error rather than crashing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 8 * 1024 * 1024  # 8 MB, generous for an ERP manual excerpt

_TEXT_SUFFIXES = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl",
    ".log", ".xml", ".yaml", ".yml", ".ini", ".cfg", ".py", ".js",
    ".sql", ".rtf", ".eml",
}


class DocumentParseError(ValueError):
    """Raised when a file cannot be read or converted to text."""


def supported_extensions() -> list[str]:
    return sorted(
        _TEXT_SUFFIXES
        | {".pdf", ".docx", ".xlsx", ".xlsm", ".pptx", ".html", ".htm"}
    )


def parse_document(
    path: Path, filename: str | None = None, max_bytes: int | None = None,
) -> str:
    """Return text content from a file on disk."""
    path = Path(path)
    limit = max_bytes if max_bytes and max_bytes > 0 else MAX_FILE_BYTES
    if not path.is_file():
        raise DocumentParseError(f"文件不存在：{path.name}")
    if path.stat().st_size > limit:
        raise DocumentParseError(
            f"文件超过 {limit // 1024 // 1024} MB，请截取需要的片段再导入（可在设置里调大上限）"
        )
    name = (filename or path.name).lower()
    suffix = Path(name).suffix
    try:
        if suffix in _TEXT_SUFFIXES:
            return _read_text(path)
        if suffix in {".html", ".htm", ".xml"}:
            return _read_html(path)
        if suffix in {".xlsx", ".xlsm"}:
            return _read_xlsx(path)
        if suffix == ".pdf":
            return _read_pdf(path)
        if suffix == ".docx":
            return _read_docx(path)
        if suffix == ".pptx":
            return _read_pptx(path)
    except DocumentParseError:
        raise
    except ImportError as exc:
        raise DocumentParseError(
            f"解析 {suffix} 需要额外依赖（{exc}）。请运行 uv pip install pypdf python-docx python-pptx，"
            "或把文件内容复制成 .txt 再导入。"
        ) from exc
    except Exception as exc:  # noqa: BLE001 - offer actionable fallback
        raise DocumentParseError(f"无法解析 {suffix} 文件：{type(exc).__name__}: {exc}") from exc
    raise DocumentParseError(
        f"暂不支持 {suffix or '无扩展名'} 文件；支持：{', '.join(supported_extensions())}"
    )


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    # UTF-16 只在有 BOM 时尝试：GBK 字节流常被无 BOM 的 utf-16 意外解码成乱码
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "big5", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_html(path: Path) -> str:
    text = _read_text(path)
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return re.sub(r"<[^>]+>", "\n", text)
    soup = BeautifulSoup(text, "html.parser")
    # 真实 HTML5 手册：先剥掉脚本/样式/模板/图标，避免 JS、CSS 文本混进候选
    # nav/footer 是导航与版权噪音，一并剥掉（article 内的 header 可能是标题，保留）
    for junk in soup(["script", "style", "noscript", "template", "svg", "nav", "footer"]):
        junk.decompose()
    # 表格按行拼成 "a | b | c"：中英对照表（帮助手册/数字字典）保住配对关系，
    # 学习页的规则抽取才能逐行配对
    for table in soup.find_all("table"):
        rows: list[str] = []
        for tr in table.find_all("tr"):
            cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
            if any(cells):
                rows.append(" | ".join(cells))
        table.replace_with("\n" + "\n".join(rows) + "\n")
    return soup.get_text("\n")


def _read_xlsx(path: Path) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    lines: list[str] = []
    for ws in wb.worksheets:
        lines.append(f"# Sheet: {ws.title}")
        for row in ws.iter_rows(values_only=True):
            values = [str(v).strip() for v in row if v is not None and str(v).strip()]
            if values:
                lines.append(" | ".join(values))
    wb.close()
    return "\n".join(lines)


def _read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _read_docx(path: Path) -> str:
    from docx import Document as DocxDocument

    doc = DocxDocument(str(path))
    lines = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                lines.append(" | ".join(cells))
    return "\n".join(lines)


def _read_pptx(path: Path) -> str:
    from pptx import Presentation

    prs = Presentation(str(path))
    lines: list[str] = []
    for slide_index, slide in enumerate(prs.slides, start=1):
        lines.append(f"# Slide {slide_index}")
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    value = "".join(run.text for run in para.runs).strip()
                    if value:
                        lines.append(value)
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if cells:
                        lines.append(" | ".join(cells))
    return "\n".join(lines)


# --------------------------------------------------------------- segments
# 原格式导出需要「可回填的段落」：每段带定位信息，翻译后按原文件写回。
# 只有 docx / xlsx / pptx 能保留格式；txt / md / 其他格式走纯文本拼装。

EXPORTABLE_SUFFIXES = {".docx", ".xlsx", ".xlsm", ".pptx"}


def parse_segments(path: Path, filename: str | None = None) -> list[dict[str, Any]]:
    """Return ordered translatable segments with locators for format-preserving export.

    Each segment: {"id": "p:12" | "t:0:2:1" | "s:3:c:1" | "sl:2:p:0:1",
                   "text": "...", "kind": "paragraph" | "cell" | "slide"}
    Segments without any letter (numbers, punctuation, icons) are skipped.
    """
    path = Path(path)
    name = (filename or path.name).lower()
    suffix = Path(name).suffix
    if not path.is_file():
        raise DocumentParseError(f"文件不存在：{path.name}")
    try:
        if suffix == ".docx":
            return _docx_segments(path)
        if suffix in {".xlsx", ".xlsm"}:
            return _xlsx_segments(path)
        if suffix == ".pptx":
            return _pptx_segments(path)
        return _text_segments(_read_text(path))
    except DocumentParseError:
        raise
    except ImportError as exc:
        raise DocumentParseError(
            f"解析 {suffix} 需要额外依赖（{exc}）。请运行 uv pip install python-docx openpyxl python-pptx"
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise DocumentParseError(f"无法解析 {suffix} 文件：{type(exc).__name__}: {exc}") from exc


def _has_words(text: str) -> bool:
    return any(ch.isalpha() for ch in text)


def _text_segments(text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for index, para in enumerate(re.split(r"\n{2,}", text.replace("\r\n", "\n"))):
        value = para.strip()
        if value and _has_words(value):
            out.append({"id": f"p:{index}", "text": value, "kind": "paragraph"})
    return out


def _docx_segments(path: Path) -> list[dict[str, Any]]:
    from docx import Document as DocxDocument

    doc = DocxDocument(str(path))
    out: list[dict[str, Any]] = []
    for index, para in enumerate(doc.paragraphs):
        value = para.text.strip()
        if value and _has_words(value):
            out.append({"id": f"p:{index}", "text": value, "kind": "paragraph"})
    for t_index, table in enumerate(doc.tables):
        for r_index, row in enumerate(table.rows):
            for c_index, cell in enumerate(row.cells):
                value = cell.text.strip()
                if value and _has_words(value):
                    out.append({"id": f"t:{t_index}:{r_index}:{c_index}", "text": value, "kind": "cell"})
    return out


def _xlsx_segments(path: Path) -> list[dict[str, Any]]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=False, data_only=True)
    out: list[dict[str, Any]] = []
    for s_index, ws in enumerate(wb.worksheets):
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    value = cell.value.strip()
                    if value and _has_words(value):
                        out.append({"id": f"s:{s_index}:c:{cell.coordinate}", "text": value, "kind": "cell"})
    wb.close()
    return out


def _pptx_segments(path: Path) -> list[dict[str, Any]]:
    from pptx import Presentation

    prs = Presentation(str(path))
    out: list[dict[str, Any]] = []
    for s_index, slide in enumerate(prs.slides):
        for sh_index, shape in enumerate(slide.shapes):
            if shape.has_text_frame:
                for p_index, para in enumerate(shape.text_frame.paragraphs):
                    value = "".join(run.text for run in para.runs).strip()
                    if value and _has_words(value):
                        out.append({"id": f"sl:{s_index}:p:{sh_index}:{p_index}", "text": value, "kind": "slide"})
            if getattr(shape, "has_table", False):
                for r_index, row in enumerate(shape.table.rows):
                    for c_index, cell in enumerate(row.cells):
                        value = cell.text.strip()
                        if value and _has_words(value):
                            out.append({"id": f"sl:{s_index}:t:{sh_index}:{r_index}:{c_index}", "text": value, "kind": "cell"})
    return out


def _set_paragraph_text(paragraph, text: str) -> None:
    """Replace paragraph text while keeping the first text run's formatting.

    Runs that hold inline pictures (w:drawing / w:pict / w:object) are left
    untouched, so images embedded inside a translated paragraph survive the
    write-back; only the textual runs are replaced.
    """
    def _is_image(run) -> bool:
        return bool(run._element.xpath('.//w:drawing | .//w:pict | .//w:object'))

    text_runs = [run for run in paragraph.runs if not _is_image(run)]
    if not text_runs:
        paragraph.add_run(text)
        return
    text_runs[0].text = text
    for run in text_runs[1:]:
        run._element.getparent().remove(run._element)


def export_translated(
    source: Path, filename: str, translations: dict[str, str], out_path: Path
) -> Path:
    """Write ``source`` back with translated segments (format preserving).

    ``translations`` maps segment id → translated text.  Segments not present in
    the map keep their original text.  Supported: docx / xlsx / pptx.
    """
    source = Path(source)
    name = (filename or source.name).lower()
    suffix = Path(name).suffix
    out_path = Path(out_path)
    if suffix == ".docx":
        from docx import Document as DocxDocument

        doc = DocxDocument(str(source))
        for index, para in enumerate(doc.paragraphs):
            value = para.text.strip()
            new = translations.get(f"p:{index}")
            if new and value and _has_words(value):
                _set_paragraph_text(para, new)
        for t_index, table in enumerate(doc.tables):
            for r_index, row in enumerate(table.rows):
                for c_index, cell in enumerate(row.cells):
                    new = translations.get(f"t:{t_index}:{r_index}:{c_index}")
                    if new and cell.text.strip():
                        paragraphs = cell.paragraphs
                        if paragraphs:
                            _set_paragraph_text(paragraphs[0], new)
                            for extra in paragraphs[1:]:
                                extra._element.getparent().remove(extra._element)
        doc.save(str(out_path))
        return out_path
    if suffix in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        wb = load_workbook(source)
        for s_index, ws in enumerate(wb.worksheets):
            for row in ws.iter_rows():
                for cell in row:
                    new = translations.get(f"s:{s_index}:c:{cell.coordinate}")
                    if new and isinstance(cell.value, str) and cell.value.strip():
                        cell.value = new
        wb.save(str(out_path))
        return out_path
    if suffix == ".pptx":
        from pptx import Presentation

        prs = Presentation(str(source))
        for s_index, slide in enumerate(prs.slides):
            for sh_index, shape in enumerate(slide.shapes):
                if shape.has_text_frame:
                    for p_index, para in enumerate(shape.text_frame.paragraphs):
                        new = translations.get(f"sl:{s_index}:p:{sh_index}:{p_index}")
                        if new:
                            runs = para.runs
                            if runs:
                                runs[0].text = new
                                for run in runs[1:]:
                                    run._element.getparent().remove(run._element)
                            else:
                                para.add_run().text = new
                if getattr(shape, "has_table", False):
                    for r_index, row in enumerate(shape.table.rows):
                        for c_index, cell in enumerate(row.cells):
                            new = translations.get(f"sl:{s_index}:t:{sh_index}:{r_index}:{c_index}")
                            if new and cell.text.strip():
                                paragraphs = cell.text_frame.paragraphs
                                if paragraphs:
                                    runs = paragraphs[0].runs
                                    if runs:
                                        runs[0].text = new
                                        for run in runs[1:]:
                                            run._element.getparent().remove(run._element)
                                    else:
                                        paragraphs[0].add_run().text = new
        prs.save(str(out_path))
        return out_path
    raise DocumentParseError(f"{suffix or '该格式'} 不支持原格式导出（支持 docx / xlsx / pptx）")
