"""Regression tests for the five issues found in the second-opinion audit."""
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from stuck_candidates.config import ConfigError, parse_config
from stuck_candidates.dates import DMY, MDY, UNPARSEABLE, infer_order, parse_date
from stuck_candidates.ingest import InputError, decode
from stuck_candidates.render.common import unique_slugs
from stuck_candidates.serialize import report_to_dict
from tests.helpers import ROOT, digest, issue, report_for
from tests.test_config import raw_config

HEADER = "Candidate Name,Email,Job Title,Hiring Manager,Status,Status Date,Assessment Score\n"


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "stuck_candidates", *map(str, args)], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8")


class ManagerFilenameCollisions(unittest.TestCase):
    CSV = (HEADER
           + "Al One,al@example.com,Plumber,Anne-Marie,New candidate,2026-11-01,\n"
           + "Bo Two,bo@example.com,Plumber,Anne Marie,New candidate,2026-11-01,\n"
           + "Cy Three,cy@example.com,Plumber,ANNE  marie!,New candidate,2026-11-01,\n")

    def test_unique_slugs(self):
        self.assertEqual(unique_slugs(["Anne-Marie", "Anne Marie", "Dana Wu", "anne marie!"]),
                         ["anne-marie", "anne-marie-2", "dana-wu", "anne-marie-3"])
        # a real name that already ends in -2 doesn't get clobbered either
        self.assertEqual(unique_slugs(["Anne Marie", "Anne Marie 2", "Anne-Marie"]),
                         ["anne-marie", "anne-marie-2", "anne-marie-3"])

    def test_cli_writes_every_manager_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv = Path(tmp) / "collide.csv"
            csv.write_text(self.CSV, encoding="utf-8")
            p = run_cli("report", csv, "--as-of", "2026-12-01", "--out", tmp)
            self.assertEqual(p.returncode, 0, p.stderr)
            folder = Path(tmp) / "stuck-candidates-2026-12-01"
            txt = sorted(f.name for f in folder.glob("anne-marie*.txt"))
            self.assertEqual(txt, ["anne-marie-2.txt", "anne-marie-3.txt", "anne-marie.txt"])
            bodies = "".join((folder / n).read_text(encoding="utf-8") for n in txt)
            for name in ("Al One", "Bo Two", "Cy Three"):
                self.assertIn(name, bodies)

    def test_web_download_slugs_are_unique(self):
        data = report_to_dict(report_for(self.CSV))
        slugs = [m["slug"] for m in data["managers"]]
        self.assertEqual(len(slugs), len(set(slugs)), slugs)


class ThresholdWording(unittest.TestCase):
    def test_reason_follows_configured_threshold(self):
        data = raw_config()
        for s in data["status"]:
            if s["name"] == "New candidate":
                s["threshold_days"] = 2
            if s["name"] == "Offer Sent":
                s["threshold_days"] = 1
        cfg = parse_config(data)
        self.assertEqual(cfg.rule_for("New candidate").reason, "Sitting in New Candidate for more than 2 days")
        self.assertEqual(cfg.rule_for("Offer Sent").reason, "Offer open for more than 1 day with no decision")
        self.assertNotIn("week", cfg.rule_for("New candidate").reason)

    def test_email_uses_new_wording(self):
        data = raw_config()
        for s in data["status"]:
            if s["name"] == "New candidate":
                s["threshold_days"] = 2
        r = report_for(HEADER + "Al One,al@example.com,Plumber,Dana Wu,New candidate,2026-11-25,\n",
                       config=parse_config(data))
        from stuck_candidates.render import email_text
        self.assertIn("more than 2 days", email_text(digest(r, "Dana Wu"), r))

    def test_threshold_days_number_and_unknown_status(self):
        data = raw_config()
        data["status"][0]["reason"] = "Waiting over {threshold_days} days"
        data["settings"]["unknown_status_threshold_days"] = 4
        cfg = parse_config(data)
        self.assertEqual(cfg.statuses[0].reason, "Waiting over 2 days")
        self.assertEqual(cfg.rule_for("On Hold").reason,
                         "Sitting in an unrecognized status for more than 4 days")

    def test_typo_placeholder_fails_loudly(self):
        data = raw_config()
        data["status"][0]["reason"] = "Waiting {threshhold_days}"
        with self.assertRaisesRegex(ConfigError, "threshhold_days"):
            parse_config(data)


