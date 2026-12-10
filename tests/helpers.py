import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "exam-map" / "scripts"
DEMO = ROOT / "examples" / "cardio-demo"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def make_pptx(path, slides, notes=None, image_only=()):
    """slides: list of (title, [bullets]) or (title, table_rows)."""
    from pptx import Presentation
    from pptx.util import Inches
    import io
    from PIL import Image

    prs = Presentation()
    for i, (title, body) in enumerate(slides):
        if i in image_only:
            sl = prs.slides.add_slide(prs.slide_layouts[6])
            buf = io.BytesIO()
            Image.new("RGB", (40, 30), "white").save(buf, "PNG")
            buf.seek(0)
            sl.shapes.add_picture(buf, 0, 0)
            continue
        sl = prs.slides.add_slide(prs.slide_layouts[5])
        sl.shapes.title.text = title
        if body and isinstance(body[0], (list, tuple)):
            tbl = sl.shapes.add_table(len(body), len(body[0]), Inches(0.5), Inches(1.5), Inches(8), Inches(2)).table
            for r, row in enumerate(body):
                for c, v in enumerate(row):
                    tbl.cell(r, c).text = v
        else:
            grp = sl.shapes.add_group_shape()
            tb = grp.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(8), Inches(4)).text_frame
            for j, b in enumerate(body):
                p = tb.paragraphs[0] if j == 0 else tb.add_paragraph()
                p.text = b
        if notes and i in notes:
            sl.notes_slide.notes_text_frame.text = notes[i]
    prs.save(path)


def read_json(p):
    return json.loads(Path(p).read_text())
