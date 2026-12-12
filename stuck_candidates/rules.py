"""Stuck evaluation: pure function of (application, as-of date). Thresholds come from rules.toml."""
from __future__ import annotations

from datetime import date

from .models import DATE_CHECK, NOT_YET, STUCK, TERMINAL, Application


def evaluate(app: Application, as_of: date) -> str:
    """Fill in days / would_be_stuck on the application and return its outcome bucket."""
    if app.status_date is not None:
        app.days = (as_of - app.status_date).days
        threshold = app.rule.threshold_days
        app.would_be_stuck = (not app.rule.terminal and threshold is not None
                              and app.days > threshold)
    if app.rule.terminal:
        return TERMINAL
    if app.status_date is None:
        return DATE_CHECK
    return STUCK if app.would_be_stuck else NOT_YET


def stuck_sort_key(app: Application):
    """Statuses in rules.toml order; within a status, highest score first if configured, else longest stuck."""
    score_key = -(app.score if app.score is not None else -1) if app.rule.sort_by_score else 0
    return (app.rule.order, score_key, -(app.days or 0), app.name.lower(), app.line)
