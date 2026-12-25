"""Standard manuscript format (Shunn modern) as a Word .docx, built with the standard library only.

12 pt Times New Roman (or Courier New for "classic"), double-spaced, 1-inch margins, 0.5-inch first-line
indents, ragged right, no space between paragraphs. An unnumbered title page carries contact details (left) and an approximate
word count (right), then the title and byline centred about a third of the way down. Story pagination starts at 1 and carries a
"Surname / Title / page" header. A line holding only #, *** or * * * becomes a centred # scene break, and
the manuscript ends with a centred END. *Words between asterisks* become italic.
"""
import io
import re
import zipfile
from xml.sax.saxutils import escape

from proseform_store import FONTS, indexed_words

ALIGNMENT = re.compile(r"^<align:(center|right)>")
SCENE_BREAK = re.compile(r"\s*(#|\*\s*\*\s*\*)\s*")
HEADING = re.compile(r"\s*(#{4}(?=\s)|#{1,3})\s*([^#\s].*?)\s*")
INLINE = re.compile(r"<u>(.*?)</u>|(\*{1,3})([^*\n]+)\2|<sz([0-3])>([^\n]*?)</sz\4>|<s>([^\n]*?)</s>|<f([0-9]|1[0-3])>([^\n]*?)</f\7>")
SIZES = (24, 29, 37, 47)
INVALID_XML = re.compile(r"[^\x09\x0a\x0d\x20-퟿-�\U00010000-\U0010ffff]")
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def approximate_words(count):
    step = 100 if count < 20_000 else 1000
    return max(step, round(count / step) * step)


def _text(value):
    return escape(INVALID_XML.sub("", value))


def _runs(text, inline_markup=True, *, level=None, title_style=False):
    def run(value, *, bold=False, italic=False, underline=False, strike=False, size=None, font=None):
        if not value:
            return ""
        props = "<w:b/>" if bold or title_style else ""
        props += "<w:i/>" if italic else ""
        props += '<w:u w:val="single"/>' if underline else ""
        props += "<w:strike/>" if strike else ""
        if font is not None:
            props += f'<w:rFonts w:ascii="{FONTS[font]}" w:hAnsi="{FONTS[font]}" w:eastAsia="{FONTS[font]}" w:cs="{FONTS[font]}"/>'
        if size is not None:
            props += f'<w:sz w:val="{SIZES[size]}"/>'
        elif title_style:
            props += '<w:sz w:val="36"/>'
        formatting = f"<w:rPr>{props}</w:rPr>" if props else ""
        return f'<w:r>{formatting}' + '<w:tab/>'.join(f'<w:t xml:space="preserve">{_text(part)}</w:t>' for part in value.split("\t")) + '</w:r>'

    def render(value, *, bold=False, italic=False, underline=False, strike=False, size=None, font=None):
        runs, offset = [], 0
        for match in INLINE.finditer(value):
            runs.append(run(value[offset:match.start()], bold=bold, italic=italic, underline=underline, strike=strike, size=size, font=font))
            underlined, marks, label, sized, content, struck, face, font_content = match.groups()
            if face is not None:
                runs.append(render(font_content, bold=bold, italic=italic, underline=underline, strike=strike, size=size, font=int(face)))
            elif underlined is not None:
                runs.append(render(underlined, bold=bold, italic=italic, underline=True, strike=strike, size=size, font=font))
            elif struck is not None:
                runs.append(render(struck, bold=bold, italic=italic, underline=underline, strike=True, size=size, font=font))
            elif sized is not None:
                runs.append(render(content, bold=bold, italic=italic, underline=underline, strike=strike, size=int(sized), font=font))
            else:
                runs.append(render(label, bold=bold or len(marks) >= 2, italic=italic or len(marks) % 2 == 1,
                                   underline=underline, strike=strike, size=size, font=font))
            offset = match.end()
        runs.append(run(value[offset:], bold=bold, italic=italic, underline=underline, strike=strike, size=size, font=font))
        return "".join(runs)

    return render(text, size=level) if inline_markup else run(text)


