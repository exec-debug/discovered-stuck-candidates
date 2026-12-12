import tomllib
import unittest
from datetime import date

from stuck_candidates.config import DEFAULT_CONFIG_PATH, ConfigError, load_config, parse_config
from tests.helpers import SAMPLE, report_for


def raw_config():
    return tomllib.loads(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))


class ConfigTests(unittest.TestCase):
    def test_shipped_rules_load(self):
        cfg = load_config()
        self.assertEqual(cfg.rule_for("ASSESSMENT  completed ").threshold_days, 2)
        self.assertEqual(cfg.rule_for("Interview Requested").threshold_days, 3)
        self.assertTrue(cfg.rule_for("rejected").terminal)
        self.assertFalse(cfg.rule_for("On Hold").known)
        self.assertEqual(cfg.rule_for("On Hold").threshold_days, 7)

    def test_rule_change_is_a_single_file_edit(self):
        data = raw_config()
        for s in data["status"]:
            if s["name"] == "Offer Sent":
                s["threshold_days"] = 30
        stricter = parse_config(data)
        before = report_for(SAMPLE)
        after = report_for(SAMPLE, config=stricter)
        offer = lambda r: sum(1 for d in r.digests for a in d.stuck if a.status == "Offer Sent")
        self.assertEqual(offer(before), 3)
        self.assertEqual(offer(after), 0)

    def test_bad_values_fail_loudly(self):
        cases = {
            "negative threshold": lambda d: d["status"][0].__setitem__("threshold_days", -1),
            "text threshold": lambda d: d["status"][0].__setitem__("threshold_days", "two"),
            "blank next action": lambda d: d["status"][0].__setitem__("next_action", " "),
            "missing reason": lambda d: d["status"][1].pop("reason"),
            "duplicate alias": lambda d: d["status"][1]["aliases"].append("Assessment Completed"),
            "bad fallback": lambda d: d["settings"].__setitem__("slash_date_fallback", "YMD"),
            "unknown required": lambda d: d["columns"]["required"].append("phone"),
            "header in two fields": lambda d: d["columns"]["email"].append("name"),
        }
        for label, mutate in cases.items():
            with self.subTest(label):
                data = raw_config()
                mutate(data)
                with self.assertRaises(ConfigError):
                    parse_config(data)

    def test_missing_file(self):
        with self.assertRaises(ConfigError):
            load_config("does-not-exist.toml")


if __name__ == "__main__":
    unittest.main()
