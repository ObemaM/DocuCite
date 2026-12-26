from __future__ import annotations

import base64
import binascii
import io
import re
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath

import docx
import pypdf

from app.core.config import get_settings
from app.core.errors import ApiError

ALLOWED_EXTS = {".pdf", ".docx", ".md", ".txt"}


@dataclass(frozen=True)
class ParsedDocument:
    body: str
    locations: list[tuple[int, int, int]]
    extractor: str


def location_kind_for_filename(filename: str) -> str:
    return "page" if filename.lower().endswith(".pdf") else "paragraph"


def validate_filename(filename: str) -> tuple[str, str]:
    clean = filename.strip()
    if not clean or len(clean) > 255:
        raise ApiError(422, "invalid_filename", "Некорректная длина имени файла.", field="filename")
    if "/" in clean or "\\" in clean or PurePosixPath(clean).name != clean or PureWindowsPath(clean).name != clean:
        raise ApiError(422, "invalid_filename", "Имя файла не должно содержать путь.", field="filename")
    dot = clean.rfind(".")
    ext = clean[dot:].lower() if dot > 0 else ""
    if ext not in ALLOWED_EXTS:
        raise ApiError(
            415,
            "unsupported_format",
            "Поддерживаются только файлы форматов PDF, DOCX, MD и TXT.",
            field="filename",
            filename=clean,
        )
    return clean, ext


def decode_base64_file(encoded: str, filename: str) -> bytes:
    settings = get_settings()
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ApiError(
            422,
            "invalid_base64",
            "Некорректное содержимое Base64.",
            field="original",
            filename=filename,
        ) from exc
    if len(raw) == 0:
        raise ApiError(422, "empty_file", "Файл не может быть пустым.", field="original", filename=filename)
    if len(raw) > settings.max_file_bytes:
        raise ApiError(
            413,
            "file_too_large",
            "Размер файла превышает допустимый предел 20 МиБ.",
            field="original",
            filename=filename,
        )
    return raw


def _paragraph_locations_from_text(body: str) -> list[tuple[int, int, int]]:
    locations: list[tuple[int, int, int]] = []
    ordinal = 1
    for match in re.finditer(r"(?:[^\n]+(?:\n(?!\n)[^\n]+)*)", body):
        s, e = match.start(), match.end()
        if body[s:e].strip():
            locations.append((ordinal, s, e))
            ordinal += 1
    if not locations and body.strip():
        locations.append((1, 0, len(body)))
    return locations


def _parse_text_bytes(raw: bytes, filename: str, ext: str) -> ParsedDocument:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ApiError(
            415,
            "invalid_encoding",
            "Файлы TXT и MD должны быть в кодировке UTF-8.",
            field="original",
            filename=filename,
        ) from exc
    if text.startswith("\ufeff"):
        text = text[1:]
    body = text.replace("\r\n", "\n").replace("\r", "\n")
    if not body.strip():
        raise ApiError(422, "empty_text", "Извлечённый текст пуст.", field="original", filename=filename)
    locs = _paragraph_locations_from_text(body)
    return ParsedDocument(body=body, locations=locs, extractor=f"utf8-{ext.lstrip('.')}-v1")


def _parse_docx_bytes(raw: bytes, filename: str) -> ParsedDocument:
    try:
        document = docx.Document(io.BytesIO(raw))
    except Exception as exc:
        raise ApiError(
            415,
            "invalid_docx",
            "Не удалось прочитать структуру DOCX.",
            field="original",
            filename=filename,
        ) from exc

    blocks: list[str] = []
    for para in document.paragraphs:
        t = para.text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if t:
            blocks.append(t)
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.replace("\r\n", "\n").replace("\r", "\n").strip() for c in row.cells]
            line = " | ".join(c for c in cells if c)
            if line:
                blocks.append(line)

    if not blocks:
        raise ApiError(422, "empty_text", "В документе DOCX не найден текст.", field="original", filename=filename)

    parts: list[str] = []
    locations: list[tuple[int, int, int]] = []
    cursor = 0
    for idx, block in enumerate(blocks, start=1):
        if parts:
            parts.append("\n\n")
            cursor += 2
        start = cursor
        parts.append(block)
        cursor += len(block)
        locations.append((idx, start, cursor))

    body = "".join(parts)
    return ParsedDocument(body=body, locations=locations, extractor=f"python-docx-{docx.__version__}")


def _parse_pdf_bytes(raw: bytes, filename: str) -> ParsedDocument:
    if not raw.startswith(b"%PDF"):
        raise ApiError(415, "invalid_pdf", "Файл не имеет корректного заголовка PDF.", field="original", filename=filename)
    try:
        reader = pypdf.PdfReader(io.BytesIO(raw))
        page_texts = [
            (page.extract_text() or "").replace("\r\n", "\n").replace("\r", "\n")
            for page in reader.pages
        ]
    except Exception as exc:
        raise ApiError(
            415,
            "invalid_pdf",
            "Не удалось извлечь текст из PDF.",
            field="original",
            filename=filename,
        ) from exc

    if not any(pt.strip() for pt in page_texts):
        raise ApiError(
            422,
            "empty_text",
            "PDF не содержит извлекаемого текстового слоя.",
            field="original",
            filename=filename,
        )

    parts: list[str] = []
    locations: list[tuple[int, int, int]] = []
    cursor = 0
    for idx, pt in enumerate(page_texts, start=1):
        if parts:
            parts.append("\n\n")
            cursor += 2
        start = cursor
        parts.append(pt)
        cursor += len(pt)
        locations.append((idx, start, cursor))

    body = "".join(parts)
    return ParsedDocument(body=body, locations=locations, extractor=f"pypdf-{pypdf.__version__}")


def parse_document(filename: str, raw: bytes) -> ParsedDocument:
    settings = get_settings()
    clean_name, ext = validate_filename(filename)
    if len(raw) == 0:
        raise ApiError(422, "empty_file", "Файл не может быть пустым.", filename=clean_name)
    if len(raw) > settings.max_file_bytes:
        raise ApiError(413, "file_too_large", "Размер файла превышает 20 МиБ.", filename=clean_name)

    if ext in (".txt", ".md"):
        parsed = _parse_text_bytes(raw, clean_name, ext)
    elif ext == ".docx":
        parsed = _parse_docx_bytes(raw, clean_name)
    else:
        parsed = _parse_pdf_bytes(raw, clean_name)

    if len(parsed.body) > settings.max_body_chars:
        raise ApiError(413, "body_too_large", "Длина извлечённого текста превышает 20 млн символов.", filename=clean_name)
    return parsed
