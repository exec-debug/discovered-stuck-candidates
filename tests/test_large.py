"""10,000+ row exports: speed and the every-row-accounted-for invariant."""
import time
import unittest
from datetime import date

from scripts.gen_large_csv import write
from stuck_candidates.models import DUPLICATE, VERIFY
from tests.helpers import FIXTURES, report_for

GEN = FIXTURES / "generated"


class LargeFiles(unittest.TestCase):
    def check(self, n, budget_seconds):
        path = GEN / f"large_{n}.csv"
        if not path.exists():
            write(n, path)
        data = path.read_bytes()
        start = time.perf_counter()
        r = report_for(data, as_of=date(2026, 12, 1))
        elapsed = time.perf_counter() - start
        print(f"\n  {n:,} rows ({len(data) / 1e6:.1f} MB): {elapsed:.2f}s  "
              f"stuck={r.reconciliation['stuck']:,} verify={r.reconciliation[VERIFY]:,} "
              f"dupes={r.reconciliation[DUPLICATE]:,} managers={len(r.digests)}")
        self.assertEqual(r.total_rows, n)
        self.assertEqual(sum(r.reconciliation.values()), n)
        self.assertGreater(r.reconciliation["stuck"], 0)
        self.assertGreater(r.reconciliation[DUPLICATE], 0)
        self.assertGreater(r.reconciliation[VERIFY], 0)
        self.assertLess(elapsed, budget_seconds)
        return r

    def test_10k_rows_under_2_seconds(self):
        r = self.check(10_000, 2.0)
        from stuck_candidates.render.common import headline
        self.assertTrue(headline(r).startswith("7,018 stuck candidates in 10,000 rows: 6,947 for 6 hiring managers"),
                        headline(r))

    def test_100k_rows_under_20_seconds(self):
        self.check(100_000, 20.0)


if __name__ == "__main__":
    unittest.main()
