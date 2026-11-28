from dataclasses import replace
from datetime import datetime, timedelta
from io import BytesIO
import base64
import gzip
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from wsgiref.util import setup_testing_defaults
from zipfile import ZipFile

from openpyxl import load_workbook
from pypdf import PdfReader

from anveshan.archive import case_folder
from anveshan.case_store import CaseStore
from anveshan.evidence import seal, verify
from anveshan.ingest import parse_statement, reconcile
from anveshan.infra import lawful_demo, passive
from anveshan.judge import compare, write_predictions
from anveshan.ml import _threshold, metrics, split
from anveshan.portable import write_workspace
from anveshan.report import report_excel, report_pdf, workbook_bytes
from anveshan.server import application
from anveshan.service import config_at, load_case
from anveshan.trace import trace
from anveshan.transfers import build_transfers, ledger_order
from anveshan.types import Claim, Row, Statement, IST, UTC, money, time_value, utr_value
import numpy as np

CONFIG = config_at(Path(__file__).resolve().parents[1] / "config.json")
DAY = datetime(2026, 8, 10, 10, tzinfo=IST)

def row(account, signed, balance, order, utr="", stamp=DAY):
    return Row(account, stamp, "minute", signed, balance, utr, "UPI test", "counterparty",
               "UPI", f"{account} row {order}", order)

def sample_flow():
    seed = "111111111111"
    pay = "222222222222"
    legs = {
        "victim": [row("victim", -100, 0, 0, seed)],
        "mule": [row("mule", 100, 200, 0, seed), row("mule", -125, 75, 1, pay, DAY + timedelta(minutes=7))],
        "next": [row("next", 125, 125, 0, pay, DAY + timedelta(minutes=7))],
    }
    statements = {key: Statement(key, "Bank", "", "", 100 if key != "next" else 0,
                                 rows[-1].balance, rows, key) for key, rows in legs.items()}
    return statements, [Claim("case", "victim", DAY, seed, 100, "mule", "complaint")]

def result_fixture():
    statements, claims = sample_flow()
    events, diagnostic = build_transfers(statements, claims)
    events, sequence = ledger_order(events)
    runs = {method: trace(statements, events, method) for method in ("FIFO", "LIFO", "PRO")}
    return {"trails": runs, "claims": [{"ack": "case"}], "risk": [],
            "evidence_chain_valid": True, "timeline": [], "parse_errors": [], "evidence": [],
            "infrastructure": {"limitations": "Passive records", "domains": {}, "snapshot": None,
                               "pivots": [], "ips": [], "history": [], "complaint_domains": {}},
            "restricted": {"cgnat": [{"match": "simulated"}]}}, statements

