from __future__ import annotations

import logging
import re
import unicodedata
import zipfile
from functools import lru_cache
from io import BytesIO
import json

from bs4 import BeautifulSoup
import docx
import fitz  # pymupdf
from PIL import Image
import pandas as pd
import pdfplumber
from pptx import Presentation
import requests
from lxml import etree

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# ── Text normalization ─────────────────────────────────────────────────────────

_LIGATURES = str.maketrans({
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl",
    "ﬃ": "ffi", "ﬄ": "ffl",
    "­": "",    # soft hyphen
    " ": " ",   # non-breaking space
})

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_BROKEN_HYPHEN_RE = re.compile(r"(\w)-\n(\w)")


def _normalize_text(text: str) -> str:
    """Normalize Unicode, fix ligatures, remove control chars, clean whitespace."""
    text = unicodedata.normalize("NFC", text)
    text = text.translate(_LIGATURES)
    text = _CTRL_RE.sub("", text)
    text = _BROKEN_HYPHEN_RE.sub(r"\1\2", text)
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    return text.strip()


@lru_cache(maxsize=1)
def _get_paddle_ocr():
    from paddleocr import PaddleOCR
    return PaddleOCR(use_angle_cls=True, lang="en", use_gpu=False)


def _extract_ocr_lines(result) -> list[str]:
    lines: list[str] = []
    for block in (result or []):
        for item in (block or []):
            if item and len(item) > 1 and item[1]:
                lines.append(item[1][0])
    return lines


def _ocr_image(image_bytes: bytes) -> str:
    try:
        import numpy as np
        ocr = _get_paddle_ocr()
        img = Image.open(BytesIO(image_bytes)).convert("RGB")
        # Improve OCR quality for screenshots/scans with tiny text.
        w, h = img.size
        if min(w, h) < 1400:
            scale = max(1.0, 1400 / float(min(w, h)))
            img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
        img = img.convert("L").point(lambda p: 255 if p > 165 else 0).convert("RGB")
        image_np = np.array(img)
        return "\n".join(_extract_ocr_lines(ocr.ocr(image_np)))
    except Exception as exc:
        logger.warning("PaddleOCR failed (%s): %s", type(exc).__name__, exc)
        return ""


def parse_pdf(content: bytes) -> str:
    """Return full PDF text as a single string (used by non-page-aware callers)."""
    pages = parse_pdf_pages(content)
    return "\n\n".join(text for _, text in pages if text)


def parse_pdf_pages(content: bytes) -> list[tuple[int, str]]:
    """
    Return list of (1-based page_number, normalized_text) for each PDF page.

    Strategy per page:
      1. Extract text with pdfplumber.
      2. If extracted text is below the OCR threshold (scanned / image-only page),
         render that page at 200 dpi and run PaddleOCR.
      3. Normalize the result before returning.
    """
    settings = get_settings()
    threshold = settings.pdf_ocr_threshold

    pages: list[tuple[int, str]] = []
    ocr_needed: list[tuple[int, bytes]] = []

    with pdfplumber.open(BytesIO(content)) as pdf:
        for i, page in enumerate(pdf.pages):
            raw = page.extract_text() or ""
            if len(raw.strip()) >= threshold:
                pages.append((i + 1, _normalize_text(raw)))
            else:
                pages.append((i + 1, ""))
                ocr_needed.append((i, i + 1))   # (fitz_index, page_num)

    if ocr_needed:
        doc = fitz.open(stream=content, filetype="pdf")
        for fitz_idx, page_num in ocr_needed:
            pix = doc[fitz_idx].get_pixmap(dpi=200)
            ocr_text = _ocr_image(pix.tobytes("png"))
            if ocr_text:
                pages[fitz_idx] = (page_num, _normalize_text(ocr_text))

    return pages


