"""Deep document content validation, text & bounding-box extraction, and chunking for LAVA RAG.

Enforces strict content-based validation (not filename/extension alone):
- Rejects empty, scanned (no text layer), image-only, corrupted, encrypted, oversized,
  and unsupported/malicious files with exact standardized messages.
- Extracts normalized text bounding boxes (0..1 page ratios) via pdfplumber so the Admin
  Dashboard can accurately draw red highlight borders on the real PDF preview at any zoom.
- Never places bounding boxes on embedded images or non-extracted regions.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import Any, Optional

from core.config import settings

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({"pdf", "docx", "txt", "md"})

ALLOWED_DOC_MIMETYPES: dict[str, set[str]] = {
    "pdf": {"application/pdf", "application/x-pdf"},
    "docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/octet-stream",
        "application/zip",
    },
    "txt": {"text/plain", "application/octet-stream"},
    "md": {"text/markdown", "text/x-markdown", "text/plain", "application/octet-stream"},
}

VALIDATION_MESSAGES: dict[str, str] = {
    "empty_document": "Dokumen kosong dan tidak dapat diproses.",
    "scanned_document": "Dokumen hasil scan belum didukung oleh fitur ini.",
    "image_only": "Dokumen tidak mengandung teks yang dapat diekstraksi.",
    "corrupted_document": "Dokumen rusak atau tidak dapat dibaca.",
    "encrypted_document": "Dokumen dilindungi dan tidak dapat diproses.",
    "unsupported_format": "Format dokumen tidak didukung.",
    "duplicate_document": "Dokumen sudah tersedia dalam sistem.",
    "file_too_large": "Ukuran dokumen melebihi batas maksimal (10 MB).",
    "ok_digital": "Dokumen berhasil diproses dan ditambahkan ke Knowledge Base.",
    "ok_mixed": "Teks dokumen berhasil diproses.",
}

_DISALLOWED_BINARY_PREFIXES: tuple[bytes, ...] = (
    b"MZ",                  # Windows PE / EXE / DLL
    b"\x7fELF",             # Linux ELF executable
    b"\xca\xfe\xba\xbe",    # Mach-O / Java class
    b"\x89PNG\r\n\x1a\n",   # Raw PNG image
    b"\xff\xd8\xff",        # Raw JPEG image
    b"GIF87a",              # Raw GIF
    b"GIF89a",
    b"RIFF",                # WebP / AVI / WAV
    b"BM",                  # BMP
)

_DISALLOWED_TEXT_PREFIXES: tuple[bytes, ...] = (
    b"<!doctype",
    b"<html",
    b"<script",
    b"<?php",
)

_SCANNER_PRODUCER_RE = re.compile(
    r"(?:scan|camscanner|adobe\s*scan|hp\s*scan|epson|canon|brother|xerox|ricoh|"
    r"scannable|genius\s*scan|clearscan|microsoft\s*lens|vflat|tapscanner|imagetopdf|img2pdf)",
    re.IGNORECASE,
)

# OLE2 compound document magic bytes (used by password-protected/encrypted DOCX)
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

# Zip bomb protection for DOCX archives
_MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_MAX_DOCX_ENTRIES = 500


class DocumentValidationError(ValueError):
    """Raised when an uploaded document fails content validation."""

    def __init__(self, code: str, message: Optional[str] = None, *, http_status: int = 422):
        self.code = code
        self.message = message or VALIDATION_MESSAGES.get(code, "Dokumen tidak valid.")
        self.http_status = http_status
        super().__init__(self.message)


@dataclass
class ExtractedLine:
    page: int
    text: str
    # Normalized 0..1 coordinates on the page (None for non-PDF flowing docs)
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 1.0
    y1: float = 1.0


@dataclass
class ExtractedChunkData:
    chunk_index: int
    page_number: int
    char_start: int
    char_end: int
    char_count: int
    word_count: int
    content: str
    cleaned_content: str
    bboxes: list[dict[str, float | int]] = field(default_factory=list)


@dataclass
class ParsedDocumentResult:
    file_type: str
    mime_type: str
    validation_code: str
    success_message: str
    total_pages: int
    pages_with_text: int
    total_images: int
    total_words: int
    total_characters: int
    page_dimensions: list[dict[str, Any]]
    extracted_text: str
    chunks: list[ExtractedChunkData]


def sanitize_document_filename(filename: Optional[str]) -> str:
    """Strip directory traversal, null bytes, and control characters from an uploaded filename."""
    raw = (filename or "dokumen.txt").replace("\x00", "").strip()
    base = raw.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    cleaned = re.sub(r"[^A-Za-z0-9_. -]+", "_", base).strip(" ._")
    if not cleaned:
        return "dokumen.txt"
    return cleaned[:180]


def clean_extracted_text(text: str) -> str:
    """Clean extracted text while preserving paragraph breaks and factual punctuation."""
    if not text:
        return ""
    cleaned = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    # Remove non-printable control characters except newline and tab
    cleaned = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", cleaned)
    # Collapse horizontal spaces per line
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in cleaned.split("\n")]
    # Collapse >2 consecutive blank lines
    out_lines: list[str] = []
    blank_run = 0
    for ln in lines:
        if not ln:
            blank_run += 1
            if blank_run <= 1:
                out_lines.append("")
        else:
            blank_run = 0
            out_lines.append(ln)
    return "\n".join(out_lines).strip()


def _meaningful_char_count(text: str) -> int:
    return len(re.findall(r"[0-9A-Za-zÀ-ÿ]", text or ""))


def _word_count(text: str) -> int:
    return len(re.findall(r"[0-9A-Za-zÀ-ÿ]+", text or ""))


def detect_file_type(filename: str, content_bytes: bytes, mimetype: Optional[str] = None) -> tuple[str, str]:
    """Validate extension, MIME type, and actual binary magic bytes."""
    safe_name = sanitize_document_filename(filename)
    ext = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
    norm_mime = (mimetype or "").split(";", 1)[0].strip().lower()

    if ext not in SUPPORTED_EXTENSIONS:
        raise DocumentValidationError("unsupported_format")

    if len(content_bytes) == 0:
        raise DocumentValidationError("empty_document")

    max_bytes = max(1024, int(settings.MAX_DOCUMENT_UPLOAD_BYTES))
    if len(content_bytes) > max_bytes:
        max_mb = max_bytes / (1024 * 1024)
        raise DocumentValidationError(
            "file_too_large",
            f"Ukuran dokumen melebihi batas maksimal ({max_mb:.0f} MB).",
            http_status=413,
        )

    head = content_bytes[:32]
    head_low = head.lstrip().lower()

    # Block executables & raw images disguised under document extensions
    for bad in _DISALLOWED_BINARY_PREFIXES:
        if head.startswith(bad):
            raise DocumentValidationError("unsupported_format")

    if ext in ("txt", "md"):
        for bad_txt in _DISALLOWED_TEXT_PREFIXES:
            if head_low.startswith(bad_txt):
                raise DocumentValidationError("unsupported_format")
        if b"\x00" in content_bytes[:8192]:
            raise DocumentValidationError("corrupted_document")
        canonical_mime = "text/markdown" if ext == "md" else "text/plain"
        if norm_mime and norm_mime not in ALLOWED_DOC_MIMETYPES[ext]:
            raise DocumentValidationError("unsupported_format")
        return ext, canonical_mime

    if ext == "pdf":
        # PDF must start with %PDF- (allow up to 1024 bytes leading junk per PDF spec only if %PDF- found near start)
        if b"%PDF-" not in content_bytes[:1024]:
            raise DocumentValidationError("corrupted_document")
        if norm_mime and norm_mime not in ALLOWED_DOC_MIMETYPES["pdf"] and norm_mime != "application/octet-stream":
            raise DocumentValidationError("unsupported_format")
        return "pdf", "application/pdf"

    if ext == "docx":
        # Encrypted Office DOCX files are wrapped in OLE2 Compound File Binary format
        if head.startswith(_OLE2_MAGIC):
            raise DocumentValidationError("encrypted_document")
        if not head.startswith(b"PK\x03\x04"):
            raise DocumentValidationError("corrupted_document")
        if norm_mime and norm_mime not in ALLOWED_DOC_MIMETYPES["docx"]:
            raise DocumentValidationError("unsupported_format")
        return "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    raise DocumentValidationError("unsupported_format")


def _merge_line_bboxes(lines: list[ExtractedLine]) -> list[dict[str, float | int]]:
    """Return exact per-line normalized bounding boxes so each stored line gets a crisp red underline.

    Only merges adjacent word segments that sit on the exact same horizontal line;
    never merges separate vertical lines into tall multi-line rectangles.
    """
    if not lines:
        return []
    boxes: list[dict[str, float | int]] = []
    for ln in lines:
        x0 = round(max(0.0, min(1.0, ln.x0)), 5)
        y0 = round(max(0.0, min(1.0, ln.y0)), 5)
        x1 = round(max(x0, min(1.0, ln.x1)), 5)
        y1 = round(max(y0, min(1.0, ln.y1)), 5)
        if x1 - x0 <= 0.001 or y1 - y0 <= 0.001:
            continue
        if (
            boxes
            and boxes[-1]["page"] == ln.page
            # Merge only fragments on the exact same horizontal text line
            and abs(y0 - float(boxes[-1]["y0"])) <= 0.004
            and abs(y1 - float(boxes[-1]["y1"])) <= 0.004
            and (x0 - float(boxes[-1]["x1"])) <= 0.05
        ):
            boxes[-1]["x0"] = round(min(float(boxes[-1]["x0"]), x0), 5)
            boxes[-1]["y0"] = round(min(float(boxes[-1]["y0"]), y0), 5)
            boxes[-1]["x1"] = round(max(float(boxes[-1]["x1"]), x1), 5)
            boxes[-1]["y1"] = round(max(float(boxes[-1]["y1"]), y1), 5)
        else:
            boxes.append({"page": ln.page, "x0": x0, "y0": y0, "x1": x1, "y1": y1})
    return boxes


def _chunk_extracted_lines(
    lines: list[ExtractedLine],
    *,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
) -> list[ExtractedChunkData]:
    """Build overlapping text chunks while preserving exact per-chunk bounding boxes & offsets."""
    target_size = max(200, int(chunk_size or settings.RAG_CHUNK_SIZE_CHARS))
    overlap = max(0, min(target_size // 2, int(chunk_overlap or settings.RAG_CHUNK_OVERLAP_CHARS)))

    non_empty = [ln for ln in lines if clean_extracted_text(ln.text)]
    if not non_empty:
        return []

    # Compute global char offsets for each line
    line_spans: list[tuple[ExtractedLine, int, int]] = []
    cursor = 0
    for ln in non_empty:
        cleaned = clean_extracted_text(ln.text)
        start = cursor
        end = start + len(cleaned)
        line_spans.append((ExtractedLine(ln.page, cleaned, ln.x0, ln.y0, ln.x1, ln.y1), start, end))
        cursor = end + 1  # newline separator

    chunks: list[ExtractedChunkData] = []
    idx = 0
    n = len(line_spans)
    chunk_counter = 0

    while idx < n:
        cur_lines: list[ExtractedLine] = []
        cur_start = line_spans[idx][1]
        cur_end = cur_start
        cur_len = 0
        j = idx

        while j < n:
            ln, l_start, l_end = line_spans[j]
            add_len = len(ln.text) + (1 if cur_lines else 0)
            if cur_lines and cur_len + add_len > target_size:
                break
            cur_lines.append(ln)
            cur_end = l_end
            cur_len += add_len
            j += 1

        # Handle single line longer than target_size by splitting cleanly on word boundaries
        if not cur_lines:
            ln, l_start, l_end = line_spans[j]
            text = ln.text
            sub_pos = 0
            while sub_pos < len(text):
                piece_end = min(len(text), sub_pos + target_size)
                if piece_end < len(text):
                    sp = text.rfind(" ", sub_pos, piece_end)
                    if sp > sub_pos + target_size // 2:
                        piece_end = sp
                piece = text[sub_pos:piece_end].strip()
                if piece:
                    chunks.append(
                        ExtractedChunkData(
                            chunk_index=chunk_counter,
                            page_number=ln.page,
                            char_start=l_start + sub_pos,
                            char_end=l_start + piece_end,
                            char_count=len(piece),
                            word_count=_word_count(piece),
                            content=piece,
                            cleaned_content=piece,
                            bboxes=_merge_line_bboxes([ln]),
                        )
                    )
                    chunk_counter += 1
                if piece_end >= len(text):
                    break
                sub_pos = max(sub_pos + 1, piece_end - overlap)
            idx = j + 1
            continue

        content = "\n".join(ln.text for ln in cur_lines).strip()
        if content:
            primary_page = cur_lines[0].page
            chunks.append(
                ExtractedChunkData(
                    chunk_index=chunk_counter,
                    page_number=primary_page,
                    char_start=cur_start,
                    char_end=cur_end,
                    char_count=len(content),
                    word_count=_word_count(content),
                    content=content,
                    cleaned_content=content,
                    bboxes=_merge_line_bboxes(cur_lines),
                )
            )
            chunk_counter += 1

        if j >= n:
            break

        # Step backwards from j to keep ~overlap characters while always advancing idx
        next_idx = j
        if overlap > 0:
            back_chars = 0
            k = j - 1
            while k > idx and back_chars < overlap:
                back_chars += len(line_spans[k][0].text) + 1
                next_idx = k
                k -= 1
        idx = max(idx + 1, next_idx)

    return chunks


def _parse_pdf(content_bytes: bytes) -> ParsedDocumentResult:
    from pypdf import PdfReader
    import pdfplumber

    # Step 1: Structural & encryption verification using pypdf
    try:
        reader = PdfReader(io.BytesIO(content_bytes))
    except Exception:
        raise DocumentValidationError("corrupted_document")

    if reader.is_encrypted:
        # Even if empty-password decryptable, treat password-protected/encrypted PDFs as protected
        raise DocumentValidationError("encrypted_document")

    metadata_text = ""
    try:
        meta = reader.metadata or {}
        metadata_text = f"{meta.get('/Producer', '')} {meta.get('/Creator', '')}"
    except Exception:
        metadata_text = ""
    has_scanner_metadata = bool(_SCANNER_PRODUCER_RE.search(metadata_text))

    # Step 2: Page-by-page text, bounding-box, and embedded-image analysis using pdfplumber
    extracted_lines: list[ExtractedLine] = []
    page_dimensions: list[dict[str, Any]] = []
    total_images = 0
    pages_with_text = 0
    full_bleed_image_pages = 0

    try:
        with pdfplumber.open(io.BytesIO(content_bytes)) as pdf:
            total_pages = len(pdf.pages)
            if total_pages == 0:
                raise DocumentValidationError("empty_document")

            for p_idx, page in enumerate(pdf.pages, start=1):
                pw = float(page.width or 595.0)
                ph = float(page.height or 842.0)
                page_area = max(1.0, pw * ph)

                # Extract ONLY words (text layer); never include images in bounding boxes
                words = page.extract_words(
                    use_text_flow=True,
                    keep_blank_chars=False,
                    x_tolerance=2,
                    y_tolerance=3,
                ) or []

                # Group words into visual lines sorted top-to-bottom, left-to-right
                grouped_lines: list[list[dict[str, Any]]] = []
                for w in sorted(words, key=lambda item: (round(float(item.get("top", 0.0)), 1), float(item.get("x0", 0.0)))):
                    txt = str(w.get("text") or "").strip()
                    if not txt:
                        continue
                    w_top = float(w.get("top", 0.0))
                    if grouped_lines and abs(w_top - float(grouped_lines[-1][0].get("top", 0.0))) <= 3.5:
                        grouped_lines[-1].append(w)
                    else:
                        grouped_lines.append([w])

                page_text_parts: list[str] = []
                for g in grouped_lines:
                    g_sorted = sorted(g, key=lambda item: float(item.get("x0", 0.0)))
                    line_txt = clean_extracted_text(" ".join(str(item["text"]) for item in g_sorted))
                    if not line_txt:
                        continue
                    lx0 = min(float(item["x0"]) for item in g_sorted) / pw
                    ly0 = min(float(item["top"]) for item in g_sorted) / ph
                    lx1 = max(float(item["x1"]) for item in g_sorted) / pw
                    ly1 = max(float(item["bottom"]) for item in g_sorted) / ph
                    extracted_lines.append(
                        ExtractedLine(page=p_idx, text=line_txt, x0=lx0, y0=ly0, x1=lx1, y1=ly1)
                    )
                    page_text_parts.append(line_txt)

                page_text = "\n".join(page_text_parts).strip()
                page_chars = _meaningful_char_count(page_text)
                if page_chars > 0:
                    pages_with_text += 1

                # Inspect embedded images to detect scanned PDFs vs single-image PDFs
                imgs = page.images or []
                img_count = len(imgs)
                total_images += img_count
                max_img_coverage = 0.0
                for im in imgs:
                    iw = abs(float(im.get("x1", 0.0)) - float(im.get("x0", 0.0)))
                    ih = abs(float(im.get("bottom", 0.0)) - float(im.get("top", 0.0)))
                    cov = (iw * ih) / page_area
                    if cov > max_img_coverage:
                        max_img_coverage = cov
                if img_count > 0 and max_img_coverage >= 0.85:
                    full_bleed_image_pages += 1

                page_dimensions.append({
                    "page": p_idx,
                    "width": round(pw, 2),
                    "height": round(ph, 2),
                    "char_count": page_chars,
                    "image_count": img_count,
                    "has_text": page_chars > 0,
                })
    except DocumentValidationError:
        raise
    except Exception:
        raise DocumentValidationError("corrupted_document")

    full_text = clean_extracted_text("\n".join(ln.text for ln in extracted_lines))
    total_meaningful = _meaningful_char_count(full_text)
    total_words = _word_count(full_text)

    # Content-based validation decision tree
    if total_meaningful < 10 or total_words < 2:
        if total_images == 0:
            raise DocumentValidationError("empty_document")
        # Distinguish scanned PDFs (multi-page scans, scanner producer metadata, or full-bleed page scans)
        # from image-only documents (e.g., 1 embedded picture/photo on a page)
        if has_scanner_metadata or (total_pages >= 2 and full_bleed_image_pages >= 1) or (full_bleed_image_pages >= 1 and total_images >= 2):
            raise DocumentValidationError("scanned_document")
        if full_bleed_image_pages == 1 and total_pages == 1:
            # Single-page document containing only one image -> image_only unless scanner metadata present
            raise DocumentValidationError("image_only")
        raise DocumentValidationError("image_only")

    chunks = _chunk_extracted_lines(extracted_lines)
    if not chunks:
        raise DocumentValidationError("empty_document")

    is_mixed = total_images > 0
    return ParsedDocumentResult(
        file_type="pdf",
        mime_type="application/pdf",
        validation_code="ok_mixed" if is_mixed else "ok_digital",
        success_message=VALIDATION_MESSAGES["ok_mixed" if is_mixed else "ok_digital"],
        total_pages=total_pages,
        pages_with_text=pages_with_text,
        total_images=total_images,
        total_words=total_words,
        total_characters=len(full_text),
        page_dimensions=page_dimensions,
        extracted_text=full_text,
        chunks=chunks,
    )


def _parse_docx(content_bytes: bytes) -> ParsedDocumentResult:
    from docx import Document

    # Zip safety & DOCX structural verification
    try:
        with zipfile.ZipFile(io.BytesIO(content_bytes)) as zf:
            infos = zf.infolist()
            if len(infos) > _MAX_DOCX_ENTRIES:
                raise DocumentValidationError("corrupted_document")
            total_uncompressed = sum(info.file_size for info in infos)
            if total_uncompressed > _MAX_DOCX_UNCOMPRESSED_BYTES:
                raise DocumentValidationError("corrupted_document")
            names = {info.filename for info in infos}
            if "word/document.xml" not in names:
                raise DocumentValidationError("corrupted_document")
            media_images = [
                n for n in names
                if n.startswith("word/media/") and n.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tiff", ".tif"))
            ]
    except DocumentValidationError:
        raise
    except Exception:
        raise DocumentValidationError("corrupted_document")

    try:
        doc = Document(io.BytesIO(content_bytes))
    except Exception:
        raise DocumentValidationError("corrupted_document")

    paragraphs: list[str] = []
    for p in doc.paragraphs:
        txt = clean_extracted_text(p.text)
        if txt:
            paragraphs.append(txt)
    for table in doc.tables:
        for row in table.rows:
            row_txt = clean_extracted_text(" | ".join(c.text.strip() for c in row.cells if c.text.strip()))
            if row_txt:
                paragraphs.append(row_txt)

    total_images = max(len(media_images), len(doc.inline_shapes))
    full_text = clean_extracted_text("\n".join(paragraphs))
    total_meaningful = _meaningful_char_count(full_text)
    total_words = _word_count(full_text)

    if total_meaningful < 10 or total_words < 2:
        if total_images > 0:
            raise DocumentValidationError("image_only")
        raise DocumentValidationError("empty_document")

    # Paginate virtual pages (~2800 chars per page) with proportional vertical bands for red-box visualization
    virtual_page_chars = 2800
    extracted_lines: list[ExtractedLine] = []
    page_char_counts: dict[int, int] = {}
    cur_page = 1
    cur_page_chars = 0
    page_paragraphs: dict[int, list[str]] = {}

    for para in paragraphs:
        if cur_page_chars > 0 and cur_page_chars + len(para) > virtual_page_chars:
            cur_page += 1
            cur_page_chars = 0
        page_paragraphs.setdefault(cur_page, []).append(para)
        cur_page_chars += len(para) + 1
        page_char_counts[cur_page] = cur_page_chars

    total_pages = max(1, cur_page)
    page_dimensions: list[dict[str, Any]] = []
    for p_num in range(1, total_pages + 1):
        p_paras = page_paragraphs.get(p_num, [])
        n_paras = max(1, len(p_paras))
        y_cursor = 0.06
        slot_h = min(0.14, 0.86 / n_paras)
        for para in p_paras:
            y0 = round(y_cursor, 5)
            y1 = round(min(0.96, y_cursor + slot_h * 0.82), 5)
            extracted_lines.append(ExtractedLine(page=p_num, text=para, x0=0.06, y0=y0, x1=0.94, y1=y1))
            y_cursor += slot_h
        page_dimensions.append({
            "page": p_num,
            "width": 595.0,
            "height": 842.0,
            "char_count": _meaningful_char_count("\n".join(p_paras)),
            "image_count": total_images if p_num == 1 else 0,
            "has_text": bool(p_paras),
        })

    chunks = _chunk_extracted_lines(extracted_lines)
    if not chunks:
        raise DocumentValidationError("empty_document")

    is_mixed = total_images > 0
    return ParsedDocumentResult(
        file_type="docx",
        mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        validation_code="ok_mixed" if is_mixed else "ok_digital",
        success_message=VALIDATION_MESSAGES["ok_mixed" if is_mixed else "ok_digital"],
        total_pages=total_pages,
        pages_with_text=sum(1 for pd in page_dimensions if pd["has_text"]),
        total_images=total_images,
        total_words=total_words,
        total_characters=len(full_text),
        page_dimensions=page_dimensions,
        extracted_text=full_text,
        chunks=chunks,
    )


def _parse_text_file(content_bytes: bytes, file_type: str, mime_type: str) -> ParsedDocumentResult:
    try:
        decoded = content_bytes.decode("utf-8")
    except UnicodeDecodeError:
        try:
            decoded = content_bytes.decode("latin-1")
        except Exception:
            raise DocumentValidationError("corrupted_document")

    full_text = clean_extracted_text(decoded)
    total_meaningful = _meaningful_char_count(full_text)
    total_words = _word_count(full_text)

    if total_meaningful < 10 or total_words < 2:
        raise DocumentValidationError("empty_document")

    raw_lines = [ln for ln in full_text.split("\n") if ln.strip()]
    extracted_lines: list[ExtractedLine] = []
    lines_per_page = 35
    total_pages = max(1, (len(raw_lines) + lines_per_page - 1) // lines_per_page)
    page_dimensions: list[dict[str, Any]] = []

    for p_num in range(1, total_pages + 1):
        slice_lines = raw_lines[(p_num - 1) * lines_per_page : p_num * lines_per_page]
        n_ln = max(1, len(slice_lines))
        slot_h = 0.88 / n_ln
        for i, ln in enumerate(slice_lines):
            y0 = round(0.05 + i * slot_h, 5)
            y1 = round(min(0.96, y0 + slot_h * 0.85), 5)
            extracted_lines.append(ExtractedLine(page=p_num, text=ln, x0=0.05, y0=y0, x1=0.95, y1=y1))
        page_dimensions.append({
            "page": p_num,
            "width": 595.0,
            "height": 842.0,
            "char_count": _meaningful_char_count("\n".join(slice_lines)),
            "image_count": 0,
            "has_text": bool(slice_lines),
        })

    chunks = _chunk_extracted_lines(extracted_lines)
    if not chunks:
        raise DocumentValidationError("empty_document")

    return ParsedDocumentResult(
        file_type=file_type,
        mime_type=mime_type,
        validation_code="ok_digital",
        success_message=VALIDATION_MESSAGES["ok_digital"],
        total_pages=total_pages,
        pages_with_text=total_pages,
        total_images=0,
        total_words=total_words,
        total_characters=len(full_text),
        page_dimensions=page_dimensions,
        extracted_text=full_text,
        chunks=chunks,
    )


def validate_and_parse_document(
    filename: str,
    content_bytes: bytes,
    mimetype: Optional[str] = None,
) -> ParsedDocumentResult:
    """Run full content-based validation, text + bbox extraction, and overlapping chunking."""
    file_type, canonical_mime = detect_file_type(filename, content_bytes, mimetype)
    if file_type == "pdf":
        return _parse_pdf(content_bytes)
    if file_type == "docx":
        return _parse_docx(content_bytes)
    return _parse_text_file(content_bytes, file_type, canonical_mime)
