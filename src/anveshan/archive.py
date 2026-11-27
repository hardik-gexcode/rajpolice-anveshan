from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from shutil import copyfileobj
from stat import S_ISLNK
from tempfile import TemporaryDirectory
from zipfile import ZipFile, is_zipfile

CASE_SECTIONS = {"01_bank_statements", "02_complaints", "05_infrastructure",
                 "06_lawful_responses_SIMULATED", "07_request_templates"}
MAX_UNCOMPRESSED = 600 * 1024 ** 2

@contextmanager
def case_folder(source, *, include_simulated=False):
    source = Path(source)
    if source.is_dir():
        yield source
        return
    if not is_zipfile(source):
        raise ValueError("Supply a case directory or its ZIP archive.")
    with ZipFile(source) as archive, TemporaryDirectory(prefix="anveshan-case-") as location:
        candidates, members = set(), []
        for entry in archive.infolist():
            path = PurePosixPath(entry.filename.replace("\\", "/"))
            if entry.is_dir():
                continue
            if path.is_absolute() or any(part == ".." or ":" in part for part in path.parts):
                raise ValueError("The input ZIP contains an unsafe path.")
            at = next((index for index, part in enumerate(path.parts) if part in CASE_SECTIONS), None)
            if at is None:
                continue
            section = path.parts[at]
            prefix = path.parts[:at]
            if section == "01_bank_statements":
                candidates.add(prefix)
            if section == "06_lawful_responses_SIMULATED" and not include_simulated:
                continue
            if S_ISLNK(entry.external_attr >> 16) or any(part.rstrip(" .") != part for part in path.parts):
                raise ValueError("The input ZIP contains an unsupported entry.")
            members.append((entry, prefix, path.parts[at:]))
        if len(candidates) != 1:
            raise ValueError("The ZIP must contain one PS05 case root.")
        root_prefix = next(iter(candidates))
        picked = [(entry, parts) for entry, prefix, parts in members if prefix == root_prefix]
        if len(picked) > 3000 or sum(entry.file_size for entry, _ in picked) > MAX_UNCOMPRESSED:
            raise ValueError("The input ZIP exceeds the supported exhibit size.")
        root = Path(location).resolve()
        for entry, parts in picked:
            target = root.joinpath(*parts).resolve()
            if not target.is_relative_to(root) or target.exists():
                raise ValueError("The input ZIP contains a duplicate or unsafe exhibit.")
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as incoming, target.open("xb") as output:
                copyfileobj(incoming, output)
        yield root
