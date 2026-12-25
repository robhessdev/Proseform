"""Read local Word and text documents without altering their originals."""
import base64
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'

def heading_size(props, styles, seen=None):
    if props is None:
        return None
    outline = props.find(W+'outlineLvl')
    if outline is not None:
        try:
            level = int(outline.get(W+'val', '9'))
            if level == 9:
                return None
            if 0 <= level < 9:
                return 2 if level == 0 else 1
        except ValueError:
            pass
    style_ref = props.find(W+'pStyle')
    if style_ref is None:
        style_ref = props.find(W+'basedOn')
    if style_ref is None:
        return None
    key = style_ref.get(W+'val', '')
    seen = set() if seen is None else seen
    if key in seen:
        return None
    seen.add(key)
    style = styles.get(key)
    name = style.find(W+'name') if style is not None else None
    label = (name.get(W+'val', key) if name is not None else key).lower().replace(' ', '')
    if label in ('normal', 'bodytext', 'defaultparagraphfont'):
        return None
    if label == 'title':
        return 3
    if label.startswith('heading') and label[7:].isdigit():
        return 2 if label[7:] == '1' else 1
    if style is not None:
        size = heading_size(style.find(W+'pPr'), styles, seen)
        if size is not None:
            return size
        return heading_size(style, styles, seen)
    return None

def paragraph_runs(paragraph):
    # Text boxes and other nested paragraph containers are visited separately
    # by document.iter(w:p). Do not count their runs in the enclosing paragraph
    # as well. Still descend ordinary wrappers (hyperlinks, inserted text,
    # structured-document runs) so their visible text is not lost.
    pending = list(reversed(list(paragraph)))
    while pending:
        node = pending.pop()
        if node.tag == W + 'p':
            continue
        if node.tag == W + 'r':
            yield node
        pending.extend(reversed(list(node)))


def import_document(name, encoded):
    if Path(name).suffix.lower() == '.gdoc':
        raise ValueError('This is a Google Docs shortcut, not the document. In Google Docs choose File → Download → Microsoft Word (.docx), then import that file.')
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as error:
        raise ValueError('Choose a valid document.') from error
    if len(data) > 10_000_000:
        raise ValueError('Import a document smaller than 10 MB.')
    suffix = Path(name).suffix.lower()
    if suffix in ('.txt', '.md'):
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('utf-16')
    elif suffix == '.docx':
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                info = archive.getinfo('word/document.xml')
                if info.file_size > 20_000_000:
                    raise ValueError('This Word document is too large.')
                document = ET.fromstring(archive.read(info))
                styles = {}
                if 'word/styles.xml' in archive.namelist():
                    style_info = archive.getinfo('word/styles.xml')
                    if style_info.file_size > 5_000_000:
                        raise ValueError('This Word document has too many styles.')
                    styles = {style.get(W+'styleId'): style for style in ET.fromstring(archive.read(style_info)).findall(W+'style')}
            paragraphs = []
            for paragraph in document.iter(W + 'p'):
                runs = []
                for run in paragraph_runs(paragraph):
                    value = ''.join(node.text or '' if node.tag == W+'t' else '\t' if node.tag == W+'tab' else '\n'
                                    for node in run if node.tag in (W+'t', W+'tab', W+'br', W+'cr'))
                    props = run.find(W+'rPr')
                    if value and props is not None:
                        for tag, mark in [('b','**'), ('i','*'), ('u','<u>'), ('strike','<s>')]:
                            prop = props.find(W+tag)
                            if prop is not None and prop.get(W+'val','true') not in ('0','false','none'):
                                value = mark + value + ({"<u>":"</u>","<s>":"</s>"}.get(mark,mark))
                    runs.append(value)
                value = ''.join(runs)
                props = paragraph.find(W+'pPr')
                align = props.find(W+'jc') if props is not None else None
                size = heading_size(props, styles)
                if value.strip():
                    size = 0 if size is None else size
                    value = f'<sz{size}>' + value + f'</sz{size}>'
                if align is not None and align.get(W+'val') in ('center','right'):
                    value = '<align:' + align.get(W+'val') + '>' + value
                paragraphs.append(value)
            text = '\n'.join(paragraphs)
        except (zipfile.BadZipFile, KeyError, ET.ParseError, RuntimeError, RecursionError) as error:
            raise ValueError('This file is not a readable Word .docx document.') from error
    else:
        raise ValueError('Choose a Word .docx, plain text .txt, or Markdown .md file. Export older Word or Pages files as .docx first.')
    if suffix == '.txt':
        text = re.sub(r'</?(?:sz[0-3]|f(?:[0-9]|1[0-3])|u|s)>|<align:(?:center|right)>', '', text)
        text = '\n'.join(f'<sz0>{line}</sz0>' if line.strip() else '' for line in text.splitlines())
    text = text.replace('\r\n','\n').replace('\r','\n')
    if len(text) > 2_000_000:
        raise ValueError('The imported document must contain fewer than two million characters.')
    return Path(name).stem[:200] or 'Imported document', text
