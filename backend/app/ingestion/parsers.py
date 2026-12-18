"""Safe document parsers that preserve page / section / row provenance.

Each parser returns a ParsedDocument made of Blocks. Narrative blocks carry the page and
heading they came from; table blocks carry a header and rows, which are also stored as
structured rows for exact matching.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.security.uploads import decode_text


@dataclass
class Block:
    text: str
    page: int | None = None
    section: str | None = None
    is_table: bool = False
    header: list[str] | None = None
    rows: list[list[str]] | None = None
    sheet: str | None = None


@dataclass
class ParsedDocument:
    blocks: list[Block] = field(default_factory=list)
    front_matter: dict[str, Any] = field(default_factory=dict)
    quality: str = "ok"  # ok | poor | needs_ocr
    notes: list[str] = field(default_factory=list)
    page_count: int | None = None


_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
_MD_HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_PAGE_MARK = re.compile(r"^\s*<!--\s*page\s+(\d+)\s*-->\s*$", re.I)
_NUMBERED_HEADING = re.compile(r"^(?:section\s+)?\d+(?:\.\d+)*[.)]?\s+[A-Z][^.]{2,80}$", re.I)


def _looks_like_heading(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 90 or s.endswith((".", ",", ";")):
        return False
    if _NUMBERED_HEADING.match(s):
        return True
    letters = [c for c in s if c.isalpha()]
    return len(letters) >= 4 and all(c.isupper() for c in letters)


def parse_text(data: bytes) -> ParsedDocument:
    """Plain text / markdown. Supports YAML front matter, markdown headings,
    form-feed page breaks and <!-- page N --> markers."""
    text = decode_text(data).replace("\r\n", "\n")
    doc = ParsedDocument()
    m = _FRONT_MATTER.match(text)
    if m:
        try:
            doc.front_matter = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError:
            doc.notes.append("front matter could not be parsed; ignored")
        text = text[m.end():]
    page = 1
    section: str | None = None
    buf: list[str] = []

    def flush() -> None:
        body = "\n".join(buf).strip()
        if body:
            doc.blocks.append(Block(text=body, page=page, section=section))
        buf.clear()

    for raw_line in text.split("\n"):
        parts = raw_line.split("\f")
        for i, line in enumerate(parts):
            if i > 0:
                flush()
                page += 1
            pm = _PAGE_MARK.match(line)
            if pm:
                flush()
                page = int(pm.group(1))
                continue
            hm = _MD_HEADING.match(line)
            if hm:
                flush()
                section = hm.group(2).strip()
                continue
            buf.append(line)
    flush()
    doc.page_count = page
    return doc


def _pdf_pymupdf(data: bytes, min_chars: int) -> ParsedDocument:
    import pymupdf

    doc = ParsedDocument()
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        doc.page_count = pdf.page_count
        meta = pdf.metadata or {}
        if meta.get("title"):
            doc.front_matter.setdefault("pdf_title", meta["title"])
        low_text_pages: list[int] = []
        section: str | None = None
        for pno in range(pdf.page_count):
            page = pdf[pno]
            page_num = pno + 1
            text = page.get_text("text") or ""
            if len(text.strip()) < min_chars:
                low_text_pages.append(page_num)
            # tables first (structured), then narrative
            table_bboxes = []
            try:
                tabs = page.find_tables()
                for t in tabs.tables:
                    rows = [[(c or "").strip() for c in r] for r in t.extract()]
                    rows = [r for r in rows if any(r)]
                    if len(rows) >= 2:
                        table_bboxes.append(t.bbox)
                        doc.blocks.append(
                            Block(text="", page=page_num, section=section, is_table=True, header=rows[0], rows=rows[1:])
                        )
            except Exception:  # noqa: S110 - table detection is best-effort; narrative text is still extracted below
                pass
            buf: list[str] = []
            for block in page.get_text("blocks"):
                x0, y0, x1, y1, btext = block[0], block[1], block[2], block[3], block[4]
                if any(x0 >= bx0 - 1 and y0 >= by0 - 1 and x1 <= bx1 + 1 and y1 <= by1 + 1 for bx0, by0, bx1, by1 in table_bboxes):
                    continue
                for line in (btext or "").splitlines():
                    if _looks_like_heading(line):
                        if buf:
                            doc.blocks.append(Block(text="\n".join(buf).strip(), page=page_num, section=section))
                            buf = []
                        section = line.strip()
                    else:
                        buf.append(line)
            if "".join(buf).strip():
                doc.blocks.append(Block(text="\n".join(buf).strip(), page=page_num, section=section))
        if low_text_pages:
            ratio = len(low_text_pages) / max(pdf.page_count, 1)
            doc.quality = "needs_ocr" if ratio > 0.5 else "poor"
            doc.notes.append(
                f"{len(low_text_pages)} page(s) with little or no extractable text (possibly scanned): {low_text_pages[:20]}. "
                "No local OCR engine is configured; review these pages manually."
            )
    return doc


def _pdf_docling(data: bytes) -> ParsedDocument:  # pragma: no cover - requires prefetched docling models
    from docling.datamodel.base_models import DocumentStream
    from docling.document_converter import DocumentConverter

    result = DocumentConverter().convert(DocumentStream(name="upload.pdf", stream=io.BytesIO(data)))
    d = result.document
    doc = ParsedDocument()
    section = None
    for item, _level in d.iterate_items():
        label = getattr(item, "label", "")
        prov = getattr(item, "prov", None) or []
        page = prov[0].page_no if prov else None
        if str(label).endswith("section_header") or str(label).endswith("title"):
            section = getattr(item, "text", "") or section
        elif hasattr(item, "export_to_dataframe"):
            df = item.export_to_dataframe(doc=d)
            doc.blocks.append(Block(text="", page=page, section=section, is_table=True,
                                    header=[str(c) for c in df.columns], rows=df.astype(str).values.tolist()))
        elif getattr(item, "text", ""):
            doc.blocks.append(Block(text=item.text, page=page, section=section))
    return doc


def parse_pdf(data: bytes, parser: str = "pymupdf", min_chars: int = 40) -> ParsedDocument:
    if parser == "docling":
        try:
            return _pdf_docling(data)
        except Exception as exc:  # fall back, but say so
            doc = _pdf_pymupdf(data, min_chars)
            doc.notes.append(f"Docling unavailable ({type(exc).__name__}); used PyMuPDF.")
            return doc
    return _pdf_pymupdf(data, min_chars)


def parse_html(data: bytes) -> ParsedDocument:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(decode_text(data), "lxml")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "form", "iframe"]):
        tag.decompose()
    doc = ParsedDocument()
    if soup.title and soup.title.string:
        doc.front_matter["html_title"] = soup.title.string.strip()
    section = None
    body = soup.body or soup
    for el in body.find_all(["h1", "h2", "h3", "h4", "p", "li", "table"]):
        if el.name in {"h1", "h2", "h3", "h4"}:
            section = el.get_text(" ", strip=True)
        elif el.name == "table":
            rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])] for tr in el.find_all("tr")]
            rows = [r for r in rows if any(r)]
            if len(rows) >= 2:
                doc.blocks.append(Block(text="", section=section, is_table=True, header=rows[0], rows=rows[1:]))
        else:
            if el.find_parent("table"):
                continue
            txt = el.get_text(" ", strip=True)
            if txt:
                doc.blocks.append(Block(text=txt, section=section))
    return doc


def parse_docx(data: bytes) -> ParsedDocument:
    import docx

    d = docx.Document(io.BytesIO(data))
    doc = ParsedDocument()
    section = None
    buf: list[str] = []
    for p in d.paragraphs:
        style = (p.style.name or "").lower() if p.style is not None else ""
        if style.startswith("heading") or style == "title":
            if buf:
                doc.blocks.append(Block(text="\n".join(buf), section=section))
                buf = []
            section = p.text.strip() or section
        elif p.text.strip():
            buf.append(p.text)
    if buf:
        doc.blocks.append(Block(text="\n".join(buf), section=section))
    for ti, table in enumerate(d.tables):
        rows = [[c.text.strip() for c in r.cells] for r in table.rows]
        rows = [r for r in rows if any(r)]
        if len(rows) >= 2:
            doc.blocks.append(Block(text="", section=f"Table {ti + 1}", is_table=True, header=rows[0], rows=rows[1:]))
    return doc


def parse_csv(data: bytes) -> ParsedDocument:
    import pandas as pd

    df = pd.read_csv(io.StringIO(decode_text(data)), dtype=str, keep_default_na=False)
    return ParsedDocument(blocks=[Block(text="", section="CSV", is_table=True, header=[str(c) for c in df.columns],
                                        rows=df.values.tolist(), sheet="csv")])


def parse_xlsx(data: bytes) -> ParsedDocument:
    import pandas as pd

    sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, dtype=str, engine="openpyxl")
    doc = ParsedDocument()
    for name, df in sheets.items():
        df = df.fillna("")
        doc.blocks.append(Block(text="", section=f"Sheet {name}", is_table=True, header=[str(c) for c in df.columns],
                                rows=df.values.tolist(), sheet=str(name)))
    return doc


def parse_bytes(filename: str, data: bytes, pdf_parser: str = "pymupdf", min_chars: int = 40) -> ParsedDocument:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return parse_pdf(data, pdf_parser, min_chars)
    if ext in {".html", ".htm"}:
        return parse_html(data)
    if ext == ".docx":
        return parse_docx(data)
    if ext == ".csv":
        return parse_csv(data)
    if ext == ".xlsx":
        return parse_xlsx(data)
    if ext in {".txt", ".md", ".835", ".edi"}:
        return parse_text(data)
    raise ValueError(f"No parser for {ext}")
