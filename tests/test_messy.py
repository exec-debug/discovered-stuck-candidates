"""Messy, empty and reordered/extra-column inputs."""
import unittest

from stuck_candidates.ingest import InputError
from tests.helpers import FIXTURES, SAMPLE, digest, issue, report_for

UNASSIGNED = "Unassigned (Needs Office Manager Review)"


def summary(report):
    """Everything the emails show, independent of column order."""
    return [(d.manager, [(a.name, a.email, a.status, a.days, a.score_raw) for a in d.stuck],
             [a.name for a in d.date_check], [[a.status for a in g.apps] for g in d.verify],
             d.not_yet_count, d.closed_count) for d in report.digests]


class MessyFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = report_for(FIXTURES / "messy.csv")

    def test_nothing_dropped(self):
        self.assertEqual(self.r.total_rows, 16)
        self.assertEqual(self.r.reconciliation, {
            "stuck": 9, "not_yet_stuck": 1, "closed": 1, "needs_date_check": 3,
            "needs_verification": 0, "exact_duplicate_merged": 1, "blank_row": 1})

    def test_odd_headers_matched_and_extra_column_reported(self):
        self.assertEqual(self.r.columns_used["email"], "email")
        self.assertEqual(self.r.columns_used["job_title"], "Job_Title")
        self.assertEqual(self.r.ignored_columns, ["Source"])
        self.assertIsNotNone(issue(self.r, "extra_columns"))

    def test_blank_emails_never_merge_different_people(self):
        mike = digest(self.r, "Mike Torres")
        names = [a.name for a in mike.stuck]
        self.assertIn("Bo Chen", names)
        self.assertIn("Cy Diaz", names)
        cy = next(a for a in mike.stuck if a.name == "Cy Diaz")
        self.assertEqual(cy.duplicate_lines, [5])          # identical row merged
        self.assertEqual(issue(self.r, "exact_duplicate").lines, (5,))
        self.assertEqual(issue(self.r, "missing_email").lines, (3, 4, 5))

    def test_row_level_warnings(self):
        expect = {
            "unknown_status": (6,), "unparseable_date": (7, 16), "future_date": (8,),
            "invalid_score": (9,), "too_many_values": (11,), "missing_status": (15,),
            "too_few_values": (18,), "multiline_row": (13,), "blank_row": (10,),
        }
        for code, lines in expect.items():
            with self.subTest(code):
                self.assertEqual(issue(self.r, code).lines, lines)
        self.assertIsNotNone(issue(self.r, "date_order_assumed"))   # only 11/12/2026: no proof of order
        self.assertIsNotNone(issue(self.r, "manager_spelling"))     # "mike torres" vs "Mike Torres"

    def test_future_dates_do_not_drive_suggested_as_of(self):
        # Fin Hall's 2026-12-20 is an interview date, not a status change; the latest real date is 25 Nov.
        from datetime import date
        from stuck_candidates.report import build_report
        r = build_report((FIXTURES / "messy.csv").read_bytes(), date(2026, 12, 1), today=date(2026, 12, 12))
        self.assertEqual(r.latest_status_date, date(2026, 11, 25))
        self.assertEqual(r.suggested_as_of, date(2026, 11, 26))

    def test_status_and_manager_matching_ignore_case_and_spaces(self):
        gus = next(a for a in digest(self.r, "Mike Torres").stuck if a.line == 9)
        self.assertEqual(gus.rule.name, "Interview Requested")
        self.assertEqual(gus.days, 11)

    def test_routing(self):
        self.assertEqual([a.line for a in digest(self.r, "Dana Wu").stuck], [6])
        self.assertEqual([a.line for a in digest(self.r, "Dana Wu").date_check], [7])
        self.assertEqual([a.line for a in digest(self.r, UNASSIGNED).date_check], [18])
        self.assertEqual(digest(self.r, UNASSIGNED).closed_count, 1)


