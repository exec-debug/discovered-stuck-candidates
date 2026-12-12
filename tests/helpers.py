from datetime import date
from pathlib import Path

from stuck_candidates.config import load_config
from stuck_candidates.report import build_report

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
SAMPLE = ROOT / "data" / "sample.csv"
AS_OF = date(2026, 12, 1)          # day after the latest Status Date in sample.csv
CONFIG = load_config()


def report_for(data, as_of=AS_OF, config=CONFIG):
    if isinstance(data, Path):
        data = data.read_bytes()
    elif isinstance(data, str):
        data = data.encode("utf-8")
    return build_report(data, as_of, config)


def digest(report, manager):
    return next(d for d in report.digests if d.manager == manager)


def issue(report, code):
    return next((i for i in report.issues if i.code == code), None)
