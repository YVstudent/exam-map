import tempfile
import unittest
import zipfile
from pathlib import Path

from helpers import make_pptx
from minipdf import write_pdf
from exammap import ingest
from exammap.textproc import fix_letter_spacing, stem, tokens


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_pptx_text_tables_groups_notes_and_image_only(self):
        f = self.tmp / "Deck (2.1).pptx"
        make_pptx(f, [
            ("Femoral triangle", ["Borders: inguinal ligament, sartorius, adductor longus"]),
            ("Contents", [["Structure", "Position"], ["Femoral artery", "Mid-inguinal point"]]),
            ("", []),
        ], notes={0: "NAVEL runs lateral to medial"}, image_only=(2,))
        units = ingest.read_pptx(f, ocr=False)
        self.assertEqual([u["n"] for u in units], [1, 2, 3])
        self.assertEqual(units[0]["title"], "Femoral triangle")
        self.assertIn("sartorius", units[0]["text"])  # text inside a group shape
        self.assertIn("NAVEL", units[0]["notes"])
        self.assertIn("Femoral artery | Mid-inguinal point", units[1]["text"])
        self.assertIn("no_text", units[2]["flags"])
        self.assertEqual(units[2]["images"], 1)

    def test_slide_figures_are_kept_for_picture_questions(self):
        import io
        from pptx import Presentation
        from PIL import Image
        prs = Presentation()
        sl = prs.slides.add_slide(prs.slide_layouts[5])
        sl.shapes.title.text = "An ECG strip"
        for size in ((600, 300), (40, 40)):  # a figure and an icon
            buf = io.BytesIO()
            Image.new("RGB", size, "white").save(buf, "PNG")
            buf.seek(0)
            sl.shapes.add_picture(buf, 0, 0)
        f = self.tmp / "e.pptx"
        prs.save(f)
        idx = ingest.build_index([str(f)], ocr="off", images_dir=self.tmp / "img")
        files = idx["decks"][0]["units"][0]["image_files"]
        self.assertEqual(files, ["d1-s1-1.png"])
        self.assertTrue((self.tmp / "img" / files[0]).exists())

    def test_pdf_pages_and_blank_page(self):
        f = self.tmp / "m.pdf"
        write_pdf(f, [["Meningitis", "Neisseria meningitidis causes a non-blanching rash"], []])
        units = ingest.read_pdf(f, ocr=False)
        self.assertEqual(units[0]["title"], "Meningitis")
        self.assertIn("non-blanching", units[0]["text"])
        self.assertIn("no_text", units[1]["flags"])

    def test_letter_spaced_pdf_is_repaired(self):
        f = self.tmp / "s.pdf"
        write_pdf(f, [["Blood gases", "Raised carbon dioxide causes acidosis", "Normal pH is 7.35 to 7.45"]],
                  letter_spaced=True)
        u = ingest.read_pdf(f, ocr=False)[0]
        self.assertEqual(u["title"], "Blood gases")
        self.assertIn("Raised carbon dioxide causes acidosis", u["text"])
        self.assertIn("7.35 to 7.45", u["text"])

    def test_letter_spacing_text_fallback(self):
        self.assertEqual(fix_letter_spacing("m e n i n g i t i s  i n  c h i l d r e n"), "meningitis in children")
        self.assertEqual(fix_letter_spacing("Normal text stays as it is"), "Normal text stays as it is")

    def test_markdown_and_docx(self):
        md = self.tmp / "notes.md"
        md.write_text("# Anaemia\nMicrocytic: iron deficiency\n# Platelets\nLifespan about 10 days\n")
        units = ingest.read_markdown(md)
        self.assertEqual([u["title"] for u in units], ["Anaemia", "Platelets"])
        docx = self.tmp / "h.docx"
        xml = ('<w:document xmlns:w="w"><w:body>'
               '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Haemophilia</w:t></w:r></w:p>'
               '<w:p><w:r><w:t>Factor VIII deficiency, X-linked</w:t></w:r></w:p></w:body></w:document>')
        with zipfile.ZipFile(docx, "w") as z:
            z.writestr("word/document.xml", xml)
        units = ingest.read_docx(docx)
        self.assertEqual(units[0]["title"], "Haemophilia")
        self.assertIn("Factor VIII", units[0]["text"])

    def test_build_index_skips_broken_files_and_warns(self):
        (self.tmp / "broken.pptx").write_bytes(b"not a pptx")
        write_pdf(self.tmp / "ok.pdf", [["Title", "Some body text here for the page"]])
        idx = ingest.build_index([str(self.tmp)], ocr="off")
        self.assertEqual([d["file"] for d in idx["decks"]], ["ok.pdf"])
        self.assertTrue(any("broken.pptx" in w for w in idx["warnings"]))

    def test_stemming_and_spelling(self):
        self.assertEqual(stem("anaemia"), stem("anemia"))
        self.assertEqual(stem("valve"), stem("valves"))
        self.assertEqual(stem("recognise"), stem("recognize"))
        self.assertNotIn("describe", tokens("Describe the femoral triangle", drop_lo_verbs=True))


if __name__ == "__main__":
    unittest.main()
