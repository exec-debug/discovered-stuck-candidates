import unittest
from datetime import date

from stuck_candidates.dates import AMBIGUOUS, DMY, MDY, MISSING, MIXED, UNPARSEABLE, infer_order, parse_date


class ParseDate(unittest.TestCase):
    def test_formats_in_sample(self):
        self.assertEqual(parse_date("2026-11-10"), (date(2026, 11, 10), None))
        self.assertEqual(parse_date("12 Nov 2026"), (date(2026, 11, 12), None))
        self.assertEqual(parse_date("11/25/2026", MDY), (date(2026, 11, 25), None))

    def test_other_common_formats(self):
        for text in ["2026-11-12 09:30", "2026-11-12T09:30:00Z", "2026/11/12", "12-Nov-2026",
                     "12 November 2026", "Nov 12 2026", "Nov 12, 2026", "november 12th, 2026",
                     " 12 NOV 2026 ", "11/12/26", "11-12-2026"]:
            with self.subTest(text=text):
                self.assertEqual(parse_date(text, MDY), (date(2026, 11, 12), None))

    def test_slash_order(self):
        self.assertEqual(parse_date("11/12/2026", MDY)[0], date(2026, 11, 12))
        self.assertEqual(parse_date("11/12/2026", DMY)[0], date(2026, 12, 11))
        self.assertEqual(parse_date("11/12/2026", MIXED), (None, AMBIGUOUS))
        # Only one reading possible -> order setting doesn't matter
        self.assertEqual(parse_date("25/11/2026", MDY)[0], date(2026, 11, 25))
        self.assertEqual(parse_date("11/11/2026", MIXED)[0], date(2026, 11, 11))

    def test_problems_never_guessed(self):
        self.assertEqual(parse_date(""), (None, MISSING))
        self.assertEqual(parse_date("   "), (None, MISSING))
        for bad in ["2026-02-30", "13/45/2026", "TBD", "46345", "Smarch 3 2026", "2026-13-01", "n/a"]:
            with self.subTest(bad=bad):
                self.assertEqual(parse_date(bad), (None, UNPARSEABLE))


class InferOrder(unittest.TestCase):
    def test_sample_evidence_is_month_first(self):
        o = infer_order(["11/12/2026", "11/25/2026", "2026-11-10", ""])
        self.assertEqual(o.order, MDY)
        self.assertFalse(o.from_fallback)

    def test_day_first_evidence(self):
        self.assertEqual(infer_order(["25/11/2026", "11/12/2026"]).order, DMY)

    def test_mixed_evidence(self):
        self.assertEqual(infer_order(["25/11/2026", "11/25/2026"]).order, MIXED)

    def test_no_evidence_uses_fallback_and_says_so(self):
        o = infer_order(["11/12/2026"], fallback=DMY)
        self.assertEqual(o.order, DMY)
        self.assertTrue(o.from_fallback)
        self.assertIn("spot-check", o.note)

    def test_no_numeric_dates(self):
        self.assertEqual(infer_order(["2026-11-01", "12 Nov 2026"]).order, "")


if __name__ == "__main__":
    unittest.main()
