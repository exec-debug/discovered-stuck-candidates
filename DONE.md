# Definition of Done — Weekly Stuck Candidates Reporter

> Written before building. Rules are isolated in configuration so any answer from the customer can be updated without rewriting the pipeline.

## 1. The Problem & Success Criteria
Every Monday, a 60-person home services company's office manager exports applicants from Discovered and spends ~2 hours manually identifying stuck candidates and emailing each hiring manager their list.

**Done means:**
- The office manager drops in a weekly CSV export (or runs a single CLI command) and gets one clean, ready-to-send stuck-candidates email per hiring manager in seconds.
- Each stuck candidate shows: **candidate name, email, job title, current status, why they are stuck, days stuck, assessment score (if present), and a specific next action**.
- Nothing is silently dropped or guessed: messy rows (missing owner, missing date, conflicting duplicates, unparseable dates) are surfaced in a plain-English **Data Quality & Exceptions** section for the office manager.
- Runs locally from the README in under 2 minutes (well under the 10-minute target) with zero database, auth, or external API setup.
- Verified on normal, messy, empty, reordered/extra-column, and 10,000+ row CSVs.

## 2. "Stuck" Rules (Configurable Defaults)
All time thresholds are evaluated against an explicit **as-of date** (defaults to today; overridable via `--as-of YYYY-MM-DD` or the UI date picker so historical exports like Nov 2026 are reproducible). Because an old export evaluated against today makes nearly everything look stuck, the report always shows the **latest Status Date in the file**, and the UI offers a one-click button to set the as-of date to the day after it (e.g. `2026-12-01` for `sample.csv`).

| Status (case-insensitive) | Stuck Rule (Default) | Why Stuck | Suggested Next Action |
|---|---|---|---|
| `Assessment Completed` | **> 2 days** in status (or any row past threshold) | Finished assessment, no outreach yet | Review score and call candidate to schedule an interview (or reject). |
| `Interview Requested` | **> 3 days** in status | Invited to interview, never booked | Follow up by phone/text to lock in an interview slot or close out. |
| `New candidate` | **> 7 days** in status | Sitting in New Candidate for over a week | Screen application and send assessment or reject. |
| `Send Assessment` | **> 7 days** in status | Assessment sent/pending for over a week | Confirm assessment was sent and nudge candidate to complete it. |
| `Interview Scheduled` | **> 7 days** past `Status Date` *(v1 assumes stage-entry date; see §5 Q1)* | Sitting in Interview Scheduled for over a week | Confirm interview happened and move to Offer or Rejected (or reschedule). |
| `Offer Sent` | **> 7 days** in status | Offer open for over a week with no decision | Follow up with candidate on offer status and timeline. |
| `Rejected` | **Never stuck** (terminal status) | — | Excluded from stuck lists. |
| Unknown / unmapped status | **> 7 days** in status + warning | Sitting in unrecognized status for over a week | Review status in Discovered and move candidate to next stage. |

*Note on `Assessment Score`:* Used to sort priority within each hiring manager's list (higher score first for `Assessment Completed`), **not** to infer status, because scores in the export sometimes appear on `Send Assessment` or are blank on `Assessment Completed`.

## 3. Handling Messy Data (Never Crash, Never Silently Drop)
- **Blank `Hiring Manager`:** Routed to an **"Unassigned / Needs Office Manager Review"** digest so no candidate disappears (e.g., all 10 Electrician rows in the sample export).
- **Blank or unparseable `Status Date`:** Never guessed. Flagged under **Needs Date Check** inside the relevant manager's digest (and in the Data Quality summary) with `Days stuck: Unknown`, unless the status is terminal (`Rejected`).
- **Mixed date formats:** Parse `YYYY-MM-DD`, `DD Mon YYYY`, and `MM/DD/YYYY` cleanly. Infer `MM/DD/YYYY` vs `DD/MM/YYYY` at the file level from unambiguous slash dates (e.g., `11/25/2026` proves US `MM/DD/YYYY`), and note any ambiguous slash dates in the audit log.
- **Duplicates vs. multi-job applicants:** Identity key is `(normalized_email, normalized_job_title)`.
  - **Exact duplicates** (same email, job, status, date — e.g., Hana Lee rows 5 & 47): deduplicate to one row and log the count.
  - **Same person, different jobs** (e.g., Lena Lee across HVAC, Electrician, Plumber): keep as separate applications, with a subtle note that the candidate also applied to other open roles.
  - **Same person, same job, conflicting status/date** (e.g., Rosa Lopez / Plumber; Tara Reyes / HVAC Technician): do **not** pick a winner. **Every** conflicting row is shown in the hiring manager's email under **Needs Verification** (each with its own days-in-status and whether it would be stuck), plus a **Duplicate / Status Conflict** warning in the Data Quality section.
    - *Decision (2026-12-12), replacing the original "keep the latest-dated row" rule:* in both sample conflicts the newer row is `New candidate`. Keeping only the latest row would hide Tara Reyes's older `Offer Sent` (24 Nov) and Rosa Lopez's `Interview Scheduled` (17 Nov, stuck) — exactly the candidates the manager most needs to see. Whether these are re-applications or status resets is a customer question (§5 Q2), so the v1 decision is to show both and let a human decide.
  - **Blank `Email`:** never used as an identity. Two different people with a blank email and the same job are **not** merged; each blank-email row is its own application, except rows that are identical in every field (true exact duplicates), which are merged. Every blank-email row gets a **Missing Email** warning.
