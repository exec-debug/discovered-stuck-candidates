# Weekly Stuck Candidates

Every Monday, drop in the applicant export from Discovered and get **one ready-to-send email per hiring manager** listing their stuck candidates: why each one is stuck, how many days they've been stuck, and the suggested next step.

Messy rows are never dropped or guessed at. Rows with a missing manager, a missing or unreadable date, duplicates or conflicting rows are listed in a **Data quality** section, and every row in the file is accounted for.

- No database, no login, no internet connection needed. Your file never leaves your computer.
- Needs only Python. There's nothing else to install.

---

## 1. Set up (once, about 2 minutes)

1. Install **Python 3.11 or newer** from <https://www.python.org/downloads/>.
   On Windows, tick **"Add python.exe to PATH"** on the first screen of the installer.
   (Already have Python? Check with `python --version` on Windows, or `python3 --version` on Mac/Linux.)
2. Download this folder (or `git clone` it) anywhere on your computer.

That's it.

## 2. Every Monday: use the web page

**Windows:** double-click **`start.bat`**.
**Mac:** open Terminal in this folder and run `./start.sh`.
(Or, on any computer: `python -m stuck_candidates serve` on Windows, `python3 -m stuck_candidates serve` on Mac/Linux.)

A browser tab opens at <http://127.0.0.1:8765>. Keep the black window open while you use the page; close it when you're done.

1. **Drag the CSV export** onto the page (or click the box to choose it). To try the tool first, click **Load sample.csv**.
2. Check the **as-of date**. Days are counted up to this date, and it defaults to today.
   The blue banner shows the latest Status Date in the file. If you're running an older export, click **Set as-of to …** so day counts match when the file was exported.
3. Read the yellow **Data quality** banner (click it to see the rows involved).
4. For each hiring manager:
   - **Copy Email** copies the formatted email. Paste it into Gmail or Outlook, add the subject (**copy subject**) and send.
   - **Download HTML** saves the email as a file.
   - **Preview email** shows exactly what they'll get.
5. The **Unassigned** card lists candidates with no Hiring Manager in Discovered. That one is for you.
6. **Download office manager summary** gives you the data-quality list and the row count check, if you want a record.

## 3. Or use the command line

```
python -m stuck_candidates report data/sample.csv --as-of 2026-12-01     # Windows
python3 -m stuck_candidates report data/sample.csv --as-of 2026-12-01    # Mac/Linux
```

This writes one `.txt` (with a `Subject:` line) and one `.html` per hiring manager, plus `_office-manager-summary.txt/.html`, into `out/stuck-candidates-2026-12-01/`, and prints a summary:

```
As of 2026-12-01: 23 stuck candidates in 47 rows: 18 for 2 hiring managers, 5 with no hiring manager.
  Dana Wu                                      13 stuck    2 date check    0 verify   -> dana-wu.txt / .html
  Mike Torres                                   5 stuck    2 date check    2 verify   -> mike-torres.txt / .html
  Unassigned (Needs Office Manager Review)      5 stuck    1 date check    0 verify   -> unassigned-needs-office-manager-review.txt / .html
...
Every row accounted for: 47 read = 23 stuck + 10 not yet stuck + 4 closed + 5 needs date check + 4 needs verification + 1 exact duplicate merged
```

Options: `--as-of YYYY-MM-DD` (default today), `--out FOLDER`, `--config my-rules.toml`, `--print` (show the full summary). It exits with code 0 on success and 2 for a problem with the file or rules (with a plain message, never a crash dump).

## 4. What "stuck" means

Days are counted from the row's **Status Date** to the **as-of date**. A candidate is stuck when the days are **more than** the limit, so with a limit of 2, day 3 is stuck and day 2 is not.

