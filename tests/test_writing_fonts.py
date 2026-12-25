import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from proseform_store import Drafts, FONTS, word_count
from proseform_manuscript import manuscript_docx

class WritingFontTests(unittest.TestCase):
    def test_selected_fonts_preserve_nested_formatting_in_word_export(self):
        data=manuscript_docx('Test','<f2>Arial **bold** <u>underline</u> <sz2>large</sz2></f2>\n<f13>Optima</f13>',{})
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            body=z.read('word/document.xml').decode()
        self.assertIn('w:ascii="Arial"',body)
        self.assertIn('w:ascii="Optima"',body)
        self.assertIn('<w:b/>',body)
        self.assertIn('<w:u w:val="single"/>',body)
        self.assertIn('<w:sz w:val="37"/>',body)
        self.assertNotIn('&lt;f2&gt;',body)
        self.assertEqual(word_count('<f13>one two</f13>'),2)

    def test_available_default_fonts_round_trip_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            drafts=Drafts(Path(folder))
            for font in FONTS:
                drafts.save_settings({'font':font,'name':'Preserve Author'})
                settings=drafts.settings()
                self.assertEqual(settings['font'],font)
                self.assertEqual(settings['name'],'Preserve Author')
            drafts.save_settings({'font':'unrecognized'})
            self.assertEqual(drafts.settings()['font'],'Times New Roman')
