from collections import defaultdict
import csv
from datetime import datetime
from functools import lru_cache
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

def _tesseract(file, binary):
    result = subprocess.run(
        [binary, str(file), "stdout", "-l", "eng", "--psm", "6", "tsv"],
        capture_output=True, text=True, encoding="utf-8", check=True, timeout=60,
    )
    lines = defaultdict(list)
    for row in csv.DictReader(io.StringIO(result.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] == "5" and row["text"]:
            words = lines[row["block_num"], row["par_num"], row["line_num"]]
            words.append({"text": row["text"], "x": int(row["left"]), "y": int(row["top"]),
                          "w": int(row["width"]), "h": int(row["height"])})
    return {"rows": [{"text": " ".join(w["text"] for w in words), "words": words}
                     for words in lines.values()]}

def _recognize(folder, images):
    binary = os.environ.get("ANVESHAN_TESSERACT") or shutil.which("tesseract")
    if binary:
        return [_tesseract(file, binary) for file in images]
    if os.name == "nt":
        script = Path(__file__).with_name("winocr.ps1")
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
             str(script), "-Folder", folder],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
        if result.returncode == 0:
            return json.loads(result.stdout)
        raise ValueError(f"Windows OCR failed: {result.stderr.strip() or result.stdout.strip()}")
    raise ValueError("Install Tesseract with English language support to read scanned PDFs.")

def _deskew(image):
    width = 2339
    image = image.convert("L")
    if image.width != width:
        image = image.resize((width, round(image.height * width / image.width)), Image.Resampling.BICUBIC)
    dark = np.asarray(image) < 140
    bands = [(x + 50, int(projection.argmax()), int(projection.max()))
             for x in range(950, 2150, 100)
             if (projection := dark[:420, x:x + 100].sum(axis=1)).size]
    reliable = [(x, y) for x, y, length in bands if length >= 40]
    slope = np.polyfit(*zip(*reliable), 1)[0] if len(reliable) >= 4 else 0
    if abs(slope) > .07:
        slope = 0
    corrected = image.rotate(float(np.degrees(np.arctan(slope))),
                             resample=Image.Resampling.BICUBIC, fillcolor=255)
    pixels = np.asarray(corrected)
    separator = int((pixels[:420, 1520:2090] < 140).sum(axis=1).argmax())
    return corrected, separator

def _ocr_pages(path):
    reader = PdfReader(path)
    with TemporaryDirectory(prefix="anveshan-ocr-") as folder:
        files, numeric_files, pages = [], [], []
        for index, page in enumerate(reader.pages, 1):
            images = list(page.images)
            if len(images) != 1:
                raise ValueError(f"{path.name}, page {index}: expected a whole-page image")
            corrected, separator = _deskew(images[0].image)
            scale = 1.65
            width, height = 1510, min(1535, corrected.height)
            crop = corrected.crop((0, 0, width, height)).resize((round(width * scale), round(height * scale)),
                                                                Image.Resampling.LANCZOS)
            file = Path(folder) / f"{index:04}.png"
            crop.save(file)
            files.append(file)
            strip = corrected.crop((961, 0, 1509, height))
            strip = strip.resize((strip.width * 2, strip.height * 2), Image.Resampling.LANCZOS)
            number_file = Path(folder) / f"{1000 + index:04}.png"
            strip.save(number_file)
            numeric_files.append(number_file)
            pages.append((np.asarray(corrected), separator, scale))
        recognized = _recognize(folder, files + numeric_files)
        return list(zip(pages, recognized[:len(pages)], recognized[len(pages):]))

_DIGIT_CONFUSIONS = str.maketrans("OoØøGgQqIl|SsZz", "000099001115522")

def _digits(text):
    return text.strip().translate(_DIGIT_CONFUSIONS)

def _date(text):
    text = re.sub(r"\s+", "", _digits(text)).replace(".", "-").replace("/", "-")
    if re.fullmatch(r"\d{8}", text):
        text = f"{text[:2]}-{text[2:4]}-{text[4:]}"
    try:
        return datetime.strptime(text, "%d-%m-%Y").strftime("%d-%m-%Y")
    except ValueError:
        return ""

