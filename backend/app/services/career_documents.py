"""CA-08 knowledge documents: validation, safe text extraction, cleaning, chunking.

Pipeline (D5/D6, docs/SESSION_HANDOFF_CA-08.md):
  1. validate  - extension allow-list AND content sniffing, size cap, non-empty
  2. extract   - PDF (pypdf), DOCX / PPTX (stdlib zip + XML, bounded), TXT / MD
  3. clean     - Unicode NFKC, control characters, HTML tags, unsafe links
  4. chunk     - configurable size / overlap, never across a page or section
                 boundary, provenance (page, section) kept, duplicates dropped

Everything here is pure (bytes in, data out): no database, no network, so it is
tested offline. Failures raise ``DocumentRejected`` with a short, user-safe
message (never a stack trace or file content).
"""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from xml.etree import ElementTree as ET

ALLOWED_TYPES = ("pdf", "docx", "pptx", "txt", "md")
CATEGORIES = (
    "career_guidance",
    "placement_preparation",
    "resume_guidelines",
    "interview_preparation",
    "skill_guide",
    "course_material",
    "policy",
    "training",
    "other",
)

# Office files are zip archives: bound what we are willing to inflate.
_MAX_ZIP_ENTRIES = 3000
_MAX_ZIP_UNCOMPRESSED = 60 * 1024 * 1024
_MAX_XML_PART = 25 * 1024 * 1024

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


class DocumentRejected(ValueError):
    """The file cannot be accepted or its text cannot be extracted safely."""


@dataclass(frozen=True)
class Segment:
    """A run of text with one provenance (page / slide number and section)."""

    text: str
    page: int | None = None
    section: str | None = None


@dataclass(frozen=True)
class Chunk:
    index: int
    text: str
    page: int | None
    section: str | None
    content_hash: str


@dataclass(frozen=True)
class Extracted:
    segments: list[Segment]
    page_count: int | None
    char_count: int


# --------------------------------------------------------------------------
# 1. validation
# --------------------------------------------------------------------------
def file_type(filename: str) -> str:
    name = (filename or "").strip().lower()
    if "." not in name:
        raise DocumentRejected("The file has no extension. Allowed: PDF, DOCX, PPTX, TXT, MD.")
    ext = name.rsplit(".", 1)[1]
    if ext == "markdown":
        ext = "md"
    if ext not in ALLOWED_TYPES:
        raise DocumentRejected("This file type is not allowed. Allowed: PDF, DOCX, PPTX, TXT, MD.")
    return ext


def validate(filename: str, data: bytes, max_bytes: int) -> str:
    """Return the file type, or raise ``DocumentRejected``."""
    ext = file_type(filename)
    if not data:
        raise DocumentRejected("The file is empty.")
    if len(data) > max_bytes:
        raise DocumentRejected(f"The file is larger than {max_bytes // (1024 * 1024)} MB.")
    head = data[:8]
    if ext == "pdf":
        if not data.lstrip()[:5] == b"%PDF-":
            raise DocumentRejected("The file is not a valid PDF.")
    elif ext in ("docx", "pptx"):
        if not head.startswith(b"PK\x03\x04"):
            raise DocumentRejected(f"The file is not a valid {ext.upper()} document.")
    else:
        if b"\x00" in data[:4096]:
            raise DocumentRejected("The text file contains binary data.")
        if head.startswith((b"MZ", b"\x7fELF", b"PK\x03\x04", b"%PDF")):
            raise DocumentRejected("The text file contains binary data.")
    return ext


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------
# 2. extraction
# --------------------------------------------------------------------------
def extract(ext: str, data: bytes, *, max_pages: int, max_chars: int) -> Extracted:
    if ext == "pdf":
        segments, pages = _extract_pdf(data, max_pages)
    elif ext == "docx":
        segments, pages = _extract_docx(data), None
    elif ext == "pptx":
        segments, pages = _extract_pptx(data, max_pages)
    else:
        segments, pages = _extract_text(data, markdown=(ext == "md")), None
    cleaned = [Segment(clean_text(s.text), s.page, _clean_section(s.section)) for s in segments]
    cleaned = [s for s in cleaned if s.text]
    total = sum(len(s.text) for s in cleaned)
    if total == 0:
        raise DocumentRejected(
            "No readable text was found (scanned images are not supported - upload a text-based file)."
        )
    if total > max_chars:
        raise DocumentRejected(f"The document has more than {max_chars:,} characters of text; split it first.")
    return Extracted(segments=cleaned, page_count=pages, char_count=total)


