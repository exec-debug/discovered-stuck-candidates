"""Group rows into applications: merge exact duplicates, find same-job conflicts, link multi-job candidates.

Identity of an application = (email, job title), both compared ignoring case and spacing.
A blank email is never an identity: blank-email rows are only merged when every field is identical.
"""
from __future__ import annotations

from collections import defaultdict

from .config import normalize_label
from .models import Application, ConflictGroup

_COMPARED = (
    ("name", "name"),
    ("manager", "hiring manager"),
    ("status", "status"),
    ("date", "status date"),
    ("score", "assessment score"),
)


def _signature(app: Application) -> dict[str, str]:
    return {
        "name": normalize_label(app.name),
        "manager": normalize_label(app.manager),
        "status": normalize_label(app.status),
        "date": app.status_date.isoformat() if app.status_date else normalize_label(app.date_raw),
        "score": app.score_raw.strip(),
    }


def identity_key(app: Application) -> tuple[str, str]:
    return normalize_label(app.email), normalize_label(app.job_title)


def group_applications(candidates: list[Application]) -> tuple[list[Application], list[ConflictGroup]]:
    """Return (unique applications in file order, conflict groups).

    `candidates` is one Application per non-blank row, in file order. Exact duplicates are
    merged into the first occurrence (their line numbers go to `duplicate_lines`).
    """
    groups: dict[tuple, list[tuple[tuple, Application]]] = defaultdict(list)
    unique: list[Application] = []
    for app in candidates:
        email_key, job_key = identity_key(app)
        sig = tuple(_signature(app).values())
        key = ("email", email_key, job_key) if email_key else ("no-email", job_key, sig)
        bucket = groups[key]
        original = next((a for s, a in bucket if s == sig), None)
        if original is not None:
            original.duplicate_lines.append(app.line)
            continue
        bucket.append((sig, app))
        unique.append(app)

    conflicts: list[ConflictGroup] = []
    for key, bucket in groups.items():
        if key[0] != "email" or len(bucket) < 2:
            continue
        apps = sorted((a for _, a in bucket), key=lambda a: (a.status_date is None, a.status_date, a.line))
        first = apps[0]
        conflicts.append(ConflictGroup(first.name, first.email, first.job_title, apps))
    conflicts.sort(key=lambda g: g.apps[0].line)

    by_email: dict[str, list[Application]] = defaultdict(list)
    for app in unique:
        if app.email.strip():
            by_email[normalize_label(app.email)].append(app)
    for apps in by_email.values():
        for app in apps:
            others = []
            for other in apps:
                if normalize_label(other.job_title) == normalize_label(app.job_title):
                    continue
                label = f"{other.job_title or '(no job title)'} ({other.manager or 'no hiring manager'})"
                if label not in others:
                    others.append(label)
            app.also_applied = others
    return unique, conflicts


def differing_fields(group: ConflictGroup) -> list[str]:
    sigs = [_signature(a) for a in group.apps]
    return [label for key, label in _COMPARED if len({s[key] for s in sigs}) > 1]
