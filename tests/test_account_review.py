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
            sheet.append(["one", "200000", "IN", 2, "400000", "2026-01-01 09:55:00", "PRIOR", 1000])
            sheet.append(["two", "200000", "IN", 2, "500000", "2026-01-01 10:05:00", "OTHER", 1000])
            sheet.append(["one", "1200000", "IN", 2, "300000", "2026-01-01 10:06:00", "EXT", 1000])
            book.save(root / "source.xlsx")
            book.save(root / "duplicate.xlsx")
            book.close()
            (root / "error.xlsx").write_text("<!doctype html><title>Login</title>", encoding="utf-8")
            result = review_accounts(root, {"200000": "L1", "900000": ""}, 60)
        account, absent = result["accounts"]
        self.assertEqual(account["destination_layers"], [1])
        self.assertEqual(account["onward_action_layers"], [2])
        self.assertEqual(account["matches"], 4)
        self.assertEqual(account["status"], "Priority review")
        self.assertEqual([link["seconds"] for link in account["rapid_links"]], [360])
        self.assertEqual(account["nonincreasing_time_links"], 1)
        self.assertEqual(absent["status"], "No evidence found")
        self.assertEqual(result["files_skipped"], [{"file": "error.xlsx", "reason": "HTML page instead of XLSX"}])
