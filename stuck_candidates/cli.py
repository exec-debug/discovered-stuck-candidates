"""Command line.

    python -m stuck_candidates report data/sample.csv --as-of 2026-12-01
    python -m stuck_candidates serve
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from .config import ConfigError, load_config
from .ingest import InputError
from .render import email_html, email_text, summary_html, summary_text
from .render.common import headline, stale_as_of_hint, subject, unique_slugs
from .report import build_report

EXIT_OK, EXIT_BUG, EXIT_BAD_INPUT = 0, 1, 2


def _as_of(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f'"{text}" is not a date like 2026-12-01 (YYYY-MM-DD).') from None


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m stuck_candidates",
                                description="Find stuck candidates in a Discovered export and draft one email per hiring manager.")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("report", help="Write the emails for a CSV export to a folder.")
    r.add_argument("csv", type=Path, help="The CSV exported from Discovered.")
    r.add_argument("--as-of", type=_as_of, default=None,
                   help="Count days up to this date (YYYY-MM-DD). Default: today.")
    r.add_argument("--out", type=Path, default=Path("out"), help="Folder for the emails (default: out).")
    r.add_argument("--config", type=Path, default=None, help="Use a different rules file (default: the built-in rules.toml).")
    r.add_argument("--print", dest="print_summary", action="store_true", help="Also print the full summary.")

    s = sub.add_parser("serve", help="Start the local web page (drag and drop a CSV).")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-browser", action="store_true", help="Don't open a browser tab.")
    s.add_argument("--config", type=Path, default=None)
    return p


def run_report(args) -> int:
    config = load_config(args.config)
    if not args.csv.is_file():
        print(f"Can't find the file: {args.csv}", file=sys.stderr)
        return EXIT_BAD_INPUT
    as_of = args.as_of or date.today()
    report = build_report(args.csv.read_bytes(), as_of, config, file_name=args.csv.name)

    folder = args.out / f"stuck-candidates-{as_of.isoformat()}"
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for d, name in zip(report.digests, unique_slugs(d.manager for d in report.digests)):
        base = folder / name
        base.with_suffix(".txt").write_text(f"Subject: {subject(d, as_of)}\n\n{email_text(d, report)}", encoding="utf-8")
        base.with_suffix(".html").write_text(email_html(d, report), encoding="utf-8")
        written.append((d, base))
    (folder / "_office-manager-summary.txt").write_text(summary_text(report), encoding="utf-8")
    (folder / "_office-manager-summary.html").write_text(summary_html(report), encoding="utf-8")

    print(f"As of {as_of.isoformat()}: {headline(report)}")
    hint = stale_as_of_hint(report)
    if hint and args.as_of is None:
        print(f"\nNOTE: {hint}\n      e.g. --as-of {report.suggested_as_of.isoformat()}")
    for d, base in written:
        print(f"  {d.manager:<42} {len(d.stuck):>4} stuck  {len(d.date_check):>3} date check  "
              f"{len(d.verify):>3} verify   -> {base.name}.txt / .html")
    warnings = [i for i in report.issues if i.severity != "info"]
    if warnings:
        print(f"\nData quality ({len(warnings)} warning types):")
        for i in warnings:
            print(f"  - {i.message} [{len(i.lines)} row(s)]")
    print(f"\nEvery row accounted for: {report.total_rows} read = "
          + " + ".join(f"{v} {k.replace('_', ' ')}" for k, v in report.reconciliation.items() if v))
    print(f"\nEmails and summary written to: {folder.resolve()}")
    if args.print_summary:
        print("\n" + summary_text(report))
    return EXIT_OK


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")      # never crash on a name the console can't show
        except (AttributeError, ValueError):
            pass
    args = _parser().parse_args(argv)
    try:
        if args.command == "report":
            return run_report(args)
        from .web.server import serve
        return serve(port=args.port, open_browser=not args.no_browser, config=load_config(args.config))
    except (InputError, ConfigError) as exc:
        print(f"Problem: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT
    except UnicodeDecodeError:
        print("Problem: the file's text encoding couldn't be read. In Excel, choose "
              "File > Save As > CSV UTF-8 (Comma delimited), then try that file.", file=sys.stderr)
        return EXIT_BAD_INPUT