class EncodingsAndLineEndings(unittest.TestCase):
    def test_same_result_for_lf_crlf_bom_cp1252_utf16(self):
        raw = SAMPLE.read_bytes()
        text = raw.decode("utf-8")
        base = summary(report_for(raw))
        variants = {
            "LF": text.replace("\r\n", "\n").encode(),
            "BOM": b"\xef\xbb\xbf" + raw,
            "cp1252": text.encode("cp1252"),
            "utf-16 (Excel Unicode Text)": text.replace(",", "\t").encode("utf-16"),
            "semicolons": text.replace(",", ";").encode(),
            "trailing newline": raw + b"\r\n",
        }
        for label, data in variants.items():
            with self.subTest(label):
                self.assertEqual(summary(report_for(data)), base)

    def test_cp1252_accents(self):
        data = ("Candidate Name,Email,Job Title,Hiring Manager,Status,Status Date\n"
                "José Peña,jp@example.com,Plumber,Mike Torres,Offer Sent,2026-11-01\n").encode("cp1252")
        r = report_for(data)
        self.assertEqual(digest(r, "Mike Torres").stuck[0].name, "José Peña")
        self.assertIsNotNone(issue(r, "encoding"))


class ReorderedAndExtraColumns(unittest.TestCase):
    def test_identical_report_to_sample(self):
        r = report_for(FIXTURES / "reordered_extra.csv")
        self.assertEqual(summary(r), summary(report_for(SAMPLE)))
        self.assertEqual(r.ignored_columns, ["Notes", "Source"])

    def test_missing_required_column_is_a_clear_error(self):
        with self.assertRaises(InputError) as ctx:
            report_for(FIXTURES / "missing_column.csv")
        self.assertIn('"Hiring Manager"', str(ctx.exception))
        self.assertIn("Columns found", str(ctx.exception))

    def test_same_column_twice_is_a_clear_error(self):
        with self.assertRaises(InputError) as ctx:
            report_for("Name,Candidate Name,Email,Job Title,Hiring Manager,Status,Status Date\n")
        self.assertIn("Two columns", str(ctx.exception))

    def test_no_score_column_is_fine(self):
        r = report_for("Candidate Name,Email,Job Title,Hiring Manager,Status,Status Date\n"
                       "A B,ab@example.com,Plumber,Mike Torres,Offer Sent,2026-11-01\n")
        self.assertEqual(r.reconciliation["stuck"], 1)

    def test_excel_and_binary_files_rejected_politely(self):
        with self.assertRaises(InputError) as ctx:
            report_for((SAMPLE.parent / "sample.xlsx").read_bytes())
        self.assertIn("Save As > CSV", str(ctx.exception))
        with self.assertRaises(InputError):
            report_for(b"abc\x00def")


class EmptyFiles(unittest.TestCase):
    def test_empty_variants_give_clean_empty_report(self):
        for label, data in {
            "0 bytes": (FIXTURES / "empty.csv").read_bytes(),
            "whitespace": b"  \r\n\r\n ",
            "header only": (FIXTURES / "header_only.csv").read_bytes(),
            "header + blank lines": (FIXTURES / "header_only.csv").read_bytes() + b"\r\n,,,,,,\r\n\r\n",
        }.items():
            with self.subTest(label):
                r = report_for(data)
                self.assertEqual(r.digests, [])
                self.assertEqual(r.total_stuck, 0)
                self.assertEqual(sum(r.reconciliation.values()), r.total_rows)
                self.assertIsNone(r.latest_status_date)


class Injection(unittest.TestCase):
    def test_script_name_kept_as_text(self):
        r = report_for(FIXTURES / "messy.csv")
        gus = next(a for a in digest(r, "Mike Torres").stuck if a.line == 9)
        self.assertEqual(gus.name, "<script>alert(1)</script>")   # escaping is the renderer's job; see test_render


if __name__ == "__main__":
    unittest.main()