- **Reordered or extra columns:** Match columns by normalized header name (case- and whitespace-insensitive); ignore unknown extra columns without failing; return a clear error if required columns are missing.
- **Empty & large files:** Empty CSV (0 rows or headers only) produces a clean "No stuck candidates found" report with zero crashes. 10,000+ row CSVs process in under a few seconds using streaming/linear-time passes. The local web UI rejects uploads over **25 MB** with a plain-English message (a 10,000-row export is roughly 1 MB).
- **Every row is accounted for:** each input row lands in exactly one bucket (stuck, not yet stuck, closed/terminal, needs date check, needs verification, merged exact duplicate, blank row). The report prints this reconciliation, and the code refuses to produce a report whose buckets do not add up to the number of rows read.

## 4. Output Format & Why
**Local Web UI + CLI generating ready-to-send per-manager email drafts (plain text + HTML) and downloadable files.**
- **Why:** An office manager at a 60-person home services company should not have to open a terminal on Monday morning. Drag-and-drop CSV upload, an as-of date picker, a clear data-quality banner, and one-click **Copy Email** / **Download HTML** per hiring manager removes the 2-hour chore immediately—while the underlying CLI + tested core engine makes automated testing, benchmarking (10,000+ rows), and future scheduled automation trivial.

## 5. Customer Questions & v1 Decisions

These are the questions we would have asked the customer before building. For each one, v1 moves forward with a clear, documented decision; if the customer answers differently, the change is a `rules.toml` setting or a small v1.1 addition, not a rewrite.
1. **Status Date semantics for `Send Assessment` and `Interview Scheduled`:** Does `Status Date` mean when the candidate entered that stage, or for `Interview Scheduled` can it be a future interview date?
   **v1 decision & why:** Treat `Status Date` as the date the candidate **entered** the stage, so `Send Assessment` and `Interview Scheduled` are stuck after **> 7 days**. If a `Status Date` is **after** the as-of date (for example, an `Interview Scheduled` row that holds the interview date itself), days in status come out negative, so the row is **never** flagged as stuck, and it gets a Data Quality warning instead. Future dates are also ignored when suggesting the as-of date. Every threshold lives in `rules.toml`, so a different reading can be applied without code changes.
2. **Conflicting same-role rows (e.g., Tara Reyes, Rosa Lopez):** When the same candidate appears twice for the same job with a newer `New candidate` row alongside an older `Offer Sent` or `Interview Scheduled` row, is that a re-application or a status reset—and should the manager see the more advanced stage or the latest date?
   **v1 decision & why:** Show **every** conflicting row under **Needs Verification** in the hiring manager's email, plus a Duplicate / Status Conflict warning in Data Quality, instead of keeping only the newest row. In `sample.csv` the newest row in both conflicts is `New candidate`, so keeping only the newest would hide Tara Reyes's older `Offer Sent` and Rosa Lopez's stuck `Interview Scheduled`: the exact candidates a manager needs to see. Showing both lets a human decide instead of the tool guessing.
3. **Blank Hiring Manager rows (all 10 Electricians):** Should unassigned roles go to the office manager in a separate "Unassigned" email, or map to a default owner?
   **v1 decision & why:** Route rows with a blank `Hiring Manager` into a separate **"Unassigned (Needs Office Manager Review)"** digest for the office manager, and flag them in Data Quality. Guessing an owner could send candidates to the wrong manager, and dropping them would lose candidates silently; this keeps all 10 Electrician candidates in the sample visible.
4. **Threshold tuning (for real rollout):** Are 2 days (`Assessment Completed`), 3 days (`Interview Requested`), and 7 days (all other active stages) the right cutoffs, and should `Offer Sent` be included or tracked separately?
   **v1 decision & why:** Use **2 days** for `Assessment Completed`, **3 days** for `Interview Requested`, and **7 days** for every other active stage, **including `Offer Sent`** (the brief names candidates "sitting more than a week in one status"). All cutoffs are isolated in `rules.toml`, so they can be tuned, or `Offer Sent` tracked separately, without code changes.
5. **Delivery preference (for real rollout):** Does the office manager want to review and paste into Gmail/Outlook each Monday, or eventually auto-send on a Monday 8 AM schedule?
   **v1 decision & why:** A local web UI with one-click **Copy Email**, **Download HTML**, and **Print / Save PDF** per hiring manager (plus the CLI), so the office manager reviews each email and sends it from Gmail or Outlook herself. This needs zero OAuth, SMTP, or account setup, keeps a human in the loop on day one, and the tested core engine makes scheduled draft creation or auto-send straightforward to add in v2 once the customer approves it.
6. **Real export schema: hiring manager emails and export timestamp.** Real exports will vary from sample.csv, so these are documented assumptions with easy-to-change defaults, not blockers:
   - **Hiring manager email address.** *Assumption:* the export has only the manager's **name** (as in sample.csv), not their email. v1 therefore generates a ready-to-paste email per manager (Copy Email + copy subject, or the .txt/.html files) and the office manager adds the recipient. *Question for the customer:* does the real export include a manager email column? *If yes (v1.1):* map the column in rules.toml and fill the To: line or create Gmail/Outlook drafts directly.
   - **Export timestamp.** *Assumption:* the export has no "exported at" date, so v1 defaults the **as-of date to today**, with a one-click override (the --as-of YYYY-MM-DD flag, the date picker, or the button that sets as-of to the day after the latest Status Date) so historical exports stay reproducible. *Question for the customer:* does the real export carry an export timestamp, and is it in the file or only in the filename? *If yes (v1.1):* default as-of to that timestamp instead of today.
   - **Other schema drift.** Columns are matched by normalized header name, so a different column order or an extra column the tool has never seen is ignored and listed in the report; a missing required column gives a plain-English error naming it. Column names are configurable in rules.toml.