def _amount(text):
    text = re.sub(r"\s+", "", _digits(text)).replace("a", "0").replace("•", ".")
    if re.fullmatch(r"\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2}", text):
        return text
    return ""

def _normalize_glyph(patch):
    coordinates = np.argwhere(patch < 150)
    if not len(coordinates):
        return np.zeros((16, 10), dtype=bool)
    top, left = coordinates.min(axis=0)
    bottom, right = coordinates.max(axis=0) + 1
    return np.asarray(Image.fromarray(patch[top:bottom, left:right]).resize((10, 16))) < 160

@lru_cache(maxsize=1)
def _glyphs():
    paths = ["DejaVuSansMono.ttf"]
    if os.name == "nt":
        system = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
        if system:
            paths.insert(0, str(Path(system) / "Fonts" / "consola.ttf"))
    fonts = []
    for path in paths:
        try:
            fonts.append(ImageFont.truetype(path, 16))
        except OSError:
            continue
    if not fonts:
        fonts = [ImageFont.load_default(size=16)]
    shapes = defaultdict(list)
    for font in fonts:
        for ch in "0123456789":
            sample = Image.new("L", (24, 25), 255)
            ImageDraw.Draw(sample).text((3, 1), ch, font=font, fill=0)
            shapes[ch].append(_normalize_glyph(np.asarray(sample)))
    return dict(shapes)

def _numeric(pixels, top, left, right, *, date=False):
    region = pixels[max(0, top - 3):top + 16, left:right]
    dark = (region < 147).sum(axis=0)
    meaningful = np.flatnonzero(dark >= 4)
    if not len(meaningful):
        return ""
    # A fixed-pitch column has ten-pixel digit slots at reference
    # resolution. Search a small phase range to account for deskew.
    head, end = int(meaningful[0]), int(meaningful[-1])
    best = None
    for phase in range(max(0, head - 4), head + 1):
        edge_noise = sum(int(dark[pos - 1:pos + 1].sum()) for pos in range(phase + 10, end, 10))
        if best is None or edge_noise < best[0]:
            best = edge_noise, phase
    values = []
    for position in range(best[1], end + 1, 10):
        patch = region[:, position:position + 10]
        mask = np.argwhere(patch < 150)
        if len(mask) < 2:
            values.append("-" if date else ".")
            continue
        height = int(mask[:, 0].max() - mask[:, 0].min() + 1)
        if height <= 5:
            values.append("-" if date else ".")
        else:
            image = _normalize_glyph(patch)
            ch = min(_glyphs(), key=lambda k: min(np.count_nonzero(image != ref) for ref in _glyphs()[k]))
            values.append(ch)
    if date:
        return _date("".join(values[:10]))
    value = "".join(values)
    if len(value) >= 4 and value[-2:].isdigit():
        whole = value[:-3]
        integers = [digit for index, digit in enumerate(reversed(whole), 1) if index % 4 != 0]
        integers = "".join(reversed(integers))
        if integers.isdigit():
            return integers + "." + value[-2:]
    return ""

def _row_tops(pixels, separator):
    scores = (pixels[:, 44:169] < 145).sum(axis=1) + (pixels[:, 189:315] < 145).sum(axis=1)
    indices = np.flatnonzero(scores >= 18)
    bands = np.split(indices, np.flatnonzero(np.diff(indices) > 4) + 1)
    candidates = [int(band[0]) for band in bands if len(band) >= 5
                  and separator + 4 <= band[0] <= min(1510, pixels.shape[0] - 25)]
    # Stop before the closing balance or footer, which uses a different
    # vertical rhythm and has no second date.
    rows = []
    for top in candidates:
        if (pixels[top - 2:top + 13, 189:315] < 145).sum() < 50:
            continue
        if rows and top - rows[-1] > 40:
            break
        rows.append(top)
    return rows

