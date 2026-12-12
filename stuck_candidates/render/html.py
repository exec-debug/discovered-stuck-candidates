"""HTML emails with inline styles (email clients drop <style> blocks). Every value is escaped."""
from __future__ import annotations

from html import escape

from ..models import ManagerDigest, Report
from . import common as c

FONT = "font-family:Segoe UI,Helvetica,Arial,sans-serif;color:#1f2933;font-size:14px;line-height:1.45"
TH = "text-align:left;padding:6px 8px;border-bottom:2px solid #cbd2d9;font-size:12px;color:#52606d;text-transform:uppercase;letter-spacing:.03em"
TD = "padding:8px;border-bottom:1px solid #e4e7eb;vertical-align:top"
H2 = "font-size:16px;margin:24px 0 6px"
NOTE = "color:#52606d;font-size:13px;margin:0 0 8px"
BADGE = "display:inline-block;padding:1px 6px;border-radius:9px;font-size:12px;font-weight:600"


def e(value) -> str:
    return escape("" if value is None else str(value), quote=True)


def _person(name: str, email: str) -> str:
    mail = f'<br><a href="mailto:{e(email)}" style="color:#3e4c59">{e(email)}</a>' if email else \
        '<br><span style="color:#b44d12">no email</span>'
    return f"<strong>{e(name or '(no name)')}</strong>{mail}"


def _document(title: str, body: str) -> str:
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}</title></head>'
            f'<body style="margin:0;padding:24px;background:#ffffff">'
            f'<div style="{FONT};max-width:980px">{body}</div></body></html>\n')


def email_html(d: ManagerDigest, report: Report, standalone: bool = True) -> str:
    parts = [f"<p>{e(c.greeting(d))}</p>", f"<p>{e(c.intro(d, report.as_of))}</p>"]

    if d.stuck:
        rows = []
        for a in d.stuck:
            notes = []
            if not a.rule.known:
                notes.append("This status isn't one the report knows; please check it in Discovered.")
            if a.also_applied:
                notes.append("Also applied to: " + "; ".join(a.also_applied))
            note_html = "".join(f'<div style="color:#52606d;font-size:12px;margin-top:4px">{e(n)}</div>'
                                for n in notes)
            days_color = "#b42318" if a.days > 2 * (a.rule.threshold_days or 1) else "#b54708"
            rows.append(
                f'<tr><td style="{TD}">{_person(a.name, a.email)}</td>'
                f'<td style="{TD}">{e(a.job_title)}</td>'
                f'<td style="{TD}">{e(a.status)}<br><span style="color:#52606d;font-size:12px">since '
                f'{e(c.fmt_date(a.status_date))}</span></td>'
                f'<td style="{TD};text-align:right"><span style="{BADGE};background:#fef3f2;color:{days_color}">'
                f'{e(a.days)}&nbsp;days</span></td>'
                f'<td style="{TD};text-align:right">{e(a.score_raw) or "&ndash;"}</td>'
                f'<td style="{TD}">{e(a.rule.reason)}</td>'
                f'<td style="{TD}"><strong>{e(a.rule.next_action)}</strong>{note_html}</td></tr>')
        parts.append(
            f'<h2 style="{H2}">Stuck candidates ({len(d.stuck)})</h2>'
            f'<table role="presentation" cellspacing="0" cellpadding="0" style="border-collapse:collapse;width:100%">'
            f'<tr><th style="{TH}">Candidate</th><th style="{TH}">Job</th><th style="{TH}">Status</th>'
            f'<th style="{TH};text-align:right">Days stuck</th><th style="{TH};text-align:right">Score</th>'
            f'<th style="{TH}">Why stuck</th><th style="{TH}">Next step</th></tr>{"".join(rows)}</table>')

    if d.date_check:
        items = "".join(
            f'<li style="margin-bottom:6px">{_person(a.name, a.email)}: {e(a.job_title)}, '
            f'{e(a.status or "(no status)")}{", score " + e(a.score_raw) if a.score_raw else ""}. '
            f'<span style="color:#b44d12">{e(c.date_problem_text(a))}</span> '
            f'<span style="color:#7b8794">(row {a.line})</span><br>Next step: {e(a.rule.next_action)}</li>'
            for a in d.date_check)
        parts.append(f'<h2 style="{H2}">Needs date check ({len(d.date_check)})</h2>'
                     f'<p style="{NOTE}">These have no usable Status Date, so we can\'t tell how long '
                     f'they\'ve waited. Please check them in Discovered.</p><ul style="padding-left:20px">{items}</ul>')

    if d.verify:
        items = []
        for g in d.verify:
            rows = "".join(
                f'<li style="{"color:#b42318;font-weight:600" if a.would_be_stuck else ""}">'
                f'{e(c.conflict_row_text(a, c.managers_differ(g)))}</li>' for a in g.apps)
            items.append(f'<li style="margin-bottom:8px"><strong>{e(g.name or "(no name)")}</strong> '
                         f'&lt;{e(g.email)}&gt;, {e(g.job_title)}<ul style="padding-left:18px">{rows}</ul></li>')
        parts.append(f'<h2 style="{H2}">Needs verification ({len(d.verify)})</h2>'
                     f'<p style="{NOTE}">The export lists these candidates more than once for the same job '
                     f'with different details. Please check which is current in Discovered.</p>'
                     f'<ul style="padding-left:20px">{"".join(items)}</ul>')

    parts.append(f'<p style="{NOTE};margin-top:20px">{e(c.pipeline_footer(d))}</p><p>Thanks!</p>')
    body = "".join(parts)
    return _document(c.subject(d, report.as_of), body) if standalone else body


