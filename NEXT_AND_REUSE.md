# What I'd Build Next, and What Can Be Reused

## What I would build next for this customer

The office manager's Monday routine now takes minutes instead of two hours, but she still exports the CSV and copies each email by hand. Next, in order:

1. **Remove the manual steps.** Pull weekly applicant data straight from Discovered through its API (or a scheduled export), and create a draft for each hiring manager in Gmail or Outlook every Monday at 8 AM, using a list that matches manager names to email addresses. She would only review and send.
2. **Remember last week.** A small history (SQLite first, Postgres later) lets managers see "still stuck from last week (2nd reminder)" versus newly stuck candidates, and mark someone "already contacted" or snooze them for a week.
3. **Link to Discovered.** Each candidate row would link to that person's Discovered profile, so a manager can act in one click.

## What can be reused across Discovered's ~200 customers

- **The core pipeline is customer-agnostic.** Reading the export, parsing dates in different formats, detecting duplicate or conflicting rows, confirming every row is accounted for, and writing the plain-English Data Quality report work the same for any customer.
- **Rules live in one settings file.** Every threshold, status name, and next step is in `rules.toml`, so onboarding customers #2 to #200 is a settings change, not new code. Those settings could later live in each customer's account.
- **The same engine can power other reports.** "Read the export, apply rules, group by person, write a clear email" extends into a reusable Discovered Digest Engine: weekly hiring-manager nudges, recruiter response-time alerts, or executive funnel summaries, all from Discovered's own data instead of one-off spreadsheets.
