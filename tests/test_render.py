import unittest

from stuck_candidates.render import email_html, email_text, summary_html, summary_text
from stuck_candidates.render.common import subject
from stuck_candidates.serialize import report_to_dict
from tests.helpers import FIXTURES, SAMPLE, digest, report_for


class Emails(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = report_for(SAMPLE)

    def test_every_listed_candidate_appears_with_reason_days_and_action(self):
        for d in self.r.digests:
            text, html = email_text(d, self.r), email_html(d, self.r)
            for a in d.stuck:
                for needle in (a.name, a.email, a.job_title, a.rule.reason, a.rule.next_action,
                               f"for {a.days} day"):
                    self.assertIn(needle, text, (d.manager, a.line, needle))
                self.assertIn(a.email, html)
            for a in d.date_check:
                self.assertIn(f"(row {a.line})", text)
            for g in d.verify:
                for a in g.apps:
                    self.assertIn(f"row {a.line}:", text)

    def test_tara_offer_visible_in_mike_email(self):
        text = email_text(digest(self.r, "Mike Torres"), self.r)
        self.assertIn("row 25: Offer Sent, since 24 Nov 2026 (7 days)", text)
        self.assertIn("row 6: Interview Scheduled, since 17 Nov 2026 (14 days), score 85 - would be STUCK", text)

    def test_subject_and_greeting(self):
        d = digest(self.r, "Dana Wu")
        self.assertEqual(subject(d, self.r.as_of),
                         "Stuck candidates for Dana Wu: 13 stuck candidates, 2 to check (as of 1 Dec 2026)")
        self.assertTrue(email_text(d, self.r).startswith("Hi Dana,"))
        un = self.r.digests[-1]
        self.assertTrue(email_text(un, self.r).startswith("Hi,\n\nThese candidates have no Hiring Manager"))

    def test_summary_has_reconciliation_and_issues(self):
        s = summary_text(self.r)
        self.assertIn("EVERY ROW ACCOUNTED FOR: 47 rows read", s)
        self.assertIn("No Hiring Manager", s)
        self.assertIn("rows 5, 47: Hana Lee", s)
        self.assertIn("47 rows read", summary_html(self.r))

    def test_json_payload(self):
        payload = report_to_dict(self.r)
        self.assertEqual(payload["suggested_as_of"], "2026-12-01")
        self.assertEqual([m["stuck"] for m in payload["managers"]], [13, 5, 5])
        self.assertEqual(sum(x["count"] for x in payload["reconciliation"]), 47)
        mike = payload["managers"][1]
        self.assertNotIn("<title>", mike["html_body"])      # clipboard gets the body only
        self.assertIn("<title>", mike["html"])              # download gets a full page


class Safety(unittest.TestCase):
    def test_html_is_escaped(self):
        r = report_for(FIXTURES / "messy.csv")
        html = email_html(digest(r, "Mike Torres"), r)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<script>", summary_html(r))

    def test_nothing_stuck_email(self):
        r = report_for("Candidate Name,Email,Job Title,Hiring Manager,Status,Status Date\n"
                       "A B,ab@example.com,Plumber,Mike Torres,Offer Sent,2026-11-30\n")
        d = digest(r, "Mike Torres")
        self.assertIn("nothing stuck this week", subject(d, r.as_of))
        self.assertIn("Good news", email_text(d, r))

    def test_empty_file_summary(self):
        r = report_for(b"")
        self.assertIn("No candidates in this file", summary_text(r))
        self.assertEqual(report_to_dict(r)["managers"], [])


if __name__ == "__main__":
    unittest.main()