class InputTests(unittest.TestCase):
    def test_saved_case_migrates_to_sqlite_and_reopens(self):
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            key = "a" * 24
            record = {"case": {"intake": {"receipt": "PS05-DEMO"}}, "statements": {}}
            (directory / (key + ".json")).write_text(json.dumps(record), encoding="utf-8")
            store = CaseStore(directory, {}, None)
            self.assertEqual(store.load(key), record)
            from contextlib import closing
            with closing(store.connect()) as database:
                self.assertEqual(database.execute("SELECT COUNT(*) FROM cases WHERE id = ?", (key,)).fetchone(), (1,))
            self.assertEqual(CaseStore(directory, {}, None).load(key), record)
            self.assertEqual(store.catalogue(), [{"id": key, "label": "AAAAAAAA"}])

    def test_archive_extraction_excludes_reference_labels_and_restricted_replies(self):
        with TemporaryDirectory() as folder:
            file = Path(folder) / "case.zip"
            with ZipFile(file,"w") as fixture:
                fixture.writestr("bundle/01_bank_statements/a.csv","statement")
                fixture.writestr("bundle/02_complaints/complaint.md","complaint")
                fixture.writestr("bundle/99_answer_key/answer.csv","reference")
                fixture.writestr("bundle/06_lawful_responses_SIMULATED/log.csv","restricted")
            with case_folder(file) as root:
                self.assertTrue((root / "01_bank_statements/a.csv").is_file())
                self.assertFalse((root / "99_answer_key").exists())
                self.assertFalse((root / "06_lawful_responses_SIMULATED").exists())

    def test_indian_numbers_and_mixed_ids(self):
        self.assertEqual(money("1,23,456.20 Cr."), 12345620)
        self.assertEqual(money("1,000.00 Dr."), -100000)
        self.assertEqual(utr_value("UPI / 0000625920126656 / pay"), "625920126656")
        self.assertEqual(utr_value("HDFCN26258124956"), "HDFCN26258124956")
        self.assertEqual(utr_value("SBINR20260929000157320"), "SBINR20260929000157320")
        self.assertEqual(utr_value("x123456789012y"), "")

    def test_time_and_date_only_precision(self):
        self.assertEqual(time_value("28/09/2026 01:44:30 PM")[0],
                         datetime(2026, 9, 28, 8, 14, 30, tzinfo=UTC))
        self.assertEqual(time_value("28/09/2026 01:44:PM")[1], "minute")
        self.assertEqual(time_value("28-09-2026")[1], "date")

    def test_statement_rollforward_does_not_depend_on_display_order(self):
        debit, credit = row("a", -100, 300, 0), row("a", 400, 400, 1)
        rows, issues = reconcile([debit, credit], 0, 300)
        self.assertEqual([r.signed for r in rows], [400,-100])
        self.assertEqual(issues, [])

    def test_ocr_variant_requires_a_reconciling_value(self):
        first = replace(row("a", 100, 205, 0), method="ocr")
        second = replace(row("a", -40, 160, 1), method="ocr")
        ordered, issues = reconcile([first, second], 100, 160, {first.source: ([], [200])})
        self.assertEqual([r.balance for r in ordered], [200,160])
        self.assertEqual(ordered[0].method, "ocr_reconciled")
        self.assertEqual(issues, [])

    def test_round_trip_is_consumed_before_exiting_the_current_balance(self):
        permanent = row("a", -20, 80, 0)
        credit = row("a", 50, 150, 1, stamp=DAY + timedelta(minutes=2))
        debit = row("a", -50, 100, 2, stamp=DAY + timedelta(minutes=3))
        ordered, issues = reconcile([permanent, credit, debit], 100, 80)
        self.assertEqual([r.signed for r in ordered], [50,-50,-20])
        self.assertEqual(issues, [])

    def test_wallet_schema_keeps_utc_timestamp_and_reference(self):
        with TemporaryDirectory() as folder:
            file = Path(folder) / "wallet.csv"
            file.write_text("account,timestamp,direction,amount,balance,counterparty,reference\n"
                            "demo-wallet,2026-08-10T10:05Z,credit,50.00,80.00,demo-merchant,TX-xyz\n",
                            encoding="utf-8")
            entry = parse_statement(file).rows[0]
            self.assertEqual(entry.time,datetime(2026, 8, 10, 10, 5, tzinfo=UTC))
            self.assertEqual(entry.utr,"TX-xyz")
            self.assertEqual(entry.precision,"minute")

class AttributionTests(unittest.TestCase):
    def test_three_lot_rules_and_conservation(self):
        statements, claims = sample_flow()
        events, issues = build_transfers(statements, claims)
        self.assertEqual(issues, [])
        self.assertEqual(len(events), 2)
        ordered, conflict = ledger_order(events)
        self.assertEqual(conflict, [])
        for rule, expected in {"FIFO":25,"LIFO":100,"PRO":62}.items():
            root = trace(statements, ordered, rule)["roots"][0]
            self.assertEqual(root["held"].get("next"), expected)
            self.assertEqual(root["accounted_paise"], 100)

    def test_equal_utr_with_multiple_opposite_legs_is_unresolved(self):
        statements, claims = sample_flow()
        existing = statements["mule"].rows[0]
        statements["extra"] = Statement("extra","Bank","","",0,100,
                                        [replace(existing, account="extra")],"extra")
        events, _ = build_transfers(statements, claims)
        claim = next(e for e in events if e.claim)
        self.assertIsNone(claim.credit)

    def test_returned_funds_do_not_follow_later_victim_spending(self):
        statements, claims = sample_flow()
        victim, mule = statements["victim"], statements["mule"]
        refund_time = DAY + timedelta(minutes=8)
        victim.rows += [row("victim",75,75,1,"333333333333",refund_time),
                        row("victim",-75,0,2,"444444444444",refund_time + timedelta(minutes=1))]
        mule.rows += [row("mule",-75,0,2,"333333333333",refund_time)]
        events, _ = build_transfers(statements, claims)
        ordered, _ = ledger_order(events)
        result = trace(statements, ordered, "FIFO")
        self.assertEqual(result["roots"][0]["terminal"]["RETURN_TO_VICTIM"],75)
        self.assertNotIn("444444444444",{e["transfer_utr"] for e in result["edges"]})

