"""Read lecture material into a slide-level index.

Supports PPTX (slide text, tables, grouped shapes, speaker notes), PDF (page
text, letter-spaced text repair), DOCX, Markdown and plain text. Slides or
pages with no readable text are flagged; if Tesseract is installed they are
OCR'd, otherwise they stay flagged so coverage can be read with care.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .textproc import clean_text, fix_letter_spacing

SUPPORTED = {".pptx", ".pdf", ".docx", ".md", ".markdown", ".txt"}
MIN_TEXT = 15  # characters below which a slide counts as having no readable text


def _ocr_available() -> bool:
    try:
        import pytesseract  # noqa: F401
        from PIL import Image  # noqa: F401
    except Exception:
        return False
    return shutil.which("tesseract") is not None


def _ocr_image(pil_image) -> str:
    import pytesseract

    return pytesseract.image_to_string(pil_image)


# ---------------------------------------------------------------- PPTX

def _shape_texts(shape, out: list[str], counts: dict):
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    st = getattr(shape, "shape_type", None)
    if st == MSO_SHAPE_TYPE.GROUP:
        for s in shape.shapes:
            _shape_texts(s, out, counts)
        return
    if st == MSO_SHAPE_TYPE.PICTURE or hasattr(shape, "image"):
        counts["images"] += 1
        counts.setdefault("blobs", [])
        try:
            counts["blobs"].append(shape.image.blob)
            counts.setdefault("exts", []).append(shape.image.ext)
        except Exception:
            pass
    if getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            cells = [c.text.strip() for c in row.cells]
            out.append(" | ".join(c for c in cells if c))
        return
    if getattr(shape, "has_chart", False) and shape.has_chart:
        try:
            chart = shape.chart
            if chart.has_title:
                out.append(chart.chart_title.text_frame.text)
            for plot in chart.plots:
                out.append(", ".join(str(c) for c in plot.categories))
        except Exception:
            pass
        return
    if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
        for p in shape.text_frame.paragraphs:
            t = "".join(r.text for r in p.runs).strip() or p.text.strip()
            if t:
                out.append(t)


MIN_IMAGE_PX = 200  # smaller pictures are icons and logos, not figures worth a picture question


def _save_images(blobs: list[bytes], exts: list[str], images_dir: Path, prefix: str) -> list[str]:
    """Keep a slide's figures as files, so picture questions can use them. Needs Pillow."""
    try:
        from PIL import Image
    except Exception:
        return []
    saved = []
    for k, (blob, ext) in enumerate(zip(blobs, exts), start=1):
        try:
            im = Image.open(io.BytesIO(blob))
            if min(im.size) < MIN_IMAGE_PX:
                continue
            name = f"{prefix}-{k}.{'jpg' if ext in ('jpg', 'jpeg') else 'png'}"
            im.convert("RGB").save(images_dir / name) if name.endswith("jpg") else im.save(images_dir / name)
            saved.append(name)
        except Exception:
            continue
    return saved


def read_pptx(path: Path, ocr: bool, images_dir: Path | None = None, deck_id: str = "d") -> list[dict]:
    from pptx import Presentation

    prs = Presentation(str(path))
    units = []
    for i, slide in enumerate(prs.slides, start=1):
        title = ""
        try:
            if slide.shapes.title is not None and slide.shapes.title.has_text_frame:
                title = slide.shapes.title.text_frame.text.strip()
        except Exception:
            title = ""
        lines: list[str] = []
        counts = {"images": 0}
        for shape in slide.shapes:
            _shape_texts(shape, lines, counts)
        if title and lines and lines[0].strip() == title:
            lines = lines[1:]
        notes = ""
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text if slide.notes_slide.notes_text_frame else ""
        text = clean_text("\n".join(lines))
        flags = []
        if len(title) + len(text) < MIN_TEXT:
            flags.append("no_text")
            if ocr and counts.get("blobs"):
                from PIL import Image

                got = []
                for blob in counts["blobs"]:
                    try:
                        got.append(_ocr_image(Image.open(io.BytesIO(blob))))
                    except Exception:
                        pass
                ocr_text = clean_text("\n".join(got))
                if len(ocr_text) >= MIN_TEXT:
                    text = ocr_text
                    flags = ["ocr"]
        if not title:
            title = text.splitlines()[0][:90] if text else ""
        unit = {
            "n": i, "label": f"slide {i}", "title": title, "text": text,
            "notes": clean_text(notes), "images": counts["images"], "flags": flags,
        }
        if images_dir is not None and counts.get("blobs"):
            files = _save_images(counts["blobs"], counts.get("exts", []), images_dir, f"{deck_id}-s{i}")
            if files:
                unit["image_files"] = files
        units.append(unit)
    return units


