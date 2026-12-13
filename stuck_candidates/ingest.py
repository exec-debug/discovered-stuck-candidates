"""CSV bytes -> SourceRows, with every oddity recorded as an Issue.

Only problems that make the whole file unusable raise InputError (not a CSV, a required
column missing, the same column twice). Everything else becomes a warning on its row.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from .config import FIELDS, Config, normalize_label
from .models import INFO, WARNING, Issue, SourceRow

csv.field_size_limit(16 * 1024 * 1024)   # never crash on a huge cell; a warning covers it

FIELD_LABELS = {
    "candidate_name": "Candidate Name",
    "email": "Email",
    "job_title": "Job Title",
    "hiring_manager": "Hiring Manager",
    "status": "Status",
    "status_date": "Status Date",
    "assessment_score": "Assessment Score",
}


class InputError(ValueError):
    """The file cannot be read as a candidate export. The message is shown to the user as-is."""


@dataclass
class IngestResult:
    rows: list[SourceRow] = field(default_factory=list)
    blank_lines: list[int] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    columns_used: dict[str, str] = field(default_factory=dict)
    ignored_columns: list[str] = field(default_factory=list)
    encoding: str = "utf-8"

    @property
    def total_rows(self) -> int:
        return len(self.rows) + len(self.blank_lines)


def decode(data: bytes) -> tuple[str, str, Issue | None]:
    if data.startswith(b"PK\x03\x04") or data.startswith(b"\xd0\xcf\x11\xe0"):
        raise InputError("This looks like an Excel workbook, not a CSV. In Excel choose "
                         "File > Save As > CSV (Comma delimited), then use that file.")
    if data.startswith(b"%PDF"):
        raise InputError("This is a PDF, not a CSV export. Export the applicants from Discovered as CSV.")
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace"), "utf-8 (with BOM)", None
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16"), "utf-16", None
        except UnicodeDecodeError:
            raise InputError("This file says it is Unicode text (UTF-16) but part of it can't be read, "
                             "so it may be cut off or damaged. Export it again from Discovered as CSV, "
                             "or in Excel choose File > Save As > CSV UTF-8 (Comma delimited).") from None
    try:
        return data.decode("utf-8"), "utf-8", None
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
        return text, "windows-1252", Issue(
            "encoding", INFO,
            "The file is not UTF-8, so it was read as Windows-1252 (the usual Excel encoding). "
            "Check that accented names look right.")


def _sniff_delimiter(text: str) -> str:
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    counts = {d: first.count(d) for d in (",", ";", "\t")}
    best = max(counts, key=counts.get)
    return best if counts[best] else ","


def _map_headers(header: list[str], config: Config) -> tuple[dict[str, int], dict[str, str], list[str]]:
    lookup = {alias: fname for fname, aliases in config.column_aliases.items() for alias in aliases}
    positions: dict[str, int] = {}
    used: dict[str, str] = {}
    ignored: list[str] = []
    for idx, raw in enumerate(header):
        norm = normalize_label(raw)
        fname = lookup.get(norm)
        if fname is None:
            ignored.append(raw.strip() or f"(unnamed column {idx + 1})")
            continue
        if fname in positions:
            raise InputError(
                f"Two columns both look like \"{FIELD_LABELS[fname]}\": \"{used[fname]}\" and "
                f"\"{raw.strip()}\". Remove or rename one of them and try again.")
        positions[fname] = idx
        used[fname] = raw.strip()
    missing = [f for f in config.required_fields if f not in positions]
    if missing:
        need = ", ".join(f'"{FIELD_LABELS[f]}"' for f in missing)
        found = ", ".join(f'"{h.strip()}"' for h in header if h.strip()) or "(none)"
        raise InputError(f"The file is missing required column(s): {need}. Columns found: {found}.")
    return positions, used, ignored


def read_csv(data: bytes, config: Config) -> IngestResult:
    text, encoding, enc_issue = decode(data)
    if "\x00" in text:
        raise InputError("This file contains binary data and does not look like a CSV export.")
    result = IngestResult(encoding=encoding)
    if enc_issue:
        result.issues.append(enc_issue)
    if not text.strip():
        result.issues.append(Issue("empty_file", INFO, "The file is empty (no header row, no candidates)."))
        return result

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_sniff_delimiter(text))
    header: list[str] | None = None
    positions: dict[str, int] = {}
    prev_line = 0
    long_rows: list[int] = []
    short_rows: list[int] = []
    multiline_rows: list[tuple[int, int]] = []
    try:
        for fields in reader:
            start, prev_line = prev_line + 1, reader.line_num
            if header is None:
                if not any(f.strip() for f in fields):
                    continue                                    # blank lines before the header
                header = fields
                positions, result.columns_used, result.ignored_columns = _map_headers(header, config)
                continue
            if not any(f.strip() for f in fields):
                result.blank_lines.append(start)
                continue
            if reader.line_num > start:
                multiline_rows.append((start, reader.line_num))
            if len(fields) > len(header) and any(f.strip() for f in fields[len(header):]):
                long_rows.append(start)
            elif len(fields) < len(header):
                short_rows.append(start)
            values = {
                fname: (fields[pos].strip() if pos < len(fields) else "")
                for fname, pos in positions.items()
            }
            for fname in FIELDS:
                values.setdefault(fname, "")
            result.rows.append(SourceRow(start, values))
    except csv.Error as exc:
        raise InputError(f"The file could not be read as CSV near line {reader.line_num} of the file: {exc}.") from None

    if header is None:
        result.issues.append(Issue("empty_file", INFO, "The file is empty (no header row, no candidates)."))
    if result.ignored_columns:
        result.issues.append(Issue(
            "extra_columns", INFO,
            "Extra column(s) not used by the report were ignored: "
            + ", ".join(f'"{c}"' for c in result.ignored_columns) + "."))
    if "assessment_score" not in positions and header is not None:
        result.issues.append(Issue("no_score_column", INFO,
                                   "No Assessment Score column was found; scores are left blank."))
    if result.blank_lines:
        result.issues.append(Issue("blank_row", INFO, "Blank row(s) were skipped.",
                                   tuple(result.blank_lines)))
    if long_rows:
        result.issues.append(Issue(
            "too_many_values", WARNING,
            "Row(s) have more values than there are column headers; the extra values were ignored. "
            "A value may contain an unquoted comma.", tuple(long_rows)))
    if short_rows:
        result.issues.append(Issue(
            "too_few_values", WARNING,
            "Row(s) have fewer values than there are column headers; the missing values were treated as blank.",
            tuple(short_rows)))
    for first, last in multiline_rows:
        result.issues.append(Issue(
            "multiline_row", WARNING,
            f"The row starting at row {first} runs onto line {last} of the file: a value contains a line break "
            "or an unmatched quote mark. Check it in the original file.", (first,)))
    return result
