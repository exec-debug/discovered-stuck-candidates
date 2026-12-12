"""Plain data objects passed between pipeline stages."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .config import StatusRule

# Where each input row ends up. Every row lands in exactly one bucket.
STUCK = "stuck"
NOT_YET = "not_yet_stuck"
TERMINAL = "closed"
DATE_CHECK = "needs_date_check"
VERIFY = "needs_verification"
DUPLICATE = "exact_duplicate_merged"
BLANK = "blank_row"
BUCKETS = (STUCK, NOT_YET, TERMINAL, DATE_CHECK, VERIFY, DUPLICATE, BLANK)

ERROR, WARNING, INFO = "error", "warning", "info"


@dataclass
class Issue:
    code: str
    severity: str
    message: str
    lines: tuple[int, ...] = ()
    details: tuple[str, ...] = ()              # e.g. 'line 9: "13/45/2026"'


@dataclass
class SourceRow:
    line: int                      # 1-based line in the file where this row starts (header = 1)
    values: dict[str, str]         # canonical field -> trimmed text ("" when blank/missing)


@dataclass
class Application:
    """One candidate x one job, after merging exact duplicates."""
    line: int                                  # first line this application was seen on
    duplicate_lines: list[int]                 # later identical rows merged into this one
    name: str
    email: str
    job_title: str
    manager: str                               # "" when blank
    status: str                                # as written in the export
    rule: StatusRule
    date_raw: str
    status_date: date | None
    date_problem: str | None                   # None, "missing", "unparseable"
    score_raw: str
    score: float | None
    days: int | None = None                    # days in status as of the report date
    would_be_stuck: bool = False
    outcome: str = ""                          # one of BUCKETS
    also_applied: list[str] = field(default_factory=list)   # "Plumber (Mike Torres)"

    @property
    def lines(self) -> list[int]:
        return [self.line, *self.duplicate_lines]


@dataclass
class ConflictGroup:
    """Same email + same job, but rows disagree. All rows are shown; none is picked."""
    name: str
    email: str
    job_title: str
    apps: list[Application]


@dataclass
class ManagerDigest:
    manager: str
    is_unassigned: bool
    stuck: list[Application] = field(default_factory=list)
    date_check: list[Application] = field(default_factory=list)
    verify: list[ConflictGroup] = field(default_factory=list)
    not_yet_count: int = 0
    closed_count: int = 0

    @property
    def needs_attention(self) -> int:
        return len(self.stuck) + len(self.date_check) + len(self.verify)


@dataclass
class Report:
    as_of: date
    file_name: str
    total_rows: int
    digests: list[ManagerDigest]
    issues: list[Issue]
    reconciliation: dict[str, int]
    latest_status_date: date | None
    columns_used: dict[str, str]               # canonical field -> header as written
    ignored_columns: list[str]
    date_order: str                            # "MDY" / "DMY" / "" (no slash dates)
    date_order_note: str
    config_source: str

    @property
    def suggested_as_of(self) -> date | None:
        from datetime import timedelta
        return self.latest_status_date + timedelta(days=1) if self.latest_status_date else None

    @property
    def total_stuck(self) -> int:
        return sum(len(d.stuck) for d in self.digests)
