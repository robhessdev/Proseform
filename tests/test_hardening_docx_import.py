"""Nested DOCX paragraph and ordinary inline formatting preservation."""
import base64
import io
import unittest
import zipfile

from proseform_import import import_document
from proseform_manuscript import manuscript_docx


def package(body):
    # Complete minimal OOXML ZIP with actual nested Word VML textbox markup.
    # No external resources, relationships, macros, or personal source.
    template = manuscript_docx("Synthetic DOCX fixture", "Fixture", {}, layout="writing")
    target = io.BytesIO()
    document = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                'xmlns:v="urn:schemas-microsoft-com:vml"><w:body>' + body + '</w:body></w:document>')
    with zipfile.ZipFile(io.BytesIO(template)) as original, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as result:
        for entry in original.infolist():
            result.writestr(entry.filename, document if entry.filename == "word/document.xml" else original.read(entry.filename))
    return base64.b64encode(target.getvalue()).decode("ascii")


class NestedParagraphImport(unittest.TestCase):
    def test_textbox_paragraphs_are_imported_exactly_once(self):
        body = (
            '<w:p><w:r><w:t xml:space="preserve">Outer first. </w:t></w:r>'
            '<w:r><w:pict><v:shape><v:textbox><w:txbxContent>'
            '<w:p><w:r><w:t>BOX ONE SENTINEL</w:t></w:r></w:p>'
            '<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>BOX TWO SENTINEL</w:t></w:r></w:p>'
            '</w:txbxContent></v:textbox></v:shape></w:pict></w:r>'
            '<w:r><w:t>Outer last.</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>Following paragraph.</w:t></w:r></w:p>'
        )
        title, text = import_document("Synthetic text boxes.docx", package(body))
        self.assertEqual(title, "Synthetic text boxes")
        self.assertEqual(text, "<sz0>Outer first. Outer last.</sz0>\n"
                               "<sz0>BOX ONE SENTINEL</sz0>\n"
                               "<sz0>**BOX TWO SENTINEL**</sz0>\n"
                               "<sz0>Following paragraph.</sz0>")
        for word in ("BOX ONE SENTINEL", "BOX TWO SENTINEL", "Outer first.", "Outer last."):
            self.assertEqual(text.count(word), 1)

    def test_ordinary_wrappers_including_links_and_inserted_runs_are_retained(self):
        body = (
            '<w:p><w:r><w:t xml:space="preserve">Plain </w:t></w:r>'
            '<w:hyperlink w:anchor="synthetic"><w:r><w:rPr><w:i/></w:rPr><w:t>linked</w:t></w:r></w:hyperlink>'
            '<w:r><w:t xml:space="preserve"> </w:t></w:r>'
            '<w:ins w:id="1"><w:r><w:rPr><w:u w:val="single"/></w:rPr><w:t>inserted</w:t></w:r></w:ins>'
            '<w:del w:id="2"><w:r><w:delText>deleted text</w:delText></w:r></w:del>'
            '<w:r><w:tab/><w:t>tabbed</w:t></w:r></w:p>'
            '<w:p></w:p>'
            '<w:p><w:pPr><w:jc w:val="right"/></w:pPr>'
            '<w:r><w:rPr><w:b/><w:i/><w:strike/></w:rPr><w:t>styled</w:t></w:r></w:p>'
        )
        _, text = import_document("Synthetic normal runs.docx", package(body))
        self.assertEqual(text, "<sz0>Plain *linked* <u>inserted</u>\ttabbed</sz0>\n\n"
                               "<align:right><sz0><s>***styled***</s></sz0>")
        self.assertNotIn("deleted text", text)


if __name__ == "__main__":
    unittest.main()
