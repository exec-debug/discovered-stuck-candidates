"""The pipeline: CSV bytes + as-of date + rules -> Report. The CLI and web UI both call build_report()."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date

from . import dates
from .config import Config, load_config, normalize_label
from .dedupe import differing_fields, group_applications, normalize_email
from .ingest import read_csv
from .models import (BLANK, BUCKETS, DATE_CHECK, DUPLICATE, INFO, NOT_YET, STUCK, TERMINAL, VERIFY,
                     WARNING, Application, Issue, ManagerDigest, Report)
from .rules import evaluate, stuck_sort_key

_EMAIL_OK = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_DETAILS = 50


class ReconciliationError(RuntimeError):
    """Rows in != rows accounted for. Means a bug; the report is refused rather than shown incomplete."""


class _IssueLog:
    """Collects per-row problems and folds them into one Issue per kind."""

    def __init__(self):
        self._items: dict[str, dict] = {}

    def add(self, code: str, severity: str, message: str, lines=None, detail: str | None = None):
        item = self._items.setdefault(code, {"severity": severity, "message": message,
                                             "lines": [], "details": []})
        if isinstance(lines, int):
            item["lines"].append(lines)
        elif lines:
            item["lines"].extend(lines)
        if detail and len(item["details"]) < MAX_DETAILS:
            item["details"].append(detail)

    def issues(self) -> list[Issue]:
        return [Issue(code, v["severity"], v["message"], tuple(v["lines"]), tuple(v["details"]))
                for code, v in self._items.items()]


def _parse_score(raw: str) -> float | None:
    try:
        value = float(raw.replace("%", "").strip())
    except ValueError:
        return None
    return value if value == value else None   # reject NaN


def build_report(data: bytes, as_of: date, config: Config | None = None, file_name: str = "",
                 today: date | None = None) -> Report:
    """`today` only matters for latest_status_date (tests pin it); it defaults to the real date."""
    config = config or load_config()
    today = today or date.today()
    ingested = read_csv(data, config)
    log = _IssueLog()

    order = dates.infer_order((r.values["status_date"] for r in ingested.rows), config.slash_date_fallback)
    if order.from_fallback:
        log.add("date_order_assumed", WARNING, order.note)

    # ---- one Application per non-blank row, with row-level checks -------------------------
    candidates: list[Application] = []
    for row in ingested.rows:
        v = row.values
        rule = config.rule_for(v["status"])
        parsed, problem = dates.parse_date(v["status_date"], order.order or config.slash_date_fallback)
        score = _parse_score(v["assessment_score"]) if v["assessment_score"] else None
        app = Application(
            line=row.line, duplicate_lines=[], name=v["candidate_name"], email=v["email"],
            job_title=v["job_title"], manager=re.sub(r"\s+", " ", v["hiring_manager"]),
            status=v["status"], rule=rule, date_raw=v["status_date"], status_date=parsed,
            date_problem=problem, score_raw=v["assessment_score"], score=score,
        )
        candidates.append(app)
        who = f'row {row.line}: {app.name or "(no name)"}'
        if not app.manager:
            log.add("missing_manager", WARNING,
                    f'No Hiring Manager. These candidates are listed under "{config.unassigned_label}".',
                    row.line, f"{who} ({app.job_title or 'no job title'})")
        if not app.email:
            log.add("missing_email", WARNING,
                    "Missing Email. These rows can't be matched to other rows for the same person, "
                    "so each one is kept as a separate candidate.", row.line, who)
        elif not _EMAIL_OK.match(app.email):
            log.add("invalid_email", WARNING, "Email doesn't look like an email address.",
                    row.line, f'{who}: "{app.email}"')
        if not app.name:
            log.add("missing_name", WARNING, "Missing Candidate Name.", row.line, f"row {row.line}: {app.email}")
        if not app.job_title:
            log.add("missing_job", WARNING, "Missing Job Title.", row.line, who)
        if not v["status"]:
            log.add("missing_status", WARNING,
                    "Missing Status. Treated as an unrecognized status.", row.line, who)
        elif not rule.known:
            log.add("unknown_status", WARNING,
                    f"Status not in rules.toml. Used the default {rule.threshold_days}-day rule. "
                    "If it's a real stage, add it to rules.toml.", row.line, f'{who}: "{app.status}"')
        if app.score_raw and score is None:
            log.add("invalid_score", WARNING, "Assessment Score isn't a number; shown as written.",
                    row.line, f'{who}: "{app.score_raw}"')
        if not rule.terminal:
            if problem == dates.MISSING:
                log.add("missing_date", WARNING,
                        "No Status Date, so days stuck can't be counted. Listed under Needs Date Check.",
                        row.line, f"{who} ({app.status})")
            elif problem == dates.AMBIGUOUS:
                log.add("ambiguous_date", WARNING,
                        "Status Date could be month/day or day/month and the file doesn't settle it. "
                        "Listed under Needs Date Check.", row.line, f'{who}: "{app.date_raw}"')
            elif problem == dates.UNPARSEABLE:
                log.add("unparseable_date", WARNING,
                        "Status Date couldn't be read as a date. Listed under Needs Date Check.",
                        row.line, f'{who}: "{app.date_raw}"')
        if parsed and parsed > as_of:
            log.add("future_date", WARNING,
                    f"Status Date is after the as-of date ({as_of.isoformat()}), so it isn't counted as stuck. "
                    "For Interview Scheduled this may be the interview date itself.",
                    row.line, f'{who}: {parsed.isoformat()} ({app.status})')

    # ---- duplicates, conflicts, multi-job --------------------------------------------------
    apps, conflicts = group_applications(candidates)
    in_conflict = {id(a) for g in conflicts for a in g.apps}
    for app in apps:
        outcome = evaluate(app, as_of)
        app.outcome = VERIFY if id(app) in in_conflict else outcome
        if app.duplicate_lines:
            log.add("exact_duplicate", INFO,
                    "Exact copies of an earlier row were merged into it (the rows listed are the copies).",
                    app.duplicate_lines, f"rows {', '.join(map(str, app.lines))}: {app.name} ({app.job_title})")
    for g in conflicts:
        lines = [a.line for a in g.apps]
        rows = "; ".join(
            f"row {a.line}: {a.status or '(no status)'}, {a.status_date or a.date_raw or 'no date'}"
            + (f", manager {a.manager}" if a.manager else "") for a in g.apps)
        log.add("status_conflict", WARNING,
                "Same candidate and job appear more than once with different details. All rows are shown "
                "under Needs Verification; check which is current in Discovered.",
                lines, f"{g.name} ({g.job_title}): differs in {', '.join(differing_fields(g))}. {rows}")
    multi = [a for a in apps if a.also_applied]
    if multi:
        people = {normalize_email(a.email) for a in multi}
        log.add("multi_job", INFO,
                f"{len(people)} candidate(s) applied to more than one job. Each application is listed "
                "separately with a note.")

    # ---- route to managers ------------------------------------------------------------------
    digests: dict[str, ManagerDigest] = {}
    spellings: dict[str, set[str]] = defaultdict(set)

    def digest_for(manager: str) -> ManagerDigest:
        key = normalize_label(manager)
        if key not in digests:
            digests[key] = ManagerDigest(manager or config.unassigned_label, is_unassigned=not key)
        if manager:
            spellings[key].add(manager)
        return digests[key]

    for app in apps:
        d = digest_for(app.manager)
        if app.outcome == STUCK:
            d.stuck.append(app)
        elif app.outcome == DATE_CHECK:
            d.date_check.append(app)
        elif app.outcome == NOT_YET:
            d.not_yet_count += 1
        elif app.outcome == TERMINAL:
            d.closed_count += 1
    for g in conflicts:
        for key in dict.fromkeys(normalize_label(a.manager) for a in g.apps):
            digest_for(next(a.manager for a in g.apps if normalize_label(a.manager) == key)).verify.append(g)
    for key, names in spellings.items():
        if len(names) > 1:
            log.add("manager_spelling", INFO, "The same hiring manager is written in different ways; "
                    "they were combined.", None, " / ".join(sorted(names)))
    for d in digests.values():
        d.stuck.sort(key=stuck_sort_key)
        d.date_check.sort(key=lambda a: a.line)
    ordered = sorted(digests.values(), key=lambda d: (d.is_unassigned, d.manager.lower()))

    # ---- reconciliation: every row in exactly one bucket ------------------------------------
    counts = dict.fromkeys(BUCKETS, 0)
    for app in apps:
        counts[app.outcome] += 1
        counts[DUPLICATE] += len(app.duplicate_lines)
    counts[BLANK] = len(ingested.blank_lines)
    if sum(counts.values()) != ingested.total_rows:
        raise ReconciliationError(
            f"Internal check failed: {ingested.total_rows} rows read but {sum(counts.values())} accounted for.")

    # A status can't have changed after today, so future dates (e.g. an Interview Scheduled row that
    # holds the interview date) must not drive the "latest Status Date" / suggested as-of date.
    parsed_dates = [a.status_date for a in candidates if a.status_date and a.status_date <= today]
    if order.order and not order.from_fallback:
        ingested.issues.append(Issue("date_order", INFO, order.note))
    return Report(
        as_of=as_of,
        file_name=file_name,
        total_rows=ingested.total_rows,
        digests=ordered,
        issues=_sorted_issues(ingested.issues + log.issues()),
        reconciliation=counts,
        latest_status_date=max(parsed_dates) if parsed_dates else None,
        columns_used=ingested.columns_used,
        ignored_columns=ingested.ignored_columns,
        date_order=order.order,
        date_order_note=order.note,
        config_source=config.source,
    )


def _sorted_issues(issues: list[Issue]) -> list[Issue]:
    rank = {"error": 0, WARNING: 1, INFO: 2}
    return sorted(issues, key=lambda i: rank.get(i.severity, 3))
