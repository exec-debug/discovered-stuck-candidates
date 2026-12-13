"""Wording shared by the text and HTML renderers, so both always say the same thing."""
from __future__ import annotations

import re
from datetime import date

from ..models import (BLANK, DATE_CHECK, DUPLICATE, NOT_YET, STUCK, TERMINAL, VERIFY, Application,
                      ConflictGroup, Issue, ManagerDigest, Report)

BUCKET_LABELS = {
    STUCK: "Stuck (listed in emails)",
    DATE_CHECK: "Needs date check (listed in emails)",
    VERIFY: "Needs verification: conflicting rows (listed in emails)",
    NOT_YET: "Active, not stuck yet",
    TERMINAL: "Closed (Rejected)",
    DUPLICATE: "Exact duplicate rows merged",
    BLANK: "Blank rows skipped",
}
MAX_LINES_SHOWN = 30
MAX_DETAILS_SHOWN = 10


def fmt_date(d: date | None) -> str:
    return f"{d.day} {d.strftime('%b %Y')}" if d else ""


def long_date(d: date) -> str:
    return f"{d.strftime('%A')}, {d.day} {d.strftime('%B %Y')}"


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n:,} {word if n == 1 else (many or word + 's')}"


def first_name(manager: str) -> str:
    return manager.split()[0] if manager.split() else manager


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "unassigned"


def unique_slugs(names) -> list[str]:
    """One file-safe slug per name, in order. Distinct names that slug the same
    ("Anne-Marie", "Anne Marie") get -2, -3, ... so no manager's draft overwrites another's."""
    used: set[str] = set()
    out = []
    for name in names:
        base = slug(name)
        candidate, n = base, 1
        while candidate in used:
            n += 1
            candidate = f"{base}-{n}"
        used.add(candidate)
        out.append(candidate)
    return out


def subject(d: ManagerDigest, as_of: date) -> str:
    who = "Unassigned candidates" if d.is_unassigned else f"Stuck candidates for {d.manager}"
    if d.needs_attention == 0:
        return f"{who}: nothing stuck this week (as of {fmt_date(as_of)})"
    parts = [plural(len(d.stuck), "stuck candidate")]
    extra = len(d.date_check) + len(d.verify)
    if extra:
        parts.append(f"{extra} to check")
    return f"{who}: {', '.join(parts)} (as of {fmt_date(as_of)})"


def greeting(d: ManagerDigest) -> str:
    return "Hi," if d.is_unassigned else f"Hi {first_name(d.manager)},"


def intro(d: ManagerDigest, as_of: date) -> str:
    when = long_date(as_of)
    if d.is_unassigned:
        return (f"These candidates have no Hiring Manager in the Discovered export, so nobody is "
                f"following them up. Status as of {when}. Please assign an owner in Discovered "
                f"(or follow up yourself).")
    if d.needs_attention == 0:
        return f"Good news: none of your candidates look stuck as of {when}. Nothing to do this week."
    return (f"Here are your candidates who look stuck as of {when}, grouped by stage, "
            f"each with a suggested next step.")


def status_line(a: Application) -> str:
    bits = [f"{a.status} for {plural(a.days, 'day')} (since {fmt_date(a.status_date)})"]
    if a.score_raw:
        bits.append(f"Score: {a.score_raw}")
    return " · ".join(bits)


def date_problem_text(a: Application) -> str:
    if a.date_problem == "missing":
        return "Status Date is blank"
    if a.date_problem == "ambiguous":
        return f'Status Date "{a.date_raw}" could be month/day or day/month'
    return f'Status Date "{a.date_raw}" isn\'t a readable date'


def conflict_row_text(a: Application, show_manager: bool = False) -> str:
    if a.status_date is None:
        when = date_problem_text(a)
    elif a.days is not None and a.days < 0:
        when = f"dated {fmt_date(a.status_date)} (in the future)"
    else:
        when = f"since {fmt_date(a.status_date)} ({plural(a.days, 'day')})"
    text = f"row {a.line}: {a.status or '(no status)'}, {when}"
    if show_manager:
        text += f", manager {a.manager or '(blank)'}"
    if a.score_raw:
        text += f", score {a.score_raw}"
    if a.would_be_stuck:
        text += " - would be STUCK if this row is current"
    return text


def managers_differ(g: ConflictGroup) -> bool:
    return len({" ".join(a.manager.lower().split()) for a in g.apps}) > 1


def conflict_heading(g: ConflictGroup) -> str:
    return f"{g.name or '(no name)'} <{g.email}>, {g.job_title or '(no job title)'}"


def pipeline_footer(d: ManagerDigest) -> str:
    return (f"Also in this pipeline: {plural(d.not_yet_count, 'candidate')} active but not stuck yet, "
            f"{d.closed_count} closed.")


def lines_text(lines: tuple[int, ...]) -> str:
    if not lines:
        return ""
    shown = ", ".join(map(str, lines[:MAX_LINES_SHOWN]))
    more = len(lines) - MAX_LINES_SHOWN
    return f"Rows: {shown}" + (f" and {more} more" if more > 0 else "")


def issue_title(i: Issue) -> str:
    count = f" ({plural(len(i.lines), 'row')})" if i.lines else ""
    return f"{i.message}{count}"


def headline(report: Report) -> str:
    rows = report.total_rows
    if rows == 0:
        return "No candidates in this file, so there are no stuck candidates."
    if report.total_stuck == 0:
        return f"No stuck candidates found in {plural(rows, 'row')}."
    named = [d for d in report.digests if not d.is_unassigned and d.stuck]
    unassigned = sum(len(d.stuck) for d in report.digests if d.is_unassigned)
    text = (f"{plural(report.total_stuck, 'stuck candidate')} in {plural(rows, 'row')}: "
            f"{sum(len(d.stuck) for d in named):,} for {plural(len(named), 'hiring manager')}")
    return text + (f", {unassigned:,} with no hiring manager." if unassigned else ".")


def stale_as_of_hint(report: Report) -> str:
    """Shown when the export is old compared with the as-of date (almost everything would be stuck)."""
    latest = report.latest_status_date
    if not latest or (report.as_of - latest).days <= 3:
        return ""
    return (f"The latest Status Date in this file is {fmt_date(latest)}, {plural((report.as_of - latest).days, 'day')} "
            f"before the as-of date. If this is an older export, set the as-of date to "
            f"{report.suggested_as_of.isoformat()} so the day counts match when it was exported.")
