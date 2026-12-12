"""Generate a large, realistic, slightly messy export for load testing.

    python scripts/gen_large_csv.py 10000 tests/fixtures/generated/large_10k.csv

Seeded, so the same command always writes the same file. About 1 row in 25 has a problem
(blank manager, blank or odd date, exact duplicate, conflict, unknown status).
"""
from __future__ import annotations

import csv
import random
import sys
from datetime import date, timedelta
from pathlib import Path

FIRST = ["Ana", "Ben", "Carla", "Dev", "Eli", "Fay", "Hana", "Ivan", "Jade", "Kai", "Lena", "Marco",
         "Nia", "Omar", "Pia", "Quinn", "Rosa", "Sam", "Tara", "Uma", "Vic", "Wes", "Xia", "Yan", "Zoe"]
LAST = ["Brown", "Garcia", "Kim", "Lee", "Lopez", "Nguyen", "Patel", "Reyes", "Santos", "Smith",
        "Wu", "Torres", "Diaz", "Chen", "Ito", "Khan", "Moreau", "Novak", "Okafor", "Silva"]
JOBS = {"HVAC Technician": "Mike Torres", "Plumber": "Mike Torres", "Office Assistant": "Dana Wu",
        "Customer Service Rep": "Dana Wu", "Electrician": "Luis Ortega", "Dispatcher": "Priya Shah",
        "Apprentice": "Sam Okoro", "Estimator": "Kate Byrne"}
STATUSES = ["New candidate", "Send Assessment", "Assessment Completed", "Interview Requested",
            "Interview Scheduled", "Offer Sent", "Rejected"]
HEADER = ["Candidate Name", "Email", "Job Title", "Hiring Manager", "Status", "Status Date",
          "Assessment Score"]


def fmt(d: date, rnd: random.Random) -> str:
    style = rnd.random()
    if style < 0.6:
        return d.isoformat()
    if style < 0.8:
        return d.strftime("%d %b %Y")
    return f"{d.month}/{d.day}/{d.year}"


def generate(n: int, seed: int = 42, end: date = date(2026, 11, 30)) -> list[list[str]]:
    rnd = random.Random(seed)
    rows: list[list[str]] = []
    while len(rows) < n:
        first, last = rnd.choice(FIRST), rnd.choice(LAST)
        email = f"{first}.{last}{rnd.randint(1, 99999)}@example.com".lower()
        job = rnd.choice(list(JOBS))
        status = rnd.choice(STATUSES)
        when = end - timedelta(days=rnd.randint(0, 40))
        score = str(rnd.randint(40, 99)) if rnd.random() < 0.6 else ""
        row = [f"{first} {last}", email, job, JOBS[job], status, fmt(when, rnd), score]
        roll = rnd.random()
        if roll < 0.01:
            row[3] = ""                                  # blank hiring manager
        elif roll < 0.02:
            row[5] = rnd.choice(["", "TBD", "31/31/2026"])  # missing / bad date
        elif roll < 0.025:
            row[4] = "On Hold"                           # unknown status
        rows.append(row)
        if roll > 0.985 and len(rows) < n:
            rows.append(list(row))                       # exact duplicate
        elif 0.97 < roll <= 0.985 and len(rows) < n:
            other = list(row)                            # same job, conflicting status
            other[4] = "New candidate"
            other[5] = (end - timedelta(days=rnd.randint(0, 5))).isoformat()
            rows.append(other)
    return rows[:n]


def write(n: int, path: Path, seed: int = 42) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        w.writerows(generate(n, seed))
    return path


if __name__ == "__main__":
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(f"large_{count}.csv")
    print(f"Wrote {count:,} rows to {write(count, target)}")
