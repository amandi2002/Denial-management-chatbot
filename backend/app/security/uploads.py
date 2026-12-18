"""Safe handling of uploaded files: allowlisted types, size caps, magic-byte checks,
archive-bomb protection, path-traversal-proof names. Uploaded content is never executed."""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".md": "text/plain",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".835": "application/edi-x12",
    ".edi": "application/edi-x12",
    ".html": "text/html",
    ".htm": "text/html",
}
MAX_ZIP_UNCOMPRESSED = 200 * 1024 * 1024
MAX_ZIP_RATIO = 100
MAX_ZIP_ENTRIES = 5000
_EXECUTABLE_MAGIC = (b"MZ", b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"#!")


class UploadRejected(ValueError):
    pass


@dataclass
class ValidatedUpload:
    safe_name: str
    extension: str
    content_type: str
    size: int
    sha256: str


def safe_filename(name: str) -> str:
    base = Path(name.replace("\\", "/")).name  # drop any directory components
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")
    if not base or base in {".", ".."}:
        raise UploadRejected("Invalid file name.")
    return base[:150]


def _check_zip(data: bytes, required_member: str) -> None:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise UploadRejected("File is not a valid Office Open XML document.") from exc
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise UploadRejected("Archive has too many entries.")
    total = 0
    for info in infos:
        if info.filename.startswith("/") or ".." in Path(info.filename).parts:
            raise UploadRejected("Archive contains unsafe paths.")
        total += info.file_size
        if info.compress_size and info.file_size / max(info.compress_size, 1) > MAX_ZIP_RATIO and info.file_size > 10_000_000:
            raise UploadRejected("Archive compression ratio is suspicious.")
    if total > MAX_ZIP_UNCOMPRESSED:
        raise UploadRejected("Archive expands beyond the allowed size.")
    names = {i.filename for i in infos}
    if not any(n.startswith(required_member) for n in names):
        raise UploadRejected("Office document structure not recognised.")
    if any(n.lower().endswith((".bin", "vbaproject.bin")) for n in names):
        raise UploadRejected("Macro-enabled content is not accepted.")


def validate_upload(filename: str, data: bytes, max_mb: int) -> ValidatedUpload:
    name = safe_filename(filename)
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadRejected(f"File type {ext or '(none)'} is not allowed. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}")
    if not data:
        raise UploadRejected("File is empty.")
    if len(data) > max_mb * 1024 * 1024:
        raise UploadRejected(f"File exceeds the {max_mb} MB limit.")
    if data.startswith(_EXECUTABLE_MAGIC):
        raise UploadRejected("Executable content is not accepted.")
    if ext == ".pdf" and not data.lstrip()[:5] == b"%PDF-":
        raise UploadRejected("File does not look like a PDF.")
    if ext == ".xlsx":
        _check_zip(data, "xl/")
    if ext == ".docx":
        _check_zip(data, "word/")
    if ext in {".csv", ".txt", ".md", ".835", ".edi", ".html", ".htm"}:
        if b"\x00" in data[:8192]:
            raise UploadRejected("Text file contains binary content.")
    return ValidatedUpload(name, ext, ALLOWED_EXTENSIONS[ext], len(data), hashlib.sha256(data).hexdigest())


def decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")
