"""Export the case viewer as one file for local, offline presentation."""
import base64
import gzip
from importlib.resources import files
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .report import report_excel, report_pdf
from .service import statement_table

def _base64(data):
    return base64.b64encode(data).decode("ascii")

def write_workspace(path, case, statements):
    path = Path(path)
    if path.suffix.lower() != ".html":
        raise ValueError("Workspace export requires an .html output file.")
    public = {key: value for key, value in case.items() if key != "restricted"}
    payload = {
        "case": public | {"reviewer": True, "restricted_available": False},
        "statements": {key: {"rows": statement_table(statement), "issues": statement.issues}
                       for key, statement in statements.items()},
    }
    data = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    snapshot = _base64(gzip.compress(data, compresslevel=6, mtime=0))
    web = files("anveshan").joinpath("web")
    template = web.joinpath("index.html").read_text(encoding="utf-8")
    assets = {name: web.joinpath(name).read_text(encoding="utf-8") for name in ("main.css", "main.js")}
    template = template.replace('<link rel="stylesheet" href="main.css">', f'<style>{assets["main.css"]}</style>')
    template = template.replace('  <script src="main.js" defer></script>\n', "")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            upper, lower = template.rsplit("</body>", 1)
            output.write(upper)
            output.write(f'<script id="case-snapshot" type="application/octet-stream">{snapshot}</script>\n')
            for ack in ["", *(entry["ack"] for entry in public.get("case_metadata", []))]:
                for rule in public["trails"]:
                    for suffix, generate in (("pdf", report_pdf), ("xlsx", report_excel)):
                        key = f"export-{ack}-{rule}-{suffix}"
                        data = _base64(generate(public, ack, rule))
                        output.write(f'<script id="{key}" type="application/octet-stream">{data}</script>\n')
            javascript = assets["main.js"].replace("</script", r"<\/script")
            output.write(f'<script>{javascript}</script>\n</body>{lower}')
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
