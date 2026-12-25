import base64
import re
import io
import zipfile
from xml.sax.saxutils import escape
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from proseform_import import import_document
from proseform_manuscript import manuscript_docx
from proseform_store import Drafts

class DocumentImportTests(unittest.TestCase):
    def test_google_docs_normal_paragraphs_bypass_opening_heading_slots(self):
        package=io.BytesIO()
        w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
        with zipfile.ZipFile(package,'w') as archive:
            archive.writestr('word/document.xml', f'<w:document xmlns:w="{w}"><w:body>'
                '<w:p><w:pPr><w:rPr/></w:pPr><w:r><w:t>A fictional first paragraph.</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="Normal"/></w:pPr><w:r><w:t>A fictional second paragraph.</w:t></w:r></w:p>'
                '</w:body></w:document>')
            archive.writestr('word/styles.xml',f'<w:styles xmlns:w="{w}"><w:style w:styleId="Normal"><w:name w:val="Normal"/><w:basedOn w:val="Title"/></w:style></w:styles>')
        _,text=import_document('Fiction.docx',base64.b64encode(package.getvalue()).decode())
        self.assertEqual(text,'<sz0>A fictional first paragraph.</sz0>\n<sz0>A fictional second paragraph.</sz0>')
        exported=manuscript_docx('Fiction',text,{},layout='writing')
        with zipfile.ZipFile(io.BytesIO(exported)) as archive:
            document=ET.fromstring(archive.read('word/document.xml'))
        paragraphs=list(document.iter('{'+w+'}p'))
        for paragraph in paragraphs[:2]:
            self.assertIsNone(paragraph.find('./{'+w+'}pPr/{'+w+'}jc'))
            self.assertIsNone(paragraph.find('.//{'+w+'}b'))

    def test_exported_headings_keep_outline_and_use_layout_specific_indent(self):
        source = '<sz3>Fiction</sz3>\n<sz2>Chapter One</sz2>\n<sz1>Scene One</sz1>\n<sz0>Body prose.</sz0>\nA <sz2>large word</sz2> in body.'
        ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        attr = '{' + ns['w'] + '}val'
        for layout in ('writing', 'document', 'manuscript'):
            with self.subTest(layout=layout):
                data = manuscript_docx('Filename', source, {}, layout=layout)
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    doc = ET.fromstring(archive.read('word/document.xml'))
                    styles = ET.fromstring(archive.read('word/styles.xml'))
                paragraphs = {''.join(p.itertext()): p for p in doc.findall('.//w:body/w:p', ns)}
                for label, style_id, outline in [('Fiction', 'Title', '0'), ('Chapter One', 'Heading1', '0'), ('Scene One', 'Heading2', '1')]:
                    paragraph = paragraphs[label]
                    self.assertEqual(paragraph.find('w:pPr/w:pStyle', ns).get(attr), style_id)
                    indent = paragraph.find('w:pPr/w:ind', ns)
                    # Inline body heading sizes follow Writing's indent. These
                    # Title/Chapter examples occupy the preserved opening slots;
                    # manuscript/document exports keep separate presentation.
                    if layout == 'writing' and style_id == 'Heading2':
                        self.assertEqual(indent.get('{'+ns['w']+'}firstLine'), '720')
                    else:
                        self.assertIsNone(indent)
                    style = styles.find('w:style[@w:styleId="' + style_id + '"]', ns)
                    self.assertEqual(style.find('w:pPr/w:outlineLvl', ns).get(attr), outline)
                for label in ('Body prose.', 'A large word in body.'):
                    self.assertIsNone(paragraphs[label].find('w:pPr/w:pStyle', ns))
                _, imported = import_document('Roundtrip.docx', base64.b64encode(data).decode())
                for label, size in [('Fiction', 3), ('Chapter One', 2), ('Scene One', 1)]:
                    self.assertIn(f'<sz{size}>{label}</sz{size}>', imported)

    def test_google_docs_shortcut_has_actionable_error(self):
        with self.assertRaisesRegex(ValueError, 'Google Docs shortcut.*Download.*Microsoft Word'):
            import_document('My Manuscript.GDOC', base64.b64encode(b'{"doc_id":"fictional"}').decode())

    def test_word_heading_styles_and_centered_opening(self):
        w = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
        package = io.BytesIO()
        paragraphs = []
        for style, text in [('Title','Fiction'),('CustomChapter','Chapter One'),('Heading2','Scene One'),('Normal','Body stays plain')]:
            paragraphs.append(f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>')
        with zipfile.ZipFile(package, 'w') as archive:
            archive.writestr('word/document.xml', f'<w:document xmlns:w="{w}"><w:body>' + ''.join(paragraphs) + '</w:body></w:document>')
            archive.writestr('word/styles.xml', f'<w:styles xmlns:w="{w}"><w:style w:styleId="CustomChapter"><w:basedOn w:val="Heading1"/></w:style></w:styles>')
        _, text = import_document('Headings.docx', base64.b64encode(package.getvalue()).decode())
        self.assertEqual(text, '<sz3>Fiction</sz3>\n<sz2>Chapter One</sz2>\n<sz1>Scene One</sz1>\n<sz0>Body stays plain</sz0>')
        opening = manuscript_docx('Fiction', '<align:center>**Fiction**\n<align:center>**Chapter One**\nBody', {}, layout='document', include_title=False)
        _, text = import_document('Opening.docx', base64.b64encode(opening).decode())
        self.assertIn('<sz0>**Fiction**</sz0>', text)
        self.assertIn('<sz0>**Chapter One**</sz0>', text)


    def test_full_length_manuscript_import_save_and_reopen(self):
        source = '\n\n'.join(f'Fictional paragraph {i}. ' + 'The quiet station waited. ' * 20 for i in range(1000))
        package = io.BytesIO()
        with zipfile.ZipFile(package, 'w', zipfile.ZIP_DEFLATED) as archive:
            paragraphs = ''.join('<w:p><w:r><w:t>' + escape(line) + '</w:t></w:r></w:p>' for line in source.split('\n'))
            archive.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + paragraphs + '</w:body></w:document>')
        data = package.getvalue()
        title, text = import_document('Fictional manuscript.docx', base64.b64encode(data).decode())
        self.assertEqual(re.sub(r'</?sz0>', '', text).split(), source.split())
        with tempfile.TemporaryDirectory() as folder:
            library = Drafts(Path(folder))
            doc = library.create(title)
            library.save(doc['id'], title, text, doc['revision'])
            self.assertEqual(Drafts(Path(folder)).load(doc['id'])['text'], text)


    def test_word_roundtrip_preserves_text_blank_lines_tabs_and_emphasis(self):
        source='My novel\nChapter One\n\nA **bold** and *quiet* opening.\n\tManual indent\n<align:right>Right aligned'
        data=manuscript_docx('Fiction',source,{},layout='writing')
        title,text=import_document('Fiction.docx',base64.b64encode(data).decode())
        self.assertEqual(title,'Fiction')
        self.assertIn('\n\n',text)
        self.assertIn('**bold**',text)
        self.assertIn('*quiet*',text)
        self.assertIn('\tManual indent',text)
        self.assertIn('<align:right><sz0>Right aligned</sz0>',text)
        self.assertNotIn('END',text)
        self.assertIn('My novel',text)
        self.assertIn('Chapter One',text)

    def test_plain_text_import_and_invalid_word(self):
        self.assertEqual(import_document('Scene.txt',base64.b64encode(b'One\r\n\r\nTwo').decode()),('Scene','<sz0>One</sz0>\n\n<sz0>Two</sz0>'))
        with self.assertRaises(ValueError):
            import_document('Broken.docx',base64.b64encode(b'not a zip').decode())
        with self.assertRaises(ValueError):
            import_document('Unknown.pages','')

    def test_folder_survives_content_save_and_reopening_library(self):
        with tempfile.TemporaryDirectory() as folder:
            library=Drafts(Path(folder));doc=library.create('Fiction')
            library.move_folder(doc['id'],'Chapters')
            library.save(doc['id'],'Chapter One','Fictional text',doc['revision'])
            reopened=Drafts(Path(folder))
            self.assertEqual(reopened.list()[0]['folder'],'Chapters')
            self.assertEqual(reopened.load(doc['id'])['text'],'Fictional text')