def _extract_pdf(data: bytes, max_pages: int) -> tuple[list[Segment], int]:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:  # pragma: no cover - declared dependency
        raise DocumentRejected("PDF support is not installed on this server.") from exc
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise DocumentRejected("Password-protected PDFs are not supported.")
        count = len(reader.pages)
        if count > max_pages:
            raise DocumentRejected(f"The PDF has more than {max_pages} pages.")
        segments = []
        for number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                segments.append(Segment(text=text, page=number))
        return segments, count
    except DocumentRejected:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError) as exc:
        raise DocumentRejected("The PDF could not be read (it may be damaged).") from exc
    except Exception as exc:  # noqa: BLE001 - any parser failure is a rejection, never a crash
        raise DocumentRejected("The PDF could not be read (it may be damaged).") from exc


def _open_zip(data: bytes, kind: str) -> zipfile.ZipFile:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise DocumentRejected(f"The file is not a valid {kind} document.") from exc
    infos = zf.infolist()
    if len(infos) > _MAX_ZIP_ENTRIES:
        raise DocumentRejected(f"The {kind} document has too many parts.")
    if sum(i.file_size for i in infos) > _MAX_ZIP_UNCOMPRESSED:
        raise DocumentRejected(f"The {kind} document expands to more than 60 MB.")
    return zf


def _read_xml(zf: zipfile.ZipFile, name: str, kind: str) -> ET.Element:
    info = zf.getinfo(name)
    if info.file_size > _MAX_XML_PART:
        raise DocumentRejected(f"The {kind} document has an oversized part.")
    raw = zf.read(name)
    # Office XML never needs a DTD; refusing one blocks entity-expansion attacks.
    if b"<!DOCTYPE" in raw[:4096].upper() or b"<!ENTITY" in raw.upper():
        raise DocumentRejected(f"The {kind} document contains unsupported XML declarations.")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise DocumentRejected(f"The {kind} document could not be read (it may be damaged).") from exc


def _extract_docx(data: bytes) -> list[Segment]:
    zf = _open_zip(data, "DOCX")
    if "word/document.xml" not in zf.namelist():
        raise DocumentRejected("The file is not a valid DOCX document.")
    root = _read_xml(zf, "word/document.xml", "DOCX")
    segments: list[Segment] = []
    section: str | None = None
    buffer: list[str] = []
    for para in root.iter(f"{_W}p"):
        text = "".join(t.text or "" for t in para.iter(f"{_W}t")).strip()
        if not text:
            continue
        style = para.find(f"{_W}pPr/{_W}pStyle")
        style_val = (style.get(f"{_W}val") or "") if style is not None else ""
        if style_val.lower().startswith(("heading", "title")):
            if buffer:
                segments.append(Segment("\n".join(buffer), None, section))
                buffer = []
            section = text[:200]
            buffer.append(text)
        else:
            buffer.append(text)
    if buffer:
        segments.append(Segment("\n".join(buffer), None, section))
    return segments


def _extract_pptx(data: bytes, max_pages: int) -> tuple[list[Segment], int]:
    zf = _open_zip(data, "PPTX")
    slide_re = re.compile(r"^ppt/slides/slide(\d+)\.xml$")
    slides = sorted(
        ((int(m.group(1)), n) for n in zf.namelist() if (m := slide_re.match(n))),
        key=lambda x: x[0],
    )
    if not slides:
        raise DocumentRejected("The file is not a valid PPTX presentation.")
    if len(slides) > max_pages:
        raise DocumentRejected(f"The presentation has more than {max_pages} slides.")
    segments = []
    for number, name in slides:
        root = _read_xml(zf, name, "PPTX")
        lines = []
        for para in root.iter(f"{_A}p"):
            line = "".join(t.text or "" for t in para.iter(f"{_A}t")).strip()
            if line:
                lines.append(line)
        if lines:
            segments.append(Segment("\n".join(lines), number, f"Slide {number}"))
    return segments, len(slides)


_MD_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")


