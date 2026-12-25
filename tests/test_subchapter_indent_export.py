"""Writing-fidelity DOCX follows the body indent for all toolbar heading sizes."""
import io
import base64
import unittest
import zipfile
import xml.etree.ElementTree as ET

from proseform_manuscript import manuscript_docx
from proseform_import import import_document

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


class SubchapterIndentExportTests(unittest.TestCase):
    SOURCE = ('<sz1>First inline line</sz1>\nOpening Chapter\nOrdinary body\n'
              '<sz1>Inline Subchapter body</sz1>\n# Authored Subchapter\n'
              '<sz2>Chapter size</sz2>\n<sz3>Title size</sz3>\n'
              '<sz2>Second chapter</sz2>\n<sz3>Second title</sz3>\n'
              '<align:center><sz2>Centered Chapter</sz2>\n'
              '<align:right><sz3>Right Title</sz3>\n'
              '\t<sz2>Manual outer Chapter</sz2>\n<sz3>\tManual inner Title</sz3>\n'
              '  <sz3>Manual outer Title spaces</sz3>\n'
              '<align:center><sz1>Centered Subchapter</sz1>\n'
              '<align:right><sz1>Right Subchapter</sz1>\n'
              '\t<sz1>Manual outer tab</sz1>\n<sz1>\tManual inner tab</sz1>\n'
              '  <sz1>Manual outer spaces</sz1>\n<sz1> Inline leading space</sz1>')

    def rows(self, layout):
        with zipfile.ZipFile(io.BytesIO(manuscript_docx('Fictional', self.SOURCE, {}, layout=layout))) as bundle:
            document = ET.fromstring(bundle.read('word/document.xml'))
        rows = {}
        for paragraph in document.iter(W+'p'):
            text = ''.join(node.text or '' for node in paragraph.iter(W+'t')).strip()
            properties = paragraph.find(W+'pPr')
            indent = properties.find(W+'ind')
            align = properties.find(W+'jc')
            style = properties.find(W+'pStyle')
            rows[text] = (indent.get(W+'firstLine') if indent is not None else None,
                          align.get(W+'val') if align is not None else None,
                          style.get(W+'val') if style is not None else None)
        return rows

    def test_writing_layout_matches_left_body_without_reclassifying_headings(self):
        rows = self.rows('writing')
        self.assertEqual(rows['Ordinary body'], ('720',None,None))
        self.assertEqual(rows['Inline Subchapter body'], ('720',None,'Heading2'))
        self.assertEqual(rows['Inline leading space'], ('720',None,'Heading2'))
        self.assertEqual(rows['First inline line'], (None,None,'Heading2'))
        self.assertEqual(rows['Authored Subchapter'], (None,'center','Heading2'))
        self.assertEqual(rows['Chapter size'], ('720',None,'Heading1'))
        self.assertEqual(rows['Title size'], ('720',None,'Title'))
        self.assertEqual(rows['Second chapter'], ('720',None,'Heading1'))
        self.assertEqual(rows['Second title'], ('720',None,'Title'))
        self.assertEqual(rows['Centered Chapter'], (None,'center','Heading1'))
        self.assertEqual(rows['Right Title'], (None,'right','Title'))
        self.assertEqual(rows['Manual outer Chapter'], (None,None,'Heading1'))
        self.assertEqual(rows['Manual inner Title'], (None,None,'Title'))
        self.assertEqual(rows['Manual outer Title spaces'], (None,None,'Title'))
        self.assertEqual(rows['Centered Subchapter'], (None,'center','Heading2'))
        self.assertEqual(rows['Right Subchapter'], (None,'right','Heading2'))
        for manual in ('Manual outer tab','Manual inner tab','Manual outer spaces'):
            self.assertEqual(rows[manual], (None,None,'Heading2'))

    def test_submission_and_generic_export_styles_remain_independent(self):
        for layout in ('manuscript','document'):
            with self.subTest(layout=layout):
                rows = self.rows(layout)
                self.assertEqual(rows['Inline Subchapter body'], (None,None,'Heading2'))
                self.assertEqual(rows['Chapter size'], (None,None,'Heading1'))
                self.assertEqual(rows['Title size'], (None,None,'Title'))
                self.assertEqual(rows['Authored Subchapter'], (None,'center','Heading2'))
                self.assertEqual(rows['Centered Subchapter'], (None,'center','Heading2'))

    def test_writing_docx_roundtrip_retains_body_heading_sizes_and_alignment(self):
        source = ('Fictional title\nFictional chapter\n'
                  '<sz1>Copper scene</sz1>\n<sz2>Silver chapter</sz2>\n'
                  '<sz3>Amber title</sz3>\n'
                  '<align:center><sz1>Centered scene</sz1>\n'
                  '<align:right><sz2>Right chapter</sz2>\n## Authored chapter')
        data = manuscript_docx('Fictional', source, {}, layout='writing')
        with zipfile.ZipFile(io.BytesIO(data)) as bundle:
            self.assertIsNone(bundle.testzip())
            document = ET.fromstring(bundle.read('word/document.xml'))
        rows = {''.join(n.text or '' for n in p.iter(W+'t')): p for p in document.iter(W+'p')}
        for label, size, style in [('Copper scene','29','Heading2'),
                                   ('Silver chapter','37','Heading1'),
                                   ('Amber title','47','Title')]:
            with self.subTest(label=label):
                p = rows[label]
                self.assertEqual(p.find(W+'pPr/'+W+'ind').get(W+'firstLine'), '720')
                self.assertEqual(p.find(W+'pPr/'+W+'pStyle').get(W+'val'), style)
                self.assertEqual(p.find('.//'+W+'sz').get(W+'val'), size)
        for label, align in [('Fictional title','center'),('Fictional chapter','center'),
                             ('Centered scene','center'),('Right chapter','right'),
                             ('Authored chapter','center')]:
            self.assertEqual(rows[label].find(W+'pPr/'+W+'jc').get(W+'val'), align)
            self.assertIsNone(rows[label].find(W+'pPr/'+W+'ind'))
        _, imported = import_document('Fictional.docx', base64.b64encode(data).decode())
        for label, size in [('Copper scene',1),('Silver chapter',2),('Amber title',3)]:
            self.assertIn(f'<sz{size}>{label}</sz{size}>', imported)
        self.assertIn('<align:right><sz2>Right chapter</sz2>', imported)
        self.assertIn('<align:center><sz1>Centered scene</sz1>', imported)