def _docx_para_text(element, doc) -> str:
    import docx.text.paragraph as _para
    para = _para.Paragraph(element, doc)
    text = para.text.strip()
    if not text:
        return ""
    style = para.style.name if para.style else ""
    if style.startswith("Heading"):
        try:
            level = min(int(style.split()[-1]), 6)
        except ValueError:
            level = 1
        return "#" * level + " " + text
    return text


def _docx_table_rows(element, doc) -> list[str]:
    import docx.table as _tbl
    rows: list[str] = []
    for row in _tbl.Table(element, doc).rows:
        row_text = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
        if row_text:
            rows.append(row_text)
    return rows


def parse_docx(content: bytes) -> str:
    d = docx.Document(BytesIO(content))
    parts: list[str] = []
    for element in d.element.body:
        tag = element.tag.split("}")[-1] if "}" in element.tag else element.tag
        if tag == "p":
            text = _docx_para_text(element, d)
            if text:
                parts.append(text)
        elif tag == "tbl":
            parts.extend(_docx_table_rows(element, d))
    return "\n".join(parts)


def _pptx_shape_texts(shape) -> list[str]:
    texts: list[str] = []
    if shape.has_text_frame:
        for para in shape.text_frame.paragraphs:
            text = para.text.strip()
            if text:
                texts.append(text)
    if shape.has_table:
        for row in shape.table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_text:
                texts.append(row_text)
    return texts


def parse_pptx(content: bytes) -> str:
    prs = Presentation(BytesIO(content))
    slides: list[str] = []
    for slide_num, slide in enumerate(prs.slides, 1):
        parts: list[str] = [f"--- Slide {slide_num} ---"]
        for shape in slide.shapes:
            parts.extend(_pptx_shape_texts(shape))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                parts.append(f"[Speaker Notes: {notes}]")
        slides.append("\n".join(p for p in parts if p))
    return "\n\n".join(slides)


def parse_csv(content: bytes) -> str:
    df = pd.read_csv(BytesIO(content))
    return df.to_csv(index=False)


def parse_xlsx(content: bytes) -> str:
    xl = pd.ExcelFile(BytesIO(content), engine="openpyxl")
    parts: list[str] = []
    for sheet in xl.sheet_names:
        df = xl.parse(sheet)
        parts.append(f"=== Sheet: {sheet} ===\n{df.to_csv(index=False)}")
    return "\n\n".join(parts)


def parse_xls(content: bytes) -> str:
    xl = pd.ExcelFile(BytesIO(content), engine="xlrd")
    parts: list[str] = []
    for sheet in xl.sheet_names:
        df = xl.parse(sheet)
        parts.append(f"=== Sheet: {sheet} ===\n{df.to_csv(index=False)}")
    return "\n\n".join(parts)


def parse_html(content: bytes) -> str:
    soup = BeautifulSoup(content, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())


def parse_json(content: bytes) -> str:
    data = json.loads(content.decode("utf-8"))
    return json.dumps(data, indent=2, ensure_ascii=True)


def parse_xml(content: bytes) -> str:
    root = etree.fromstring(content)
    return etree.tostring(root, pretty_print=True, encoding="unicode")


def parse_image(content: bytes) -> str:
    return _ocr_image(content)


def parse_gif(content: bytes) -> str:
    img = Image.open(BytesIO(content))
    frames: list[str] = []
    for frame in range(getattr(img, "n_frames", 1)):
        img.seek(frame)
        buf = BytesIO()
        img.copy().convert("RGB").save(buf, format="PNG")
        text = _ocr_image(buf.getvalue())
        if text:
            frames.append(text)
    return "\n".join(frames)


_URL_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

_NOISE_TAGS = [
    "script", "style", "noscript", "nav", "footer", "header",
    "aside", "figure", "figcaption", "form", "button",
]
_CONTENT_ID_RE = re.compile(r"\b(content|main|article|body|post|entry|text)\b", re.I)
_CONTENT_CLASS_RE = re.compile(r"\b(content|main|article|post|entry|text|mw-parser-output)\b", re.I)
_MULTI_NL_RE = re.compile(r"\n{3,}")


