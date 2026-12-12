"""Plain-text emails: paste into any email client."""
from __future__ import annotations

from ..models import ManagerDigest, Report
from . import common as c


def email_text(d: ManagerDigest, report: Report) -> str:
    out = [c.greeting(d), "", c.intro(d, report.as_of), ""]
    if d.stuck:
        out += [f"STUCK CANDIDATES ({len(d.stuck)})", ""]
        for n, a in enumerate(d.stuck, 1):
            out.append(f"{n}. {a.name or '(no name)'} <{a.email or 'no email'}>, {a.job_title or '(no job title)'}")
            out.append(f"   {c.status_line(a)}")
            out.append(f"   Why stuck: {a.rule.reason}")
            out.append(f"   Next step: {a.rule.next_action}")
            if not a.rule.known:
                out.append('   Note: this status isn\'t one the report knows; please check it in Discovered.')
            if a.also_applied:
                out.append(f"   Also applied to: {'; '.join(a.also_applied)}")
            out.append("")
    if d.date_check:
        out += [f"NEEDS DATE CHECK ({len(d.date_check)})",
                "These have no usable Status Date, so we can't tell how long they've waited. "
                "Please check them in Discovered.", ""]
        for a in d.date_check:
            score = f", score {a.score_raw}" if a.score_raw else ""
            out.append(f"- {a.name or '(no name)'} <{a.email or 'no email'}>, {a.job_title}: "
                       f"{a.status or '(no status)'}{score}. {c.date_problem_text(a)} (row {a.line})")
            out.append(f"  Next step: {a.rule.next_action}")
        out.append("")
    if d.verify:
        out += [f"NEEDS VERIFICATION ({len(d.verify)})",
                "The export lists these candidates more than once for the same job with different "
                "details. Please check which is current in Discovered.", ""]
        for g in d.verify:
            out.append(f"- {c.conflict_heading(g)}")
            out += [f"    {c.conflict_row_text(a, c.managers_differ(g))}" for a in g.apps]
        out.append("")
    out += [c.pipeline_footer(d), "", "Thanks!"]
    return "\n".join(out).rstrip() + "\n"


def summary_text(report: Report) -> str:
    out = [
        "STUCK CANDIDATES REPORT: OFFICE MANAGER SUMMARY",
        f"As of: {c.long_date(report.as_of)}",
        f"File: {report.file_name or '(uploaded file)'}",
        f"Latest Status Date in file: {c.fmt_date(report.latest_status_date) or 'none'}",
        "",
        c.headline(report),
    ]
    hint = c.stale_as_of_hint(report)
    if hint:
        out += ["", f"NOTE: {hint}"]
    out += ["", "EMAILS"]
    if not report.digests:
        out.append("  (none: no candidates in this file)")
    for d in report.digests:
        out.append(f"  {d.manager}: {len(d.stuck)} stuck, {len(d.date_check)} need a date check, "
                   f"{len(d.verify)} need verification")
    warnings = [i for i in report.issues if i.severity != "info"]
    notes = [i for i in report.issues if i.severity == "info"]
    out += ["", f"DATA QUALITY: {c.plural(len(warnings), 'warning')}"]
    for i in warnings + notes:
        out.append(f"  [{i.severity.upper()}] {c.issue_title(i)}")
        if i.lines:
            out.append(f"      {c.lines_text(i.lines)}")
        for detail in i.details[: c.MAX_DETAILS_SHOWN]:
            out.append(f"      - {detail}")
        if len(i.details) > c.MAX_DETAILS_SHOWN:
            out.append(f"      - ... and {len(i.details) - c.MAX_DETAILS_SHOWN} more")
    out += ["", f"EVERY ROW ACCOUNTED FOR: {report.total_rows} rows read"]
    for key, label in c.BUCKET_LABELS.items():
        out.append(f"  {report.reconciliation[key]:>7}  {label}")
    return "\n".join(out) + "\n"