def _extract_text(data: bytes, *, markdown: bool) -> list[Segment]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp1252")
        except UnicodeDecodeError as exc:
            raise DocumentRejected("The text file is not UTF-8 encoded.") from exc
    if not markdown:
        return [Segment(text)]
    segments: list[Segment] = []
    section: str | None = None
    buffer: list[str] = []
    for line in text.splitlines():
        m = _MD_HEADING.match(line)
        if m:
            if any(b.strip() for b in buffer):
                segments.append(Segment("\n".join(buffer), None, section))
            buffer = [m.group(1)]
            section = m.group(1)[:200]
        else:
            buffer.append(line)
    if any(b.strip() for b in buffer):
        segments.append(Segment("\n".join(buffer), None, section))
    return segments


# --------------------------------------------------------------------------
# 3. cleaning
# --------------------------------------------------------------------------
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏‪-‮⁦-⁩]")
_SCRIPT_STYLE = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.I | re.S)
_HTML_TAG = re.compile(r"</?[A-Za-z][^<>]{0,500}>")
_MD_LINK = re.compile(r"!?\[([^\]]{0,300})\]\(([^)\s]{0,500})(?:\s+\"[^\"]*\")?\)")
_BARE_UNSAFE_URL = re.compile(r"\b(?:javascript|data|vbscript|file):[^\s)]*", re.I)
_SPACES = re.compile(r"[ \t ]+")
_BLANKS = re.compile(r"\n{3,}")


def _link(match: re.Match) -> str:
    label, url = match.group(1).strip(), match.group(2).strip()
    if url.lower().startswith(("http://", "https://")):
        return f"{label} ({url})" if label else url
    return label


def clean_text(text: str) -> str:
    """Normalise extracted text into safe plain text (no markup, no unsafe links)."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _SCRIPT_STYLE.sub(" ", text)
    text = _HTML_TAG.sub(" ", text)
    text = _MD_LINK.sub(_link, text)
    text = _BARE_UNSAFE_URL.sub("[link removed]", text)
    text = _CONTROL.sub("", text)
    # Re-join words hyphenated across PDF line breaks.
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    return _BLANKS.sub("\n\n", "\n".join(lines)).strip()


def _clean_section(section: str | None) -> str | None:
    if not section:
        return None
    s = clean_text(section).replace("\n", " ")
    return s[:200] or None


# --------------------------------------------------------------------------
# 4. chunking
# --------------------------------------------------------------------------
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _pieces(text: str, size: int) -> list[str]:
    """Split into paragraph / sentence pieces no longer than ``size``."""
    out: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if len(para) <= size:
            out.append(para)
            continue
        for sentence in _SENTENCE_END.split(para):
            sentence = sentence.strip()
            while len(sentence) > size:  # a single over-long "sentence": hard cut on a space
                cut = sentence.rfind(" ", 0, size)
                cut = cut if cut > size // 2 else size
                out.append(sentence[:cut].strip())
                sentence = sentence[cut:].strip()
            if sentence:
                out.append(sentence)
    return out


def _overlap_tail(text: str, overlap: int) -> str:
    if overlap <= 0 or len(text) <= overlap:
        return "" if overlap <= 0 else text
    tail = text[-overlap:]
    space = tail.find(" ")
    return tail[space + 1:] if 0 <= space < len(tail) - 1 else tail


def chunk_segments(segments: list[Segment], *, size: int, overlap: int) -> list[Chunk]:
    """Chunk each segment separately (page / section boundaries are kept).

    Overlap is carried only inside one segment. Identical chunks (same normalised
    text) are kept once, so repeated headers/footers are not indexed twice.
    """
    size = max(200, int(size))
    overlap = max(0, min(int(overlap), size // 2))
    chunks: list[Chunk] = []
    seen: set[str] = set()

    def emit(text: str, seg: Segment) -> None:
        text = text.strip()
        if sum(ch.isalnum() for ch in text) < 20:
            return
        digest = hashlib.sha256(" ".join(text.lower().split()).encode("utf-8")).hexdigest()
        if digest in seen:
            return
        seen.add(digest)
        chunks.append(Chunk(len(chunks), text, seg.page, seg.section, digest))

    for seg in segments:
        current = ""
        for piece in _pieces(seg.text, size - overlap if overlap else size):
            candidate = f"{current}\n{piece}" if current else piece
            if len(candidate) <= size:
                current = candidate
                continue
            emit(current, seg)
            tail = _overlap_tail(current, overlap)
            current = f"{tail}\n{piece}" if tail else piece
        if current:
            emit(current, seg)
    return chunks
