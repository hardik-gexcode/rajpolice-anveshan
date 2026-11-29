import base64
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import hmac
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from importlib.resources import files
import json
import os
from pathlib import Path
import re
import secrets
from socketserver import ThreadingMixIn
from tempfile import TemporaryDirectory
from time import time
from urllib.parse import parse_qs, urlsplit
from wsgiref.simple_server import WSGIServer, make_server

from .evidence import audit
from .case_store import CaseStore, switchboard
from .ingest import parse_statement
from .judge import compare_uploaded_key, prediction
from .notice_mail import delivery_mode, send_notice
from .report import report_excel, report_pdf
from .service import config_at, load_case, statement_table

STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/main.css": ("main.css", "text/css; charset=utf-8"),
          "/main.js": ("main.js", "text/javascript; charset=utf-8"),
          "/assets/main.css": ("main.css", "text/css; charset=utf-8"),
          "/assets/main.js": ("main.js", "text/javascript; charset=utf-8")}
DOWNLOADS = {"/api/report.pdf": (report_pdf, "application/pdf", "anveshan-report.pdf"),
             "/api/report.xlsx": (report_excel, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                   "anveshan-report.xlsx")}
CSP = "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"

class ThreadedServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True

def application(case, statements, *, analyst_password=None, reviewer_password=None, audit_path=None,
                local_demo=False, review_secret=None, case_store=None):
    if not local_demo and (not analyst_password or not reviewer_password):
        raise ValueError("Set distinct analyst and reviewer passwords for network deployment.")
    if reviewer_password and analyst_password == reviewer_password:
        raise ValueError("Analyst and reviewer passwords must differ.")
    restricted = case.get("restricted")
    public = {key: value for key, value in case.items() if key not in {"restricted", "account_review"}}
    secret = review_secret.encode() if review_secret else secrets.token_bytes(32)
    known_acks = {c["ack"] for c in case["claims"]}
    bundle = {url: (files("anveshan").joinpath("web", name).read_bytes(), mime)
              for url, (name, mime) in STATIC.items()}
    browser_payloads = {}
    for role in ("analyst", "reviewer"):
        reviewer = role == "reviewer"
        review = {"account_review": case["account_review"]} if reviewer and "account_review" in case else {}
        encoded = json.dumps(public | review | {"reviewer": reviewer, "restricted_available": bool(restricted)},
                             ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        browser_payloads[role] = (encoded, gzip.compress(encoded, compresslevel=4, mtime=0))

    def role_for(environ):
        if local_demo and not (analyst_password or reviewer_password):
            return "reviewer"
        auth = environ.get("HTTP_AUTHORIZATION", "")
        try:
            method, encoded = auth.split(" ", 1)
            user, password = base64.b64decode(encoded, validate=True).decode("utf-8").split(":", 1)
        except (ValueError, UnicodeError):
            return None
        expected = {"analyst": analyst_password, "reviewer": reviewer_password}.get(user)
        return user if method.lower() == "basic" and expected and hmac.compare_digest(
            expected.encode(), password.encode()) else None

    def token(ack, rule, expires):
        message = f"{ack}:{rule}:{expires}".encode()
        return f"{expires}.{hmac.new(secret, message, sha256).hexdigest()}"

    def read_body(environ, limit):
        size_text = environ.get("CONTENT_LENGTH") or "0"
        if not size_text.isdecimal() or int(size_text) > limit:
            raise ValueError("Request body exceeds the size limit.")
        return environ["wsgi.input"].read(int(size_text))

    def app(environ, start_response):
        path, method = environ.get("PATH_INFO", ""), environ.get("REQUEST_METHOD", "GET")
        role = role_for(environ)
        def response(data, status=200, mime="application/json; charset=utf-8", extra=()):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            headers = [("Content-Type", mime), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                       ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"),
                       ("Referrer-Policy", "no-referrer"), *extra]
            start_response(f"{status} {HTTPStatus(status).phrase}", headers)
            # Bounded writes keep large case and report bodies responsive.
            return (data[offset:offset + 16384] for offset in range(0, len(data), 16384))
        def record(action, **fields):
            audit(audit_path, {"time": datetime.now(timezone.utc).isoformat(), "role": role,
                               "action": action, **fields})

        if path == "/healthz" and method == "GET":
            return response({"status": "ready"})
        if not role:
            return response({"error": "Enter your workspace credentials."}, 401,
                            extra=(("WWW-Authenticate", 'Basic realm="Anveshan"'),))
        if method not in {"GET", "POST"}:
            return response({"error": "Method unavailable."}, 405)
        if method == "POST":
            origin = environ.get("HTTP_ORIGIN")
            if origin and urlsplit(origin).netloc != environ.get("HTTP_HOST"):
                return response({"error": "Requests must come from this workspace."}, 403)
        query = parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
        ack, rule = query.get("ack", [""])[0], query.get("rule", ["FIFO"])[0]
        if ack and ack not in known_acks or rule not in public["trails"]:
            return response({"error": "Unknown complaint or tracing method."}, 400)
        if method == "GET" and path in bundle:
            payload, mime = bundle[path]
            return response(payload, mime=mime)
        if method == "GET" and path == "/api/case":
            record("load_case")
            encodings = {item.split(";", 1)[0].strip().lower() for item in
                         environ.get("HTTP_ACCEPT_ENCODING", "").split(",")
                         if not re.search(r";\s*q=0(?:\.0+)?\s*$", item)}
            plain, compressed = browser_payloads[role]
            headers = (("Vary", "Accept-Encoding"),)
            if "gzip" in encodings:
                return response(compressed, extra=(*headers, ("Content-Encoding", "gzip")))
            return response(plain, extra=headers)
        if method == "GET" and path.startswith("/api/statement/"):
            account = path.rsplit("/", 1)[-1]
            statement = statements.get(account)
            if statement is None:
                return response({"error": "Statement unavailable."}, 404)
            record("read_statement", account=account)
            if isinstance(statement, dict):
                return response(statement)
            return response({"rows": statement_table(statement), "issues": statement.issues})
        if method == "POST" and path == "/api/preview":
            name = query.get("file", [""])[0]
            if not re.fullmatch(r"[\w .-]{1,140}\.(?:pdf|xlsx|csv)", name, flags=re.I):
                return response({"error": "Select a PDF, XLSX or CSV statement."}, 400)
            try:
                binary = read_body(environ, 12 * 1024 ** 2)
                with TemporaryDirectory(prefix="anveshan-preview-") as folder:
                    target = Path(folder) / name
                    target.write_bytes(binary)
                    statement = parse_statement(target)
            except (ValueError, OSError):
                return response({"error": "Unable to read the statement. Check the format and required fields."}, 422)
            except Exception:
                return response({"error": "The document could not be processed."}, 422)
            record("preview_statement", filename=name)
            return response({"account": statement.account, "bank": statement.bank,
                             "rows": statement_table(statement), "issues": statement.issues})
        if method == "GET" and path == "/api/restricted":
            if role != "reviewer" or not restricted:
                return response({"error": "Simulated records require reviewer access."}, 403)
            record("review_simulated_records")
            return response(restricted)
        if method == "GET" and path == "/api/predictions":
            return response(prediction(public), extra=(("Content-Disposition", 'attachment; filename="predictions.json"'),))
        if method == "GET" and path == "/api/notice-mail":
            mode = delivery_mode(local_demo) if role == "reviewer" else ""
            return response({"direct": bool(mode), "transport": mode})
        if method == "POST" and path == "/api/notice-mail":
            if role != "reviewer" or environ.get("HTTP_X_ANVESHAN_INTAKE") != "1":
                return response({"error": "Reviewer access is required to send a notice."}, 403)
            mode = delivery_mode(local_demo)
            if not mode:
                return response({"error": "No sending account is available. Open your mail app to send this notice."}, 503)
            try:
                result = send_notice(json.loads(read_body(environ, 3 * 1024 * 1024)), mode)
            except ValueError as error:
                return response({"error": str(error)}, 422)
            except (OSError, RuntimeError):
                record("notice_mail_unconfirmed")
                error = ("Outlook did not confirm submission. Check its Outbox and security prompts before retrying."
                         if mode == "outlook" else "The relay did not confirm submission. Check your mail logs before retrying.")
                return response({"error": error}, 502)
            record("notice_mail_submitted", accepted=result["accepted"], refused=len(result["refused"]), transport=mode)
            return response(result)
        if method == "POST" and path == "/api/judge-score":
            if role != "reviewer" or environ.get("HTTP_X_ANVESHAN_INTAKE") != "1":
                return response({"error": "Reviewer access is required to compare an answer key."}, 403)
            try:
                submission = json.loads(read_body(environ, 12 * 1024 ** 2))
                key_bytes = base64.b64decode(submission["key"], validate=True)
                result = compare_uploaded_key(public, key_bytes, submission["suffix"], submission["schema"])
            except (ValueError, KeyError, TypeError, AttributeError, OSError):
                return response({"error": "Check the key file, table names, unique IDs and scoring specification."}, 422)
            record("judge_score", expected=result["expected_items"], matched=result["match"])
            return response(result)
        if method == "POST" and path == "/api/review":
            if role != "reviewer":
                return response({"error": "A reviewer must approve this export."}, 403)
            try:
                objective = json.loads(read_body(environ, 1024))
            except (ValueError, UnicodeError):
                return response({"error": "A review confirmation is required."}, 400)
            if not isinstance(objective, dict) or objective.get("reviewed") is not True:
                return response({"error": "Confirm that you reviewed the selected report."}, 400)
            record("approve_export", complaint=ack, method=rule)
            ticket = token(ack, rule, int(time()) + 600)
            secure = "; Secure" if environ.get("wsgi.url_scheme") == "https" else ""
            return response({"token": ticket}, extra=(("Set-Cookie",
                f"anveshan_report={ticket}; Path=/api/; Max-Age=600; HttpOnly; SameSite=Strict{secure}"),))
        if method == "GET" and path in DOWNLOADS:
            supplied = environ.get("HTTP_X_REPORT_REVIEW", "")
            if not supplied:
                cookies = SimpleCookie()
                try:
                    cookies.load(environ.get("HTTP_COOKIE", ""))
                except CookieError:
                    cookies.clear()
                if "anveshan_report" in cookies:
                    supplied = cookies["anveshan_report"].value
            expiry = supplied.partition(".")[0]
            if (role != "reviewer" or not expiry.isdecimal() or len(expiry) > 12 or int(expiry) < time()
                    or not hmac.compare_digest(token(ack, rule, int(expiry)), supplied)):
                return response({"error": "A reviewer must approve this export."}, 403)
            generate, mime, name = DOWNLOADS[path]
            record("export", complaint=ack, method=rule, format=name.rsplit(".", 1)[-1])
            return response(generate(public, ack, rule), mime=mime,
                            extra=(("Content-Disposition", f'attachment; filename="{name}"'),))
        return response({"error": "Page not found."}, 404)
    if case_store is None:
        return app
    def child(imported, tables, key):
        signing_key = hmac.new(secret, key.encode(), sha256).hexdigest()
        return application(imported, tables, analyst_password=analyst_password, reviewer_password=reviewer_password,
                           audit_path=audit_path, local_demo=local_demo, review_secret=signing_key)
    return switchboard(app, role_for, case_store, child)

def from_env():
    root = os.environ.get("ANVESHAN_DATA")
    if not root:
        raise ValueError("Set ANVESHAN_DATA to the supplied case directory.")
    config = config_at(os.environ.get("ANVESHAN_CONFIG", "config.json"))
    model_path = os.environ.get("ANVESHAN_MODEL")
    model = config_at(model_path) if model_path else None
    case, statements = load_case(root, config, model, simulated=os.environ.get("ANVESHAN_SIMULATED") == "1")
    audit_path = Path(os.environ.get("ANVESHAN_AUDIT", "data/audit.jsonl"))
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    return application(case, statements, analyst_password=os.environ.get("ANVESHAN_ANALYST_PASSWORD"),
                       reviewer_password=os.environ.get("ANVESHAN_REVIEWER_PASSWORD"), audit_path=audit_path,
                       review_secret=os.environ.get("ANVESHAN_REVIEW_SECRET"),
                       case_store=CaseStore(os.environ.get("ANVESHAN_CASE_STORE", audit_path.parent / "cases"), config, model))

def serve(case, statements, host, port, *, audit_path=None, case_store=None, open_browser=False):
    local = host in {"127.0.0.1", "localhost"}
    path = Path(audit_path) if audit_path else None
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
    app = application(case, statements, local_demo=local, audit_path=path,
                      analyst_password=os.environ.get("ANVESHAN_ANALYST_PASSWORD"),
                      reviewer_password=os.environ.get("ANVESHAN_REVIEWER_PASSWORD"), case_store=case_store)
    with make_server(host, port, app, server_class=ThreadedServer) as server:
        address = f"http://{host}:{server.server_port}/"
        print(f"Anveshan available at {address}", flush=True)
        mode = delivery_mode(local)
        print({"smtp": "Notice email: SMTP configured.",
               "outlook": "Notice email: direct send uses the default classic Outlook account."}.get(
                   mode, "Notice email: use Open mail app. No direct sending account was detected."), flush=True)
        if open_browser and local:
            import webbrowser
            webbrowser.open(address)
        server.serve_forever()
