"""Parse supported complaint upload formats and infer their column mappings."""

import csv
import re
from io import BytesIO, StringIO
from typing import Any
from zipfile import BadZipFile

FIELD_ALIASES: dict[str, set[str]] = {
    "text": {
        "complaint",
        "complaint_text",
        "description",
        "details",
        "feedback",
        "review",
        "comment",
        "issue",
        "text",
        "call_notes",
    },
    "latitude": {"latitude", "lat", "y"},
    "longitude": {"longitude", "lon", "lng", "long", "x"},
    "channel": {"channel", "source", "received_via", "complaint_channel"},
    "external_id": {"external_id", "ticket_id", "reference", "reference_id", "id"},
    "reported_at": {"reported_at", "received_at", "date", "datetime", "timestamp"},
    "language_hint": {"language", "language_hint", "lang"},
}

SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xlsm", ".pdf"}
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_IMPORT_ROWS = 5000


def _normalize_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _rows_from_csv(content: bytes) -> tuple[list[str], list[list[Any]]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV must be UTF-8 encoded.") from exc
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(StringIO(text), dialect))
    return _table_from_rows(rows)


def _table_from_rows(rows: list[list[Any]]) -> tuple[list[str], list[list[Any]]]:
    rows = [row for row in rows if any(str(cell or "").strip() for cell in row)]
    if len(rows) < 2:
        raise ValueError("The file must contain a header row and at least one data row.")
    headers = [str(cell or "").strip() for cell in rows[0]]
    if not any(headers):
        raise ValueError("The first row must contain column headers.")
    width = len(headers)
    data = [list(row[:width]) + [None] * max(0, width - len(row)) for row in rows[1:]]
    return headers, data


def _rows_from_excel(content: bytes) -> tuple[list[str], list[list[Any]]]:
    try:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError as exc:
        raise RuntimeError("Excel upload support is not installed.") from exc
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except (InvalidFileException, BadZipFile, OSError, KeyError) as exc:
        raise ValueError("Could not read the Excel workbook.") from exc
    sheet = workbook.active
    rows = []
    for index, row in enumerate(sheet.iter_rows(values_only=True)):
        if index > MAX_IMPORT_ROWS:
            workbook.close()
            raise ValueError(f"Upload exceeds the {MAX_IMPORT_ROWS} row limit.")
        rows.append(list(row))
    workbook.close()
    return _table_from_rows(rows)


def _split_pdf_line(line: str) -> list[str]:
    return [cell.strip() for cell in re.split(r"\t+|\s{2,}|\s*\|\s*", line.strip()) if cell.strip()]


def _rows_from_pdf(content: bytes) -> tuple[list[str], list[list[Any]]]:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:
        raise RuntimeError("PDF upload support is not installed.") from exc

    try:
        reader = PdfReader(BytesIO(content))
        lines: list[str] = []
        for page in reader.pages:
            text = page.extract_text() or ""
            lines.extend(line for line in text.splitlines() if line.strip())
    except (PdfReadError, OSError, ValueError) as exc:
        raise ValueError("Could not read the PDF file.") from exc

    header_index = None
    headers: list[str] = []
    for index, line in enumerate(lines):
        parts = _split_pdf_line(line)
        normalized = {_normalize_header(part) for part in parts}
        recognized = sum(
            1 for aliases in FIELD_ALIASES.values() if normalized.intersection(aliases)
        )
        if len(parts) >= 2 and recognized >= 2:
            header_index = index
            headers = parts
            break
    if header_index is None:
        raise ValueError(
            "Could not find a text-based table header in this PDF. "
            "Scanned/image PDFs are not supported; use a selectable-text table or Excel/CSV."
        )

    data: list[list[Any]] = []
    for line in lines[header_index + 1 :]:
        values = _split_pdf_line(line)
        if len(values) >= 2:
            data.append(values[: len(headers)] + [None] * max(0, len(headers) - len(values)))
    return _table_from_rows([headers, *data])


def parse_upload(filename: str, content: bytes) -> tuple[list[str], list[list[Any]]]:
    """Parse CSV, XLSX/XLSM, or a selectable-text PDF table."""
    if not content:
        raise ValueError("The uploaded file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Upload exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")

    extension = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError("Supported file types are CSV, XLSX, XLSM, and text-based PDF.")
    if extension == ".csv":
        headers, rows = _rows_from_csv(content)
    elif extension in {".xlsx", ".xlsm"}:
        headers, rows = _rows_from_excel(content)
    else:
        headers, rows = _rows_from_pdf(content)

    if len(rows) > MAX_IMPORT_ROWS:
        raise ValueError(f"Upload exceeds the {MAX_IMPORT_ROWS} row limit.")
    return headers, rows


def infer_mapping(headers: list[str]) -> dict[str, str | None]:
    """Infer canonical complaint fields from common header names."""
    mapping: dict[str, str | None] = {}
    for field, aliases in FIELD_ALIASES.items():
        mapping[field] = next(
            (header for header in headers if _normalize_header(header) in aliases),
            None,
        )
    return mapping