# ---------------------------------------------------------------- PDF

def _first_line(text: str) -> str:
    for line in text.splitlines():
        s = line.strip()
        if len(s) >= 3 and not re.fullmatch(r"[\d\s/.]+", s):
            return s[:90]
    return ""


def _looks_letter_spaced(text: str) -> bool:
    toks = text.split()
    return len(toks) >= 12 and sum(1 for t in toks if len(t) == 1) / len(toks) > 0.6


def _respace_by_geometry(tp) -> str:
    """Rebuild words from character boxes when every letter is followed by a space.

    Inside a word the gap between letters is about one space wide; between
    words it is clearly wider. Lines are split where the baseline jumps.
    """
    n = tp.count_chars()
    chars = []
    for i in range(n):
        ch = tp.get_text_range(i, 1)
        if not ch or ch.isspace():
            continue
        left, bottom, right, top = tp.get_charbox(i)
        chars.append((ch, left, bottom, right, top))
    if not chars:
        return ""
    lines, cur = [], [chars[0]]
    base = chars[0][2] if chars[0][0].isalnum() else None
    for c in chars[1:]:
        prev = cur[-1]
        height = max(c[4] - c[2], prev[4] - prev[2], 1.0)
        went_back = c[1] < prev[1] - 2 * height
        jumped = c[0].isalnum() and base is not None and abs(c[2] - base) > 0.6 * height
        if went_back or jumped:
            lines.append(cur)
            cur = [c]
        else:
            cur.append(c)
        if c[0].isalnum():
            base = c[2]
    lines.append(cur)
    out = []
    for line in lines:
        gaps = sorted(b[1] - a[3] for a, b in zip(line, line[1:]))
        if not gaps:
            out.append(line[0][0])
            continue
        small = gaps[len(gaps) // 4]  # letter gap: most gaps are inside words
        cut = small + max(1.0, 0.6 * (line[0][4] - line[0][2]) * 0.5)
        word = line[0][0]
        for a, b in zip(line, line[1:]):
            word += (" " if b[1] - a[3] > cut else "") + b[0]
        out.append(word)
    return "\n".join(out)


def read_pdf(path: Path, ocr: bool) -> list[dict]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    units = []
    try:
        for i in range(len(pdf)):
            page = pdf[i]
            tp = page.get_textpage()
            raw = tp.get_text_range() or ""
            if _looks_letter_spaced(raw):
                try:
                    raw = _respace_by_geometry(tp) or raw
                except Exception:
                    pass
            tp.close()
            text = clean_text(fix_letter_spacing(raw.replace("\r", "\n")))
            flags = []
            if len(text) < MIN_TEXT:
                flags.append("no_text")
                if ocr:
                    try:
                        img = page.render(scale=2).to_pil()
                        ocr_text = clean_text(_ocr_image(img))
                        if len(ocr_text) >= MIN_TEXT:
                            text, flags = ocr_text, ["ocr"]
                    except Exception:
                        pass
            page.close()
            title = _first_line(text)
            body = text
            if title and body.startswith(title):
                body = body[len(title):].strip()
            units.append({"n": i + 1, "label": f"page {i + 1}", "title": title, "text": body,
                          "notes": "", "images": 0, "flags": flags})
    finally:
        pdf.close()
    return units


# ---------------------------------------------------------------- DOCX, Markdown, text

def _split_sections(lines: list[tuple[int, str]]) -> list[dict]:
    """lines: (heading_level or 0, text). Each heading starts a unit."""
    units: list[dict] = []
    cur = {"title": "", "body": []}

    def flush():
        if cur["title"] or any(b.strip() for b in cur["body"]):
            n = len(units) + 1
            units.append({"n": n, "label": f"section {n}", "title": cur["title"],
                          "text": clean_text("\n".join(cur["body"])), "notes": "", "images": 0, "flags": []})

    for level, text in lines:
        if level:
            flush()
            cur = {"title": text.strip(), "body": []}
        else:
            cur["body"].append(text)
    flush()
    return units


def read_markdown(path: Path) -> list[dict]:
    lines = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)", line)
        lines.append((len(m.group(1)), m.group(2)) if m else (0, line))
    return _split_sections(lines)


