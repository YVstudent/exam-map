"""Build the small, made-up example course used in the README and tests.

Three decks (PPTX, PDF, and a letter-spaced PDF with an image-only page),
plus objectives, exam details and staff signals. All content is generic
teaching written for this example, not any university's slides.
Run: python make_demo.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
from minipdf import write_pdf  # noqa: E402


def build_pptx(path):
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "The cardiac cycle"
    s.placeholders[1].text = "Session 1.1, example deck"

    def bullets(title, items, notes=""):
        sl = prs.slides.add_slide(prs.slide_layouts[1])
        sl.shapes.title.text = title
        tf = sl.placeholders[1].text_frame
        for i, b in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = b
        if notes:
            sl.notes_slide.notes_text_frame.text = notes

    bullets("Phases of the cardiac cycle", [
        "Atrial systole tops up ventricular filling",
        "Isovolumetric contraction: all valves closed, pressure rises",
        "Ejection: aortic and pulmonary valves open",
        "Isovolumetric relaxation, then rapid ventricular filling",
    ], notes="Diastole takes about two thirds of the cycle at rest, so fast heart rates shorten filling time.")
    bullets("Heart sounds", [
        "S1: closure of the mitral and tricuspid valves",
        "S2: closure of the aortic and pulmonary valves",
        "S3: rapid ventricular filling, normal in the young, a sign of heart failure in older adults",
        "S4: atrial contraction into a stiff ventricle",
    ])
    sl = prs.slides.add_slide(prs.slide_layouts[5])
    sl.shapes.title.text = "Cardiac output"
    rows = [("Term", "Meaning"), ("Stroke volume", "Blood ejected per beat, about 70 ml at rest"),
            ("Cardiac output", "Heart rate x stroke volume, about 5 L per minute"),
            ("Frank-Starling mechanism", "More stretch (preload) gives a stronger contraction and a larger stroke volume")]
    tbl = sl.shapes.add_table(len(rows), 2, Inches(0.5), Inches(1.6), Inches(9), Inches(2)).table
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            tbl.cell(r, c).text = val
    prs.save(path)


def main():
    slides = HERE / "slides"
    slides.mkdir(exist_ok=True)
    build_pptx(slides / "Cardiac cycle (1.1).pptx")
    write_pdf(slides / "Heart failure (1.2).pdf", [
        ["Heart failure", "Example deck for session 1.2"],
        ["What heart failure is", "The heart cannot pump enough blood to meet the body's needs",
         "Common causes: ischaemic heart disease, hypertension, valve disease"],
        ["HFrEF and HFpEF", "HFrEF: heart failure with reduced ejection fraction, below 40 percent",
         "HFpEF: heart failure with preserved ejection fraction, 50 percent or more, stiff ventricle"],
        ["Symptoms and investigations", "Breathlessness, orthopnoea, ankle oedema and fatigue",
         "Investigations: NT-proBNP blood test, then echocardiogram; ECG and chest X-ray"],
        [],  # an image-only slide: no readable text
        ["Drug treatment", "ACE inhibitor and beta blocker for HFrEF, then a mineralocorticoid receptor antagonist",
         "Loop diuretics relieve fluid overload but do not improve survival"],
    ])
    write_pdf(slides / "ECG basics (1.3).pdf", [
        ["ECG basics", "Example deck for session 1.3"],
        ["Waves and intervals", "P wave: atrial depolarisation", "QRS complex: ventricular depolarisation",
         "T wave: ventricular repolarisation", "PR interval 120 to 200 ms, QRS under 120 ms"],
        ["Heart rate", "Regular rhythm: 300 divided by the number of large squares between R waves",
         "Irregular rhythm: count QRS complexes in 10 seconds and multiply by 6"],
        ["Atrial fibrillation", "Irregularly irregular rhythm with no P waves"],
    ], letter_spaced=True)
    print("Built", ", ".join(sorted(p.name for p in slides.iterdir())))


if __name__ == "__main__":
    main()
