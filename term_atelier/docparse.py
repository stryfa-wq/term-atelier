"""Extract plain text from arbitrary uploaded files for learning.

Supported: .txt/.md/.csv/.json/.log/.xml/.html (built-in), .xlsx/.xlsm
(openpyxl), .pdf (pypdf), .docx (python-docx), .pptx (python-pptx), .eml/.msg.
Missing optional libraries produce an actionable error rather than crashing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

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
    for encoding in ("utf-8", "utf-8-sig", "utf-16", "gb18030", "big5", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_html(path: Path) -> str:
    text = _read_text(path)
    try:
        from bs4 import BeautifulSoup

        return BeautifulSoup(text, "html.parser").get_text("\n")
    except ImportError:
        return re.sub(r"<[^>]+>", "\n", text)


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