def read_docx(path: Path) -> list[dict]:
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    lines = []
    for para in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S):
        text = "".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", para, flags=re.S))
        text = re.sub(r"&lt;", "<", re.sub(r"&gt;", ">", re.sub(r"&amp;", "&", text)))
        style = re.search(r'<w:pStyle w:val="([^"]+)"', para)
        level = 0
        if style and re.match(r"(?i)heading\s*\d|title", style.group(1)):
            level = 1
        if text.strip() or level:
            lines.append((level, text))
    return _split_sections(lines)


# ---------------------------------------------------------------- index

def discover(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for p in paths:
        pp = Path(p)
        if pp.is_dir():
            found.extend(sorted(f for f in pp.rglob("*") if f.suffix.lower() in SUPPORTED and not f.name.startswith(("~$", "."))))
        elif pp.suffix.lower() in SUPPORTED:
            found.append(pp)
    seen, out = set(), []
    for f in found:
        key = f.resolve()
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def build_index(paths: list[str], ocr: str = "auto", exclude: list[str] | None = None,
                images_dir: str | Path | None = None) -> dict:
    use_ocr = _ocr_available() if ocr == "auto" else ocr == "on"
    if images_dir is not None:
        images_dir = Path(images_dir)
        images_dir.mkdir(parents=True, exist_ok=True)
    decks, warnings = [], []
    exclude = [e.lower() for e in (exclude or [])]
    for f in discover(paths):
        if any(e in f.name.lower() for e in exclude):
            continue
        ext = f.suffix.lower()
        try:
            if ext == ".pptx":
                units, kind = read_pptx(f, use_ocr, images_dir, f"d{len(decks) + 1}"), "pptx"
            elif ext == ".pdf":
                units, kind = read_pdf(f, use_ocr), "pdf"
            elif ext == ".docx":
                units, kind = read_docx(f), "docx"
            else:
                units, kind = read_markdown(f), "notes"
        except Exception as exc:  # a broken file should not stop the run
            warnings.append(f"Could not read {f.name}: {exc}")
            continue
        no_text = sum(1 for u in units if "no_text" in u["flags"])
        if units and no_text / len(units) > 0.3:
            warnings.append(f"{f.name}: {no_text} of {len(units)} slides have no readable text"
                            + ("" if use_ocr else " (install Tesseract to OCR them)"))
        decks.append({"id": f"d{len(decks) + 1}", "name": f.stem, "file": f.name, "kind": kind, "units": units})
    if not decks:
        warnings.append("No readable material found.")
    return {
        "version": 1,
        "images_dir": str(images_dir) if images_dir is not None else None,
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ocr": use_ocr,
        "decks": decks,
        "warnings": warnings,
    }


def summarise(index: dict) -> str:
    lines = []
    for d in index["decks"]:
        nt = sum(1 for u in d["units"] if "no_text" in u["flags"])
        oc = sum(1 for u in d["units"] if "ocr" in u["flags"])
        extra = (f", {nt} without text" if nt else "") + (f", {oc} OCR'd" if oc else "")
        lines.append(f"{d['name']} ({d['kind']}): {len(d['units'])} units{extra}")
    lines.extend(f"Warning: {w}" for w in index["warnings"])
    return "\n".join(lines)


def save(index: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(index, indent=1, ensure_ascii=False), encoding="utf-8")