def _paragraph(runs, *, indent=False, center=False, alignment=None, single=False, before=0, keep=False, tab=False, new_page=False, line=480, style=None):
    props = []
    if style:
        props.append(f'<w:pStyle w:val="{style}"/>')
    if new_page:
        props.append("<w:pageBreakBefore/>")
    if keep:
        props.append("<w:keepNext/>")
    if tab:
        props.append('<w:tabs><w:tab w:val="right" w:pos="9360"/></w:tabs>')
    spacing = f'<w:spacing w:before="{before}" w:after="0" w:line="{240 if single else line}" w:lineRule="auto"/>'
    props.append(spacing)
    if indent:
        props.append('<w:ind w:firstLine="720"/>')
    if alignment or center:
        props.append(f'<w:jc w:val="{alignment or "center"}"/>')
    return f"<w:p><w:pPr>{''.join(props)}</w:pPr>{runs}</w:p>"


def manuscript_docx(title, text, settings, *, layout="manuscript", include_title=False):
    if layout not in ("document", "manuscript", "writing"):
        raise ValueError("Choose document or manuscript layout.")
    if not isinstance(include_title, bool):
        raise ValueError("Choose whether to include the draft title.")
    writing = layout == "writing"
    plain = layout != "manuscript"
    font = settings.get("font") if settings.get("font") in FONTS else FONTS[0]
    name = settings.get("name", "").strip()
    byline = settings.get("byline", "").strip() or name
    surname = (byline or name).split()[-1] if (byline or name) else "Author"
    title = " ".join(title.split()) or "Untitled"
    words = approximate_words(indexed_words(text))

    body = []
    contact = [name or byline] + [line for line in settings.get("address", "").splitlines() if line.strip()]
    contact += [settings.get(key, "").strip() for key in ("phone", "email")]
    contact = [line.strip() for line in contact if line and line.strip()] or [""]
    first = f'<w:r><w:t xml:space="preserve">{_text(contact[0])}</w:t></w:r><w:r><w:tab/>' \
            f'<w:t xml:space="preserve">about {words:,} words</w:t></w:r>'
    if plain and include_title and not writing:
        body.append(_paragraph(_runs(title, False, title_style=True), single=True, keep=True))
        body.append(_paragraph("", single=True))
    elif not plain:
        body.append(_paragraph(first, single=True, tab=True))
        body += [_paragraph(_runs(line, False), single=True) for line in contact[1:]]
        body.append(_paragraph(_runs(title, False), center=True, before=3600, keep=True))
        body.append(_paragraph(_runs(f"by {byline}" if byline else "", False), center=True, keep=True))
        body.append(_paragraph(""))
    page_geometry = ('<w:pgSz w:w="12240" w:h="15840"/>'
                     '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>')
    if not plain:
        # End the unnumbered title section; the next section starts story page 1.
        title_section = ('<w:sectPr><w:headerReference w:type="default" r:id="rIdFirst"/>'
                         '<w:type w:val="nextPage"/>' + page_geometry + '<w:titlePg/></w:sectPr>')
        body.append('<w:p><w:pPr>' + title_section + '</w:pPr></w:p>')
    chapters = 0
    opens_section = False
    for line_index, line in enumerate(text.replace("\r\n", "\n").split("\n")):
        if not line.strip():
            if plain:
                body.append(_paragraph("", single=not writing))
            continue
        alignment = ALIGNMENT.match(line)
        if alignment:
            line = line[alignment.end():]
        direction = alignment[1] if alignment else None
        heading = HEADING.fullmatch(line)
        sized_heading = re.fullmatch(r"<sz([1-3])>[^\n]+</sz\1>", line.strip())
        size = min(len(heading[1]), 3) if heading else int(sized_heading[1]) if sized_heading else None
        style = {3: "Title", 2: "Heading1", 1: "Heading2"}.get(size)
        if writing:
            if heading:
                level, words = len(heading.group(1)), heading.group(2)
                body.append(_paragraph(_runs(words, level=min(level, 3), title_style=True),
                                       center=not direction, alignment=direction, keep=True, line=348, style=style))
            elif sized_heading:
                # Inline writing sizes on ordinary body lines follow the editor's
                # first-line indent. Submission/document formats stay separate.
                indent = (line_index >= 2 and not direction and re.match(r"^<sz[1-3]>", line)
                          and not re.match(r"^<sz[1-3]> *\t", line))
                body.append(_paragraph(_runs(line), indent=indent, alignment=direction, keep=True, style=style))
            elif SCENE_BREAK.fullmatch(line):
                body.append(_paragraph(_runs("#", False), center=True))
            elif line_index < 2 and not direction and not re.search(r"<sz[0-3]>", line):
                body.append(_paragraph(_runs(line, level=3 if line_index == 0 else 2, title_style=True), center=True, keep=True, line=348, style="Title" if line_index == 0 else "Heading1"))
            else:
                body.append(_paragraph(_runs(line), indent=not direction and not re.match(r'^(?:<sz[0-3]>)?\s', line), alignment=direction))
            continue
        if heading:
            # "# Chapter" starts a new page (except the first); "## Scene" headings stay inline.
            level, words = len(heading.group(1)), heading.group(2)
            body.append(_paragraph(_runs(words, level=min(level, 3), title_style=level >= 3) if plain else _runs(words, False), center=True, alignment=direction, keep=True,
                                   new_page=level == 1 and chapters > 0 and len(body) > 0, style=style))
            chapters += level == 1
            opens_section = True
        elif sized_heading:
            body.append(_paragraph(_runs(line.strip()), alignment=direction, keep=True, style=style, line=360 if plain else 480))
            opens_section = True
        elif SCENE_BREAK.fullmatch(line):
            body.append(_paragraph(_runs("#", False), center=True))
            opens_section = False
        else:
            body.append(_paragraph(_runs(line.strip()), indent=not plain and not alignment, alignment=direction, line=360 if plain else 480))
            opens_section = bool(re.fullmatch(r"<sz([1-3])>[^\n]+</sz\1>", line.strip()))
    if not plain:
        body.append(_paragraph(_runs("END", False), center=True))

    header_text = f"{surname} / {title} / "
    header = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr {W}>'
              '<w:p><w:pPr><w:jc w:val="right"/></w:pPr>'
              f'<w:r><w:t xml:space="preserve">{_text(header_text)}</w:t></w:r>'
              '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
              '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r>'
              '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:hdr>')
    empty_header = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr {W}><w:p/></w:hdr>'
    section = ('<w:sectPr>' + ('' if plain else '<w:headerReference w:type="default" r:id="rIdHeader"/>')
               + page_geometry + ('' if plain else '<w:pgNumType w:start="1"/>') + '</w:sectPr>')
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>'
                + "".join(body) + section + "</w:body></w:document>")
    styles = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {W}>'
              '<w:docDefaults><w:rPrDefault><w:rPr>'
              f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>'
              '<w:color w:val="000000"/><w:sz w:val="24"/><w:szCs w:val="24"/><w:lang w:val="en-US"/>'
              '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
              '<w:spacing w:before="0" w:after="0" w:line="480" w:lineRule="auto"/>'
              '</w:pPr></w:pPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
              + ''.join(f'<w:style w:type="paragraph" w:styleId="{key}"><w:name w:val="{name}"/>'
                        '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
                        f'<w:pPr><w:keepNext/><w:ind w:firstLine="0"/><w:outlineLvl w:val="{outline}"/></w:pPr></w:style>'
                        for key, name, outline in [('Title', 'Title', 0), ('Heading1', 'heading 1', 0), ('Heading2', 'heading 2', 1)])
              + '</w:styles>')
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                     '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                     '<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
                     '<Override PartName="/word/header2.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
                     '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                     '</Types>')
    package_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                    '</Relationships>')
    document_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                     '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                     '<Relationship Id="rIdHeader" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>'
                     '<Relationship Id="rIdFirst" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header2.xml"/>'
                     '</Relationships>')
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:title>{_text(title)}</dc:title><dc:creator>{_text(byline or name)}</dc:creator></cp:coreProperties>')
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as package:
        for path, xml in (("[Content_Types].xml", content_types), ("_rels/.rels", package_rels),
                          ("word/document.xml", document), ("word/styles.xml", styles),
                          ("word/_rels/document.xml.rels", document_rels), ("word/header1.xml", header),
                          ("word/header2.xml", empty_header), ("docProps/core.xml", core)):
            package.writestr(path, xml)
    return output.getvalue()