class StrictDates(unittest.TestCase):
    def test_trailing_garbage_and_mixed_separators_rejected(self):
        for bad in ("2026-11-12 typo", "2026-11/12", "2026/11-12", "2026-11-12T", "2026-11-12 14",
                    "2026-11-12x"):
            self.assertEqual(parse_date(bad), (None, UNPARSEABLE), bad)

    def test_real_timestamps_still_accepted(self):
        for ok in ("2026-11-12", "2026/11/12", "2026-11-12 14:30", "2026-11-12T14:30:05",
                   "2026-11-12T14:30:05.123Z", "2026-11-12T14:30:05+08:00", "2026-11-12 2:30 PM"):
            self.assertEqual(parse_date(ok), (date(2026, 11, 12), None), ok)

    def test_impossible_dates_are_not_order_evidence(self):
        # 02/31/2026 looks month-first but is not a real date, so it must not push the file to MDY
        order = infer_order(["02/31/2026", "11/12/2026"], fallback=DMY)
        self.assertEqual(order.order, DMY)
        self.assertTrue(order.from_fallback)
        order = infer_order(["31/02/2026", "11/12/2026"], fallback=MDY)
        self.assertEqual(order.order, MDY)
        self.assertTrue(order.from_fallback)
        # and it can't make a file look MIXED either
        order = infer_order(["02/31/2026", "25/11/2026", "11/12/2026"])
        self.assertEqual(order.order, DMY)

    def test_impossible_date_still_flagged_unparseable(self):
        self.assertEqual(parse_date("02/31/2026", MDY), (None, UNPARSEABLE))


class EmailIdentity(unittest.TestCase):
    def test_underscore_in_email_is_significant(self):
        r = report_for(HEADER
                       + "Ana Lee,ana_lee@example.com,Plumber,Dana Wu,New candidate,2026-11-01,\n"
                       + "Ana Lee,ana lee@example.com,Plumber,Dana Wu,Offer Sent,2026-11-01,\n")
        self.assertEqual(r.reconciliation["needs_verification"], 0)
        self.assertIsNone(issue(r, "status_conflict"))

    def test_email_ignores_case_and_outer_spaces(self):
        r = report_for(HEADER
                       + "Ana Lee,Ana.Lee@Example.com,Plumber,Dana Wu,New candidate,2026-11-01,\n"
                       + "Ana Lee,  ana.lee@example.com ,Plumber,Dana Wu,Offer Sent,2026-11-01,\n")
        self.assertEqual(r.reconciliation["needs_verification"], 2)

    def test_blank_email_rows_merge_only_on_raw_values(self):
        r = report_for(HEADER
                       + "Ana_Marie,,Plumber,Dana Wu,New candidate,2026-11-01,\n"
                       + "Ana Marie,,Plumber,Dana Wu,New candidate,2026-11-01,\n"
                       + "Ana Marie,,Plumber,Dana Wu,New candidate,2026-11-01,\n")
        names = sorted(a.name for a in digest(r, "Dana Wu").stuck)
        self.assertEqual(names, ["Ana Marie", "Ana_Marie"])
        self.assertEqual(issue(r, "exact_duplicate").lines, (4,))


class DecodeErrors(unittest.TestCase):
    BROKEN_UTF16 = b"\xff\xfe" + "Candidate Name,Email\n".encode("utf-16-le") + b"\x00\xd8A\x00"

    def test_damaged_utf16_is_input_error(self):
        with self.assertRaisesRegex(InputError, "UTF-16"):
            decode(self.BROKEN_UTF16)

    def test_cli_exits_2_with_plain_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv = Path(tmp) / "broken.csv"
            csv.write_bytes(self.BROKEN_UTF16)
            p = run_cli("report", csv, "--out", tmp)
            self.assertEqual(p.returncode, 2, p.stderr)
            self.assertIn("UTF-16", p.stderr)
            self.assertNotIn("Traceback", p.stderr)

    def test_web_returns_422(self):
        import http.client
        import threading
        from stuck_candidates.web.server import start_server
        srv = start_server(port=0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
            conn.request("POST", "/api/report?as_of=2026-12-01&name=broken.csv", body=self.BROKEN_UTF16)
            res = conn.getresponse()
            body = res.read().decode("utf-8")
            conn.close()
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(res.status, 422)
        self.assertIn("UTF-16", body)

if __name__ == "__main__":
    unittest.main()