def parse_url(url: str) -> str:
    res = requests.get(url, timeout=20, headers=_URL_HEADERS)
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "lxml")

    for tag in soup(_NOISE_TAGS):
        tag.decompose()

    # Prefer a focused content container, but fall back to full body if sparse.
    main = (
        soup.find("main")
        or soup.find("article")
        or soup.find(id=_CONTENT_ID_RE)
        or soup.find(class_=_CONTENT_CLASS_RE)
        or soup.body
        or soup
    )

    lines: list[str] = []
    seen: set[str] = set()
    for elem in main.find_all(
        ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre", "blockquote", "td", "th", "dt", "dd", "caption", "summary"]
    ):
        text = elem.get_text(" ", strip=True)
        if len(text) < 3:
            continue
        key = " ".join(text.lower().split())[:220]
        if key in seen:
            continue
        seen.add(key)
        tag_name = elem.name
        if tag_name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            lines.append("\n" + "#" * int(tag_name[1]) + " " + text)
        elif tag_name in ("pre", "blockquote"):
            lines.append("\n```\n" + text + "\n```")
        elif tag_name == "li":
            lines.append("- " + text)
        else:
            lines.append(text)

    text = _MULTI_NL_RE.sub("\n\n", "\n".join(lines)).strip()
    if len(text) < 1200 and soup.body:
        fallback = "\n".join(line.strip() for line in soup.body.get_text("\n").splitlines() if line.strip())
        if len(fallback) > len(text):
            text = fallback
    return text


_SUPPORTED_EXTENSIONS = {
    ".pdf", ".docx", ".doc", ".pptx", ".ppt", ".xlsx", ".xls",
    ".csv", ".html", ".htm", ".json", ".xml", ".gif",
    ".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp",
    ".txt", ".md",
}


def parse_zip(content: bytes) -> str:
    """Extract and parse all supported files inside a ZIP archive."""
    parts: list[str] = []
    try:
        with zipfile.ZipFile(BytesIO(content)) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                name = info.filename
                ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
                if ext not in _SUPPORTED_EXTENSIONS:
                    continue
                try:
                    file_bytes = zf.read(name)
                    text = parse_bytes(file_bytes, name)
                    if text.strip():
                        parts.append(f"=== File: {name} ===\n{text}")
                except Exception as exc:
                    logger.warning("ZIP member parse failed (%s): %s", name, exc)
    except zipfile.BadZipFile as exc:
        logger.warning("Bad ZIP file: %s", exc)
    return "\n\n".join(parts)


_EXT_PARSERS: list[tuple[tuple[str, ...], object]] = [
    ((".zip",), parse_zip),
    ((".pdf",), parse_pdf),
    ((".docx", ".doc"), parse_docx),
    ((".pptx", ".ppt"), parse_pptx),
    ((".xlsx",), parse_xlsx),
    ((".xls",), parse_xls),
    ((".csv",), parse_csv),
    ((".html", ".htm"), parse_html),
    ((".json",), parse_json),
    ((".xml",), parse_xml),
    ((".gif",), parse_gif),
    ((".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"), parse_image),
]

_CTYPE_PARSERS: list[tuple[str, object]] = [
    ("pdf", parse_pdf),
    ("zip", parse_zip),
    ("spreadsheetml", parse_xlsx),
    ("ms-excel", parse_xls),
    ("csv", parse_csv),
    ("html", parse_html),
    ("json", parse_json),
    ("xml", parse_xml),
    ("gif", parse_gif),
    ("image/", parse_image),
]


def parse_bytes(content: bytes, filename: str, content_type: str | None = None) -> str:
    lower = filename.lower()
    for exts, parser in _EXT_PARSERS:
        if any(lower.endswith(e) for e in exts):
            return parser(content)  # type: ignore[operator]

    ctype = (content_type or "").lower()
    for fragment, parser in _CTYPE_PARSERS:
        if fragment in ctype:
            return parser(content)  # type: ignore[operator]

    return content.decode("utf-8", errors="ignore")