| Status | Stuck after | Suggested next step |
|---|---|---|
| Assessment Completed | 2 days | Review the score and call to schedule an interview (or reject). Highest score listed first. |
| Interview Requested | 3 days | Follow up by phone/text to book a slot, or close out. |
| New candidate | 7 days | Screen and send the assessment, or reject. |
| Send Assessment | 7 days | Confirm it was sent and nudge the candidate. |
| Interview Scheduled | 7 days | Confirm the interview happened; move to Offer or Rejected. |
| Offer Sent | 7 days | Follow up on the offer and timeline. |
| Rejected | never | Closed; not listed, unless the same person has another row for the same job with a different status. Then every row, Rejected included, is shown under **Needs verification**. |
| Anything else | 7 days | Check the status in Discovered (and a warning is shown). |

The full reasoning, including the questions still open with the customer, is in [DONE.md](DONE.md).

### Changing the rules

Every limit, status name, reason, next step and column name lives in one file: **[`stuck_candidates/rules.toml`](stuck_candidates/rules.toml)**. It's commented in plain English. For example, to give Offer Sent 10 days, change `threshold_days = 7` under `name = "Offer Sent"` to `10`. Restart the page (or rerun the command) to use the new rules. If the file has a mistake, the tool says exactly what and where instead of running with bad rules.

## 5. How messy data is handled

| In the export | What the tool does |
|---|---|
| No Hiring Manager | Listed in the **Unassigned** email (for the office manager) and flagged. |
| No Status Date, or one it can't read | Listed under **Needs date check** in the manager's email; never guessed. |
| Dates like `2026-11-12`, `12 Nov 2026`, `11/12/2026` | All read. Whether `11/12` is 12 Nov or 11 Dec is decided from the rest of the file (e.g. `11/25/2026` proves month-first) and noted. |
| Status Date in the future | Not counted as stuck; flagged (may be an interview date). |
| The same row twice | Merged into one, and noted. Rows with no email are merged only when every field is exactly the same. |
| Same person, same job, different status/date (e.g. Tara Reyes) | **Every** row is shown under **Needs verification**. The tool doesn't pick one, so an older stuck status (like an Offer Sent) is never hidden. |
| Same person, different jobs | Listed per job, with "Also applied to: …". |
| No email | Never matched to anyone by email; flagged. Only an exact copy of the same row (every field identical) is merged. |
| Columns in another order, different capitalization, extra columns | Matched by name; extra columns are ignored and listed. |
| A required column missing | Clear message naming the column; no report. |
| Empty file, or headers only | A clean "no candidates" result. |
| Excel `.xlsx` instead of CSV | Asks you to save as CSV. |
| Semicolon/tab separated, Excel "Unicode text", Windows accents | All read. |
| 10,000+ rows | About 0.2 seconds for 10,000 rows; about 2 seconds for 100,000. |
| File over 25 MB in the web page | Refused with a message (a weekly export is usually well under 5 MB). |

**Every row accounted for.** Each row lands in exactly one group: stuck, needs date check, needs verification, not stuck yet, closed, merged duplicate, or blank. The page and summary show the counts, and the tool refuses to produce a report if they don't add up.

## 6. Checking it works (for developers)

```
python -m unittest -v      # Windows
python3 -m unittest -v     # Mac/Linux
```

There are 85 tests using only the standard library. They cover:

- the sample file against hand-worked expected results (`tests/test_sample.py`)
- messy, empty, re-ordered and extra-column files, encodings and line endings (`tests/test_messy.py`)
- dates, rules config, emails and HTML escaping, the CLI, and the web server (upload limit, parallel requests)
- **10,000 and 100,000 row files** generated by `scripts/gen_large_csv.py` (timings are printed)

Test files are in `tests/fixtures/`. Screenshots of the page on the sample, messy and broken files are in `docs/screenshots/`.

### Layout

```
stuck_candidates/
  rules.toml      ← the only file to edit when rules change
  config.py       loads and checks rules.toml
  ingest.py       reads the CSV: encodings, headers, odd rows
  dates.py        date formats and month/day order
  dedupe.py       duplicates, conflicts, multi-job candidates
  rules.py        is this candidate stuck?
  report.py       runs the steps above and checks every row is accounted for
  render/         plain-text and HTML emails, office manager summary
  cli.py          command line
  web/            local web page (Python's built-in server, this computer only)
```
