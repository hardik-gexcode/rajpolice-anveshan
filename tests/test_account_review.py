from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import Workbook

from anveshan.account_review import review_accounts


class AccountReviewTests(unittest.TestCase):
    def test_exact_utr_links_and_timestamp_conflicts(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            book = Workbook()
            sheet = book.active
            sheet.title = "Money Transfer to"
            sheet.append(["Acknowledgement No.", "Account No./ (Wallet /PG/PA) Id",
                          "Transaction Id / UTR Number", "Layer", "Account No",
                          "Transaction Date", "Transaction ID / UTR Number", "Transaction Amount"])
            sheet.append(["one", "100000", "ROOT", 1, "200000", "2026-01-01 10:00:00", "IN", 20000])
            sheet.append(["one", "200000", "IN", 2, "300000", "2026-01-01 10:06:00", "OUT", 17000])
            sheet.append(["one", "200000", "IN", 2, "600000", "2026-01-01 10:16:00", "OUT2", 1000])
            sheet.append(["one", "200000", "IN", 2, "700000", "2026-01-01 10:19:00", "OUT3", 1000])
            sheet.append(["one", "200000", "IN", 2, "400000", "2026-01-01 09:55:00", "PRIOR", 1000])
            sheet.append(["two", "200000", "IN", 2, "500000", "2026-01-01 10:05:00", "OTHER", 1000])
            sheet.append(["one", "1200000", "IN", 2, "300000", "2026-01-01 10:06:00", "EXT", 1000])
            book.save(root / "source.xlsx")
            book.save(root / "duplicate.xlsx")
            book.close()
            (root / "error.xlsx").write_text("<!doctype html><title>Login</title>", encoding="utf-8")
            rules = {"rapid_minutes": 60, "rapid_min_rupees": 10000, "rapid_fraction": 0.70,
                     "fanout_minutes": 15, "fanout_count": 3, "weights": {"RAPID": 25, "FANOUT": 15}}
            result = review_accounts(root, {"200000": "L1", "900000": ""}, rules)
        account, absent = result["accounts"]
        self.assertEqual(account["destination_layers"], [1])
        self.assertEqual(account["onward_action_layers"], [2])
        self.assertEqual(account["matches"], 6)
        self.assertEqual(account["status"], "Priority review")
        self.assertEqual(account["export_points"], 40)
        self.assertEqual({signal["code"] for signal in account["export_signals"]}, {"RAPID", "FANOUT"})
        self.assertIsNone(absent["export_points"])
        self.assertEqual([link["seconds"] for link in account["rapid_links"]], [360, 960, 1140])
        self.assertEqual(account["nonincreasing_time_links"], 1)
        self.assertEqual(absent["status"], "No evidence found")
        self.assertEqual(result["files_skipped"], [{"file": "error.xlsx", "reason": "HTML page instead of XLSX"}])
