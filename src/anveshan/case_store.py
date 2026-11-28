"""Persist normalized case workspaces and route browser selections."""
import json
import gzip
from datetime import datetime, timezone
import logging
from functools import lru_cache
from http.cookies import SimpleCookie, CookieError
from pathlib import Path
import re
import secrets
import sqlite3
from contextlib import closing
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from urllib.parse import urlsplit
from zipfile import BadZipFile

from .archive import case_folder
from .service import load_case, statement_table

ID = re.compile(r"[0-9a-f]{24}")
UPLOAD_LIMIT = 64 * 1024 * 1024

class CaseStore:
    def __init__(self, path, config, model):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self.config = config
        self.model = model
        self.slots = BoundedSemaphore(1)
        self.database = self.path / "anveshan.sqlite3"
        with closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS cases (
                id TEXT PRIMARY KEY, received TEXT NOT NULL, payload BLOB NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS case_recency ON cases(received DESC)")

    def connect(self):
        return sqlite3.connect(self.database, timeout=10)

    def persist(self, key, record, received):
        payload = gzip.compress(json.dumps(record, ensure_ascii=False, allow_nan=False,
                                            separators=(",", ":")).encode("utf-8"), compresslevel=4)
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO cases(id, received, payload) VALUES (?, ?, ?)",
                       (key, received, payload))

    def catalogue(self):
        with closing(self.connect()) as db:
            indexed = [key for (key,) in db.execute("SELECT id FROM cases ORDER BY received DESC, id DESC")]
        known = set(indexed)
        for path in sorted(self.path.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True):
            if ID.fullmatch(path.stem) and path.stem not in known:
                indexed.append(path.stem)
        return [{"id": key, "label": key[:8].upper()} for key in indexed]

    def load(self, key):
        if not ID.fullmatch(key):
            raise FileNotFoundError(key)
        with closing(self.connect()) as db:
            row = db.execute("SELECT payload FROM cases WHERE id = ?", (key,)).fetchone()
        if row:
            return json.loads(gzip.decompress(row[0]))
        path = self.path / (key + ".json")
        record = json.loads(path.read_text(encoding="utf-8"))
        received = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
        self.persist(key, record, received)
        return record

    def ingest(self, stream, length):
        if not 0 < length <= UPLOAD_LIMIT:
            raise ValueError("Upload a case ZIP up to 64 MB.")
        if not self.slots.acquire(blocking=False):
            raise BlockingIOError("A case is already processing. Try again when it finishes.")
        try:
            with TemporaryDirectory(prefix="anveshan-intake-") as directory:
                path = Path(directory) / "case.zip"
                remaining = length
                with path.open("wb") as output:
                    while remaining:
                        block = stream.read(min(2**20, remaining))
                        if not block:
                            raise ValueError("The upload ended early.")
                        output.write(block)
                        remaining -= len(block)
                with case_folder(path) as root:
                    case, statements = load_case(root, self.config, self.model)
                if not case["claims"]:
                    raise ValueError("The ZIP must contain at least one readable complaint.")
                key = secrets.token_hex(12)
                queues = []
                summary = case["summary"]
                if summary["verified_roots"]:
                    queues.append("Financial Fraud Review")
                if case["infrastructure"]["domains"] or case["infrastructure"]["ips"]:
                    queues.append("Digital Infrastructure Review")
                if case["cross_case"] or case["shared_infrastructure"]:
                    queues.append("Cross-Case Intelligence")
                if not queues or case["parse_errors"] or summary["verified_roots"] < summary["reported_roots"]:
                    queues.append("Evidence Quality Review")
                case["intake"] = {"receipt": "PS05-" + key[:12].upper(), "status": "Assigned for internal review",
                                  "routing": queues, "received_at_utc": datetime.now(timezone.utc).isoformat(),
                                  "delivery": "Anveshan internal demonstration queues"}
                tables = {account: {"rows": statement_table(stmt), "issues": stmt.issues}
                          for account, stmt in statements.items()}
                self.persist(key, {"case": case, "statements": tables}, case["intake"]["received_at_utc"])
                return key, case["summary"], case["intake"]
        finally:
            self.slots.release()

def switchboard(default, role_for, store, create_app):
    @lru_cache(maxsize=4)
    def selected(key):
        record = store.load(key)
        return create_app(record["case"], record["statements"], key)

    def route(environ, start_response):
        path = environ.get("PATH_INFO", "")
        method = environ.get("REQUEST_METHOD", "GET")
        role = role_for(environ)
        def reply(status, payload, selection=None):
            from http import HTTPStatus
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers = [("Content-Type", "application/json"), ("Content-Length", str(len(body))),
                       ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")]
            if selection is not None:
                secure = "; Secure" if environ.get("wsgi.url_scheme") == "https" else ""
                headers.append(("Set-Cookie", f"anveshan_case={selection}; Path=/; HttpOnly; SameSite=Strict{secure}"))
            start_response(f"{status} {HTTPStatus(status).phrase}", headers)
            return [body]

        if not role:
            return default(environ, start_response)
        cookies = SimpleCookie()
        try:
            cookies.load(environ.get("HTTP_COOKIE", ""))
        except CookieError:
            cookies.clear()
        current = cookies["anveshan_case"].value if "anveshan_case" in cookies else ""
        if path == "/api/workspace" and method == "GET":
            return reply(200, {"selected": current, "can_import": role == "reviewer",
                               "cases": store.catalogue() if role == "reviewer" else []})
        if path in {"/api/case-intake", "/api/case-select"} and method == "POST":
            origin = environ.get("HTTP_ORIGIN")
            if (role != "reviewer" or environ.get("HTTP_X_ANVESHAN_INTAKE") != "1"
                    or (origin and urlsplit(origin).netloc != environ.get("HTTP_HOST"))):
                return reply(403, {"error": "Reviewer access from this workspace is required."})
            length = environ.get("CONTENT_LENGTH", "0")
            try:
                if not length.isdecimal():
                    raise ValueError("Invalid upload size.")
                if path == "/api/case-select":
                    if int(length) > 200:
                        raise ValueError("Invalid case selection.")
                    data = json.loads(environ["wsgi.input"].read(int(length)))
                    key = data.get("id") if isinstance(data, dict) else None
                    if not isinstance(key, str):
                        raise ValueError("Choose a case from the list.")
                    if key:
                        selected(key)
                    return reply(200, {"selected": key}, key)
                if environ.get("CONTENT_TYPE", "").split(";", 1)[0] != "application/zip":
                    return reply(415, {"error": "Choose a PS05 case ZIP."})
                key, summary, intake = store.ingest(environ["wsgi.input"], int(length))
                return reply(201, {"selected": key, "summary": summary, "intake": intake}, key)
            except BlockingIOError as error:
                return reply(409, {"error": str(error)})
            except (ValueError, BadZipFile, OSError, AttributeError, KeyError):
                return reply(422, {"error": "The bundle could not be opened. Check its ZIP, statements and complaint layout."})
            except Exception:
                logging.exception("Case import failed")
                return reply(500, {"error": "Case processing failed. Check the server log."})
        if current and role == "reviewer" and path.startswith("/api/"):
            try:
                return selected(current)(environ, start_response)
            except FileNotFoundError:
                return reply(409, {"error": "The selected case is unavailable. Select the sample case in Case intake."})
        return default(environ, start_response)
    return route
