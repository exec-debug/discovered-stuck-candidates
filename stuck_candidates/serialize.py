"""Report -> JSON-ready dict for the web UI (emails pre-rendered, so the browser never builds HTML)."""
from __future__ import annotations

from .models import Report
from .render import email_html, email_text, summary_html, summary_text
from .render.common import BUCKET_LABELS, headline, issue_title, lines_text, stale_as_of_hint, subject, unique_slugs


def report_to_dict(report: Report) -> dict:
    return {
        "as_of": report.as_of.isoformat(),
        "file_name": report.file_name,
        "total_rows": report.total_rows,
        "total_stuck": report.total_stuck,
        "headline": headline(report),
        "latest_status_date": report.latest_status_date.isoformat() if report.latest_status_date else None,
        "suggested_as_of": report.suggested_as_of.isoformat() if report.suggested_as_of else None,
        "stale_hint": stale_as_of_hint(report),
        "date_order_note": report.date_order_note,
        "columns_used": report.columns_used,
        "ignored_columns": report.ignored_columns,
        "reconciliation": [{"key": k, "label": v, "count": report.reconciliation[k]}
                           for k, v in BUCKET_LABELS.items()],
        "issues": [{"code": i.code, "severity": i.severity, "title": issue_title(i),
                    "rows": lines_text(i.lines), "row_count": len(i.lines),
                    "details": list(i.details[:10]), "more_details": max(0, len(i.details) - 10)}
                   for i in report.issues],
        "managers": [{
            "manager": d.manager,
            "unassigned": d.is_unassigned,
            "slug": file_slug,
            "stuck": len(d.stuck),
            "date_check": len(d.date_check),
            "verify": len(d.verify),
            "not_yet": d.not_yet_count,
            "closed": d.closed_count,
            "subject": subject(d, report.as_of),
            "text": email_text(d, report),
            "html": email_html(d, report),
            "html_body": email_html(d, report, standalone=False),
        } for d, file_slug in zip(report.digests, unique_slugs(d.manager for d in report.digests))],
        "summary": {"text": summary_text(report), "html": summary_html(report)},
    }
