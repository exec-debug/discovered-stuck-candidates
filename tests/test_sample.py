"""Golden test: expected results for data/sample.csv as of 2026-12-01, worked out by hand
from the rules table in DONE.md before the engine was run. Line numbers count the header as 1."""
import unittest

from stuck_candidates.models import BUCKETS
from tests.helpers import SAMPLE, digest, issue, report_for

UNASSIGNED = "Unassigned (Needs Office Manager Review)"


class SampleGolden(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = report_for(SAMPLE)

    def test_reconciliation_accounts_for_all_47_rows(self):
        self.assertEqual(self.r.total_rows, 47)
        self.assertEqual(self.r.reconciliation, {
            "stuck": 23, "not_yet_stuck": 10, "closed": 4, "needs_date_check": 5,
            "needs_verification": 4, "exact_duplicate_merged": 1, "blank_row": 0})
        self.assertEqual(sum(self.r.reconciliation.values()), 47)

    def test_managers_and_order(self):
        self.assertEqual([d.manager for d in self.r.digests], ["Dana Wu", "Mike Torres", UNASSIGNED])

    def test_dana_wu(self):
        d = digest(self.r, "Dana Wu")
        # Assessment Completed by score (91, 72, 72, 64; ties by days), then Send Assessment,
        # Interview Scheduled, Offer Sent, each longest-stuck first.
        self.assertEqual([a.line for a in d.stuck], [14, 15, 34, 42, 44, 9, 39, 2, 43, 41, 33, 36, 37])
        self.assertEqual([a.line for a in d.date_check], [20, 46])
        self.assertEqual(d.verify, [])

    def test_mike_torres(self):
        d = digest(self.r, "Mike Torres")
        self.assertEqual([a.line for a in d.stuck], [27, 7, 13, 26, 5])
        self.assertEqual([a.line for a in d.date_check], [3, 4])
        self.assertEqual([[a.line for a in g.apps] for g in d.verify], [[6, 48], [25, 24]])

    def test_unassigned_electricians(self):
        d = digest(self.r, UNASSIGNED)
        self.assertTrue(d.is_unassigned)
        self.assertEqual([a.line for a in d.stuck], [10, 18, 32, 22, 21])
        self.assertEqual([a.line for a in d.date_check], [45])
        self.assertEqual(set(issue(self.r, "missing_manager").lines), {8, 10, 18, 21, 22, 28, 32, 35, 40, 45})

    def test_days_reason_action(self):
        kai = next(a for a in digest(self.r, "Dana Wu").stuck if a.line == 2)
        self.assertEqual((kai.name, kai.status, kai.days), ("Kai Lopez", "Interview Scheduled", 21))
        self.assertEqual("In Interview Scheduled for more than 7 days", kai.rule.reason)
        self.assertIn("Confirm the interview happened", kai.rule.next_action)
        nia = next(a for a in digest(self.r, "Dana Wu").stuck if a.line == 9)
        self.assertEqual(nia.days, 19)          # 11/12/2026 read as 12 Nov (file proves month-first)

    def test_threshold_boundaries(self):
        carla = next(a for a in digest(self.r, "Dana Wu").stuck if a.line == 14)
        self.assertEqual(carla.days, 3)          # Assessment Completed, 3 > 2 -> stuck
        mike = digest(self.r, "Mike Torres")
        self.assertNotIn(19, [a.line for a in mike.stuck])   # Send Assessment, 6 days -> not yet

    def test_conflicts_show_every_row_including_tara_offer(self):
        tara = digest(self.r, "Mike Torres").verify[1]
        self.assertEqual(tara.name, "Tara Reyes")
        statuses = {a.status: a.days for a in tara.apps}
        self.assertEqual(statuses, {"Offer Sent": 7, "New candidate": 1})
        rosa = digest(self.r, "Mike Torres").verify[0]
        self.assertTrue(next(a for a in rosa.apps if a.line == 6).would_be_stuck)
        self.assertEqual(set(issue(self.r, "status_conflict").lines), {6, 48, 24, 25})

    def test_exact_duplicate_merged_and_logged(self):
        hana = next(a for a in digest(self.r, "Mike Torres").stuck if a.line == 5)
        self.assertEqual(hana.duplicate_lines, [47])
        self.assertEqual(issue(self.r, "exact_duplicate").lines, (47,))
        self.assertIn("rows 5, 47", issue(self.r, "exact_duplicate").details[0])

    def test_multi_job_note(self):
        lena = next(a for a in digest(self.r, "Mike Torres").stuck if a.line == 26)
        self.assertEqual(lena.also_applied, ["HVAC Technician (Mike Torres)", "Electrician (no hiring manager)"])

    def test_latest_date_and_suggested_as_of(self):
        self.assertEqual(self.r.latest_status_date.isoformat(), "2026-11-30")
        self.assertEqual(self.r.suggested_as_of.isoformat(), "2026-12-01")
        self.assertEqual(self.r.date_order, "MDY")

    def test_every_bucket_is_known(self):
        self.assertEqual(set(self.r.reconciliation), set(BUCKETS))


if __name__ == "__main__":
    unittest.main()
