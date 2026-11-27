import hashlib
import json
from pathlib import Path
from threading import Lock

GENESIS = "0" * 64
_AUDIT_LOCK = Lock()

def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

def seal(root, paths):
    prev = GENESIS
    entries = []
    for index, path in enumerate(sorted(set(paths)), 1):
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        entry = {"id": f"E{index:03d}", "source": path.relative_to(root).as_posix(), "sha256": digest,
                 "previous": prev}
        entry["chain"] = hashlib.sha256(canonical(entry)).hexdigest()
        prev = entry["chain"]
        entries.append(entry)
    return entries

def verify(entries, root=None):
    previous = GENESIS
    for entry in entries:
        fields = {key: value for key, value in entry.items() if key != "chain"}
        digest = fields["sha256"]
        if entry["previous"] != previous or hashlib.sha256(canonical(fields)).hexdigest() != entry["chain"]:
            return False
        if root is not None:
            base = Path(root).resolve()
            source = (base / entry["source"]).resolve()
            if not source.is_relative_to(base) or not source.is_file():
                return False
            with source.open("rb") as handle:
                if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
                    return False
        previous = entry["chain"]
    return True

def audit(path, record):
    if path is None:
        return
    with _AUDIT_LOCK, path.open("a", encoding="utf-8") as handle:
        handle.write(canonical(record).decode("utf-8") + "\n")