class IntegrityTests(unittest.TestCase):
    def test_evidence_hash_changes_after_tampering(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            file = root / "evidence.txt"
            file.write_text("first", encoding="utf-8")
            chain = seal(root,[file])
            self.assertTrue(verify(chain,root))
            file.write_text("second",encoding="utf-8")
            self.assertFalse(verify(chain,root))

    def test_cgnat_rejects_missing_port_and_mismatched_time(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"bank_login_logs_demo_response.csv").write_text(
                "account_ref,timestamp_IST,source_ip,source_port,event,device_id\n"
                "a,2026-09-28 13:44:30,198.51.100.1,43122,LOGIN,D\n"
                "b,2026-09-28 13:44:30,198.51.100.1,0,LOGIN,D\n"
                "c,2026-09-28 13:54:30,198.51.100.1,43122,LOGIN,D\n",encoding="utf-8")
            (root/"isp_cgnat_demo_response.csv").write_text(
                "public_ip,public_port,timestamp_UTC,subscriber_msisdn,note\n"
                "198.51.100.1,43122,2026-09-28 08:14:30,demo,exact\n",encoding="utf-8")
            values = lawful_demo(root)["cgnat"]
            self.assertEqual([r["subscriber"] for r in values], ["demo",None,None])

    def test_passive_cert_pivots_do_not_claim_identity(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"whois_rdap").mkdir()
            for domain in ["reported.example","lead.example"]:
                (root/"whois_rdap"/f"{domain}.json").write_text(json.dumps({"ldhName":domain}))
            (root/"case_indicators.csv").write_text("indicator,type,source,case\nreported.example,domain,complaint,case-a\n")
            (root/"ct_log_certificates.csv").write_text(
                "crtsh_id,logged_at,issuer,common_name,san_names\n12,2026-08-01T00:00:00Z,demo,reported.example,reported.example;lead.example\n")
            self.assertEqual(passive(root)["pivots"][0]["strength"], "shared_certificate")

class EvaluationTests(unittest.TestCase):
    def test_fast_threshold_preserves_f1_precision_and_cutoff_tiebreaks(self):
        labels = np.array([0, 1, 1, 0, 1, 0])
        scores = np.array([.9, .8, .8, .6, .3, .3])
        def priority(cutoff):
            score = metrics(labels, scores, cutoff)
            return score["f1"], score["precision"], cutoff
        self.assertEqual(_threshold(labels, scores), max(np.unique(scores), key=priority))

    def test_average_precision_and_confusion(self):
        result = metrics([1,0,1,0],[.9,.8,.6,.3],.65)
        self.assertEqual(result["confusion"], [[1,1],[1,1]])
        self.assertAlmostEqual(result["pr_auc_average_precision"], 5/6)

    def test_split_is_chronological_and_case_disjoint(self):
        rows = [{"case":str(i),"as_of":f"2026-10-{i:02}","features":[],"label":i%2} for i in range(1,11)]
        train,val,test = split(rows[::-1],.6,.2)
        self.assertLess(max(x["as_of"] for x in train), min(x["as_of"] for x in val))
        self.assertLess(max(x["as_of"] for x in val), min(x["as_of"] for x in test))
        self.assertFalse({x["case"] for x in train} & {x["case"] for x in test})

    def test_adapter_and_independent_per_item_evaluation(self):
        with TemporaryDirectory() as folder:
            p, k = Path(folder)/"predictions.xlsx", Path(folder)/"key.xlsx"
            adapter = {"format":"xlsx","tables":[{"name":"Risk","source":"risk","fields":{"ID":"id","Score":"score"}}]}
            write_predictions({"risk":[{"id":"1","score":30},{"id":"2","score":8},{"id":"4","score":1}]},p,adapter)
            k.write_bytes(workbook_bytes({"Risk":[{"ID":"1","Score":30},{"ID":"2","Score":9},{"ID":"3","Score":1}]}))
            result = compare(p,k,{"tables":[{"name":"Risk","keys":["ID"],"columns":["Score"]}]})
            self.assertEqual([result[x] for x in ("match","different","missing","unexpected")],[1,1,1,1])

    def test_adapter_writes_directory_with_independent_file_compare(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            predictions, keys = path / "predicted", path / "key"
            keys.mkdir()
            (keys / "answer.csv").write_text("ID,Amount\nA,10.0\n", encoding="utf-8")
            adapter = {"format": "directory", "files": [{"file": "out.csv", "format": "csv",
                "tables": [{"name":"Result","source":"edges","fields":{"ID":"id","Amount":
                    {"from":"quantity","convert":"paise_to_rupees"}}}]}]}
            write_predictions({"edges":[{"id":"A","quantity":1000}]},predictions,adapter)
            spec = {"tables":[{"name":"Result","keys":["ID"],"columns":["Amount"],
                    "prediction_file":"out.csv","answer_file":"answer.csv","tolerance":{"Amount":0}}]}
            self.assertEqual(compare(predictions,keys,spec)["match"],1)

class ReportsTests(unittest.TestCase):
    def test_portable_case_contains_inline_assets_without_restricted_data(self):
        case, statements = result_fixture()
        with TemporaryDirectory() as directory:
            destination = Path(directory) / "demo.html"
            write_workspace(destination, case, statements)
            html = destination.read_text(encoding="utf-8")
        embedded = re.search(r'id="case-snapshot" type="application/octet-stream">([^<]+)', html)
        payload = json.loads(gzip.decompress(base64.b64decode(embedded[1])))
        self.assertNotIn("restricted", payload["case"])
        self.assertTrue(payload["statements"])
        self.assertIn('id="export--FIFO-xlsx"', html)
        self.assertNotIn('src="main.js"', html)
        self.assertNotIn('href="main.css"', html)

    def test_pdf_and_xlsx_are_real_files(self):
        case,_ = result_fixture()
        pdf = PdfReader(BytesIO(report_pdf(case)))
        self.assertIn("Case report", pdf.pages[0].extract_text())
        book = load_workbook(BytesIO(report_excel(case)),read_only=True)
        try:
            self.assertIn("Money trail",book.sheetnames)
            self.assertEqual(book["Victim UTRs"]["A2"].value,"case")
        finally:
            book.close()

    def test_spreadsheet_user_text_cannot_become_formula(self):
        book = load_workbook(BytesIO(workbook_bytes({"Evidence":[{"text":"=1+2"}]})))
        self.assertEqual(book["Evidence"]["A2"].data_type,"s")
        self.assertEqual(book["Evidence"]["A2"].value,"=1+2")
        book.close()

    def test_reviewer_permissions_and_report_ticket(self):
        case, statements = result_fixture()
        app = application(case,statements,analyst_password="test-a",reviewer_password="test-r")
        def invoke(path, user, password, method="GET", body=b"", header="", cookie=""):
            env = {}; setup_testing_defaults(env)
            env.update(PATH_INFO=path, REQUEST_METHOD=method, CONTENT_LENGTH=str(len(body)),
                       HTTP_AUTHORIZATION="Basic "+base64.b64encode(f"{user}:{password}".encode()).decode(),
                       HTTP_X_REPORT_REVIEW=header, HTTP_COOKIE=cookie)
            env["wsgi.input"] = BytesIO(body)
            statuses=[]
            data=b"".join(app(env,lambda status,headers: statuses.append(int(status.split()[0]))))
            return statuses[0],data
        self.assertEqual(invoke("/api/restricted","analyst","test-a")[0],403)
        self.assertEqual(invoke("/api/report.pdf","reviewer","test-r")[0],403)
        status, data = invoke("/api/review","reviewer","test-r","POST",b'{"reviewed":true}')
        self.assertEqual(status,200)
        self.assertEqual(invoke("/api/report.pdf","reviewer","test-r",header=json.loads(data)["token"])[0],200)
        ticket = "anveshan_report=" + json.loads(data)["token"]
        self.assertEqual(invoke("/api/report.xlsx","reviewer","test-r",cookie=ticket)[0],200)
        self.assertEqual(invoke("/api/report.xlsx","analyst","test-a",cookie=ticket)[0],403)

@unittest.skipUnless(os.environ.get("PS05_SAMPLE"), "Set PS05_SAMPLE to run supplied-case integration.")
class CaseIntegrationTests(unittest.TestCase):
    def test_archive_with_all_statement_types(self):
        case, statements = load_case(os.environ["PS05_SAMPLE"],CONFIG,simulated=True)
        self.assertEqual(len(statements),13)
        self.assertEqual(len(case["parse_errors"]),0)
        self.assertEqual(case["summary"]["verified_roots"],17)
        self.assertEqual(case["summary"]["reported_paise"],99500000)
        self.assertTrue(case["evidence_chain_valid"])
        self.assertTrue(any(e["kind"] == "ATM" for e in case["trails"]["FIFO"]["edges"]))
        for run in case["trails"].values():
            self.assertEqual(sum(r["accounted_paise"] for r in run["roots"]),99500000)
        self.assertTrue(any(r["domain"]=="fintrade-max.com" for r in case["infrastructure"]["pivots"]))
        self.assertTrue(case["restricted"]["reactivation_signals"])