def _clean_narration(narration):
    narration = narration.replace("Ø", "0").replace("ø", "0")
    if re.search(r"^\s*[AÄ]TM", narration, re.I):
        narration = re.sub(r"^\s*[AÄ]TM", "ATM", narration, flags=re.I)
        narration = re.sub(r"\b([A-Z]{3})([0OQD][0OQDSg0-9lI]{3})\b",
                            lambda m: m[1] + _digits(m[2]).replace("D", "0"), narration, flags=re.I)
    # Correct character confusions only inside numeric reference segments.
    narration = re.sub(r"([/: -])([0-9OoGgQqIlSsZz]{12})(?=$|[/: -])",
                       lambda m: m[1] + _digits(m[2]), narration)
    narration = re.sub(r"\b([A-Z]{4}[NR])([0-9OoGgQqIlSsZz]{10,18})\b",
                       lambda m: m[1] + _digits(m[2]), narration, flags=re.I)
    narration = re.sub(r"^I(?:MPS|WS|t,?1?PS)(?=/)", "IMPS", narration, flags=re.I)
    return narration

def scanned_tables(path):
    """Read BoB-style scans from physical row bands and locally OCRed words."""
    metadata, rows = [], []
    for page_number, ((pixels, separator, scale), recognized, numbers) in enumerate(_ocr_pages(path), 1):
        lines = recognized["rows"]
        words = [{key: value / scale if key in {"x", "y", "w", "h"} else value for key, value in word.items()}
                 for line in lines for word in line["words"]]
        strip = [dict(text=w["text"], x=w["x"] / 2 + 961, y=w["y"] / 2, h=w["h"] / 2)
                 for line in numbers["rows"] for w in line["words"]]
        top_rows = _row_tops(pixels, separator)
        if not top_rows:
            raise ValueError(f"{path.name}, page {page_number}: no projected transaction rows")
        if page_number == 1:
            for line in lines:
                if min(w["y"] for w in line["words"]) / scale < separator - 12:
                    text = line["text"]
                    text = re.sub(r"^(Account Name)\s+(?=[A-Z])", r"\1 : ", text)
                    metadata.append(text)
        for index, top in enumerate(top_rows, 1):
            group = sorted((w for w in words if top - 8 <= w["y"] + .40 * w["h"] <= top + 20),
                           key=lambda w: w["x"])
            bounds = (170, 318, 855, 969, 1145, 1312)
            columns = [[] for _ in range(7)]
            for word in group:
                column = sum(word["x"] >= bound for bound in bounds)
                columns[column].append(word["text"])
            text = [" ".join(column) for column in columns]
            dates = [_date(text[0]), _date(text[1]), _numeric(pixels, top, 40, 170, date=True),
                     _numeric(pixels, top, 170, 318, date=True)]
            stamp = next((value for value in dates if value and dates.count(value) >= 2),
                         next((value for value in dates if value), ""))
            amounts = []
            alternates = []
            raster = []
            for column, left, right in ((4, 974, 1130), (5, 1146, 1300), (6, 1315, 1505)):
                observed = _amount(text[column])
                nearby = sorted((w for w in strip if left <= w["x"] < right and
                                 top - 8 <= w["y"] + .40 * w["h"] <= top + 20), key=lambda w: w["x"])
                alternative = _amount(" ".join(w["text"] for w in nearby))
                template = _numeric(pixels, top, left, right)
                amounts.append(observed or alternative or template)
                alternates.append(alternative)
                raster.append(template)
            source = f"page {page_number} OCR row {index}"
            rows.append((source, [stamp, "", _clean_narration(text[2]), text[3], *amounts, *alternates, *raster]))
        for line in lines:
            if "closing balance" in line["text"].lower():
                top = min(word["y"] for word in line["words"]) / scale
                around = sorted((word for word in words if abs(word["y"] - top) <= 7),
                                key=lambda word: word["x"])
                joined = " ".join(word["text"] for word in around)
                value = re.search(r"(?<=:)\s*([\dOoØø,\s]+[. ]\s*[\dOoØø]{2})",
                                  joined, flags=re.IGNORECASE)
                if value and (parsed := _amount(value[1])):
                    metadata.append("Closing Balance : " + parsed)
    return metadata, rows
