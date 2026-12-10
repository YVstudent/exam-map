"""A tiny PDF writer for tests and the example, so neither needs a PDF library.

pages: list of pages, each a list of text lines. Page 0 line 0 is drawn larger.
letter_spaced=True writes "w o r d  w o r d", like some lecture PDF exports.
An empty page list entry makes an image-only style page with no text.
"""


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(path, pages, letter_spaced=False):
    objs = []
    page_ids = []
    font_id = 3
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(None)  # pages, filled later
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for lines in pages:
        ops = ["BT"]
        y = 540
        for i, line in enumerate(lines):
            size = 22 if i == 0 else 13
            text = "  ".join(" ".join(w) for w in line.split()) if letter_spaced else line
            ops.append(f"/F1 {size} Tf 1 0 0 1 40 {y} Tm ({_esc(text)}) Tj")
            y -= 34 if i == 0 else 20
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content_id = len(objs)
        objs.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 842 595] /Resources << /Font << /F1 %d 0 R >> >> "
                     "/Contents %d 0 R >>" % (font_id, content_id)).encode())
        page_ids.append(len(objs))
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    objs[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    with open(path, "wb") as fh:
        fh.write(out)
