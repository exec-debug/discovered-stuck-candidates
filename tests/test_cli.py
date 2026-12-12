import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import FIXTURES, ROOT, SAMPLE


def run(*args):
    return subprocess.run([sys.executable, "-m", "stuck_candidates", *map(str, args)], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8")


class Cli(unittest.TestCase):
    def test_report_writes_one_email_per_manager(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = run("report", SAMPLE, "--as-of", "2026-12-01", "--out", tmp)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("23 stuck candidates in 47 rows", p.stdout)
            self.assertIn("Every row accounted for: 47 read", p.stdout)
            folder = Path(tmp) / "stuck-candidates-2026-12-01"
            names = sorted(f.name for f in folder.iterdir())
            self.assertEqual(names, [
                "_office-manager-summary.html", "_office-manager-summary.txt",
                "dana-wu.html", "dana-wu.txt", "mike-torres.html", "mike-torres.txt",
                "unassigned-needs-office-manager-review.html", "unassigned-needs-office-manager-review.txt"])
            self.assertTrue((folder / "dana-wu.txt").read_text(encoding="utf-8").startswith("Subject: Stuck candidates for Dana Wu"))

    def test_stale_export_hint_when_as_of_defaults_to_today(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = run("report", SAMPLE, "--out", tmp)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("--as-of 2026-12-01", p.stdout)

    def test_bad_inputs_exit_2_with_plain_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases = [
                (("report", FIXTURES / "missing_column.csv", "--out", tmp), 'missing required column(s): "Hiring Manager"'),
                (("report", "nope.csv", "--out", tmp), "Can't find the file"),
                (("report", SAMPLE, "--as-of", "12/01/2026", "--out", tmp), "is not a date like 2026-12-01"),
                (("report", SAMPLE.parent / "sample.xlsx", "--out", tmp), "Save As > CSV"),
                (("report", SAMPLE, "--config", "missing.toml", "--out", tmp), "Rules file not found"),
            ]
            for args, message in cases:
                with self.subTest(args[1]):
                    p = run(*args)
                    self.assertEqual(p.returncode, 2)
                    self.assertIn(message, p.stderr)
                    self.assertNotIn("Traceback", p.stderr)

    def test_empty_and_messy_files_succeed(self):
        with tempfile.TemporaryDirectory() as tmp:
            for f in ["empty.csv", "header_only.csv", "messy.csv", "reordered_extra.csv"]:
                with self.subTest(f):
                    p = run("report", FIXTURES / f, "--as-of", "2026-12-01", "--out", tmp)
                    self.assertEqual(p.returncode, 0, p.stderr)
                    self.assertNotIn("Traceback", p.stderr)


if __name__ == "__main__":
    unittest.main()