def summary_html(report: Report) -> str:
    parts = [
        '<h1 style="font-size:20px;margin:0 0 4px">Stuck candidates report: office manager summary</h1>',
        f'<p style="{NOTE}">As of {e(c.long_date(report.as_of))} · File: {e(report.file_name or "(uploaded file)")}'
        f' · Latest Status Date in file: {e(c.fmt_date(report.latest_status_date) or "none")}</p>',
        f'<p style="font-size:16px"><strong>{e(c.headline(report))}</strong></p>',
    ]
    hint = c.stale_as_of_hint(report)
    if hint:
        parts.append(f'<p style="background:#fffaeb;border:1px solid #fedf89;padding:8px 10px">{e(hint)}</p>')
    rows = "".join(f'<tr><td style="{TD}">{e(d.manager)}</td><td style="{TD};text-align:right">{len(d.stuck)}</td>'
                   f'<td style="{TD};text-align:right">{len(d.date_check)}</td>'
                   f'<td style="{TD};text-align:right">{len(d.verify)}</td></tr>' for d in report.digests)
    parts.append(f'<h2 style="{H2}">Emails</h2><table style="border-collapse:collapse">'
                 f'<tr><th style="{TH}">Hiring manager</th><th style="{TH}">Stuck</th>'
                 f'<th style="{TH}">Date check</th><th style="{TH}">Verify</th></tr>{rows}</table>')
    issue_items = []
    for i in report.issues:
        color = {"warning": "#b54708", "error": "#b42318"}.get(i.severity, "#52606d")
        details = "".join(f"<li>{e(x)}</li>" for x in i.details[: c.MAX_DETAILS_SHOWN])
        if len(i.details) > c.MAX_DETAILS_SHOWN:
            details += f"<li>... and {len(i.details) - c.MAX_DETAILS_SHOWN} more</li>"
        issue_items.append(
            f'<li style="margin-bottom:8px"><span style="color:{color};font-weight:600">{e(i.severity.upper())}</span> '
            f'{e(c.issue_title(i))}<div style="{NOTE}">{e(c.lines_text(i.lines))}</div>'
            f'{"<ul>" + details + "</ul>" if details else ""}</li>')
    parts.append(f'<h2 style="{H2}">Data quality</h2>'
                 + (f'<ul style="padding-left:20px">{"".join(issue_items)}</ul>' if issue_items
                    else "<p>No problems found.</p>"))
    recon = "".join(f'<tr><td style="{TD};text-align:right">{report.reconciliation[k]}</td><td style="{TD}">{e(v)}</td></tr>'
                    for k, v in c.BUCKET_LABELS.items())
    parts.append(f'<h2 style="{H2}">Every row accounted for: {report.total_rows} rows read</h2>'
                 f'<table style="border-collapse:collapse">{recon}</table>')
    return _document("Stuck candidates: office manager summary", "".join(parts))
