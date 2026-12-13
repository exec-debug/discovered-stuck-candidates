"""Load and validate rules.toml. A bad config fails loudly with a plain-English message."""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_CONFIG_PATH = Path(__file__).with_name("rules.toml")

FIELDS = (
    "candidate_name",
    "email",
    "job_title",
    "hiring_manager",
    "status",
    "status_date",
    "assessment_score",
)


class ConfigError(ValueError):
    """rules.toml is missing, unreadable or has an invalid value."""


def normalize_label(text: str) -> str:
    """Lower-case, treat '_' as a space, collapse whitespace. Used for statuses and headers."""
    return re.sub(r"\s+", " ", text.replace("﻿", "").replace("_", " ")).strip().lower()


@dataclass(frozen=True)
class StatusRule:
    name: str
    terminal: bool
    threshold_days: int | None
    reason: str
    next_action: str
    sort_by_score: bool
    order: int
    known: bool = True


@dataclass(frozen=True)
class Config:
    statuses: tuple[StatusRule, ...]
    status_lookup: dict[str, StatusRule]
    unknown_rule: StatusRule
    unassigned_label: str
    slash_date_fallback: str
    column_aliases: dict[str, tuple[str, ...]]
    required_fields: tuple[str, ...]
    source: str = field(default="")

    def rule_for(self, status: str) -> StatusRule:
        return self.status_lookup.get(normalize_label(status), self.unknown_rule)


def _require(table: dict, key: str, kind: type, where: str):
    if key not in table:
        raise ConfigError(f"{where}: missing '{key}'.")
    value = table[key]
    if kind is int and isinstance(value, bool):
        raise ConfigError(f"{where}: '{key}' must be a whole number, got {value!r}.")
    if not isinstance(value, kind):
        raise ConfigError(f"{where}: '{key}' must be {kind.__name__}, got {value!r}.")
    if kind is str and not value.strip():
        raise ConfigError(f"{where}: '{key}' must not be blank.")
    if kind is int and value < 0:
        raise ConfigError(f"{where}: '{key}' must be 0 or more, got {value}.")
    return value


def load_config(path: str | Path | None = None) -> Config:
    path = Path(path) if path else DEFAULT_CONFIG_PATH
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"Rules file not found: {path}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Rules file {path.name} is not valid TOML: {exc}") from None
    return parse_config(data, source=str(path))


_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")


def _fill_threshold(text: str, threshold: int | None, where: str, field: str) -> str:
    """Put the configured threshold into reason/next-step text.

    {threshold_days} -> the number ("7"); {threshold} -> with its unit ("7 days", "1 day").
    Any other {placeholder} is a typo and stops the tool with a clear message.
    """
    def sub(m: re.Match) -> str:
        key = m.group(1).strip()
        if threshold is not None and key == "threshold_days":
            return str(threshold)
        if threshold is not None and key == "threshold":
            return f"{threshold} day" if threshold == 1 else f"{threshold} days"
        allowed = "{threshold_days} or {threshold}" if threshold is not None else "no placeholders"
        raise ConfigError(f"{where}: '{field}' contains {{{m.group(1)}}}; it can use {allowed}.")
    return _PLACEHOLDER.sub(sub, text)


def parse_config(data: dict, source: str = "") -> Config:
    settings = data.get("settings")
    if not isinstance(settings, dict):
        raise ConfigError("rules.toml: missing [settings] section.")

    unknown_days = _require(settings, "unknown_status_threshold_days", int, "[settings]")
    unknown = StatusRule(
        name="(unrecognized status)",
        terminal=False,
        threshold_days=unknown_days,
        reason=_fill_threshold(_require(settings, "unknown_status_reason", str, "[settings]"),
                               unknown_days, "[settings]", "unknown_status_reason"),
        next_action=_fill_threshold(_require(settings, "unknown_status_next_action", str, "[settings]"),
                                    unknown_days, "[settings]", "unknown_status_next_action"),
        sort_by_score=False,
        order=10_000,
        known=False,
    )
    fallback = _require(settings, "slash_date_fallback", str, "[settings]").upper()
    if fallback not in ("MDY", "DMY"):
        raise ConfigError(f"[settings]: slash_date_fallback must be \"MDY\" or \"DMY\", got {fallback!r}.")

    raw_statuses = data.get("status")
    if not isinstance(raw_statuses, list) or not raw_statuses:
        raise ConfigError("rules.toml: needs at least one [[status]] section.")

    statuses: list[StatusRule] = []
    lookup: dict[str, StatusRule] = {}
    for i, raw in enumerate(raw_statuses, 1):
        where = f"[[status]] #{i}"
        name = _require(raw, "name", str, where)
        where = f"[[status]] \"{name}\""
        terminal = raw.get("terminal", False)
        if not isinstance(terminal, bool):
            raise ConfigError(f"{where}: 'terminal' must be true or false.")
        if terminal:
            rule = StatusRule(name, True, None, raw.get("reason", ""), raw.get("next_action", ""),
                              False, i)
        else:
            days = _require(raw, "threshold_days", int, where)
            rule = StatusRule(
                name=name,
                terminal=False,
                threshold_days=days,
                reason=_fill_threshold(_require(raw, "reason", str, where), days, where, "reason"),
                next_action=_fill_threshold(_require(raw, "next_action", str, where), days, where, "next_action"),
                sort_by_score=bool(raw.get("sort_by_score", False)),
                order=i,
            )
        aliases = raw.get("aliases", [])
        if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
            raise ConfigError(f"{where}: 'aliases' must be a list of text values.")
        for label in [name, *aliases]:
            key = normalize_label(label)
            if key in lookup and lookup[key] is not rule:
                raise ConfigError(f"{where}: \"{label}\" is already used by status \"{lookup[key].name}\".")
            lookup[key] = rule
        statuses.append(rule)

    columns = data.get("columns")
    if not isinstance(columns, dict):
        raise ConfigError("rules.toml: missing [columns] section.")
    aliases_by_field: dict[str, tuple[str, ...]] = {}
    seen: dict[str, str] = {}
    for fname in FIELDS:
        values = columns.get(fname)
        if not isinstance(values, list) or not values or not all(isinstance(v, str) for v in values):
            raise ConfigError(f"[columns]: '{fname}' must be a non-empty list of header names.")
        normed = tuple(normalize_label(v) for v in values)
        for v in normed:
            if v in seen and seen[v] != fname:
                raise ConfigError(f"[columns]: header \"{v}\" is listed under both '{seen[v]}' and '{fname}'.")
            seen[v] = fname
        aliases_by_field[fname] = normed
    required = columns.get("required", [])
    if not isinstance(required, list) or any(r not in FIELDS for r in required):
        raise ConfigError(f"[columns]: 'required' must only list these fields: {', '.join(FIELDS)}.")

    return Config(
        statuses=tuple(statuses),
        status_lookup=lookup,
        unknown_rule=unknown,
        unassigned_label=_require(settings, "unassigned_label", str, "[settings]"),
        slash_date_fallback=fallback,
        column_aliases=aliases_by_field,
        required_fields=tuple(required),
        source=source,
    )
