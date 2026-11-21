#!/usr/bin/env python3
"""Replace only Route B's existing text boxes; gray inline explanations."""
import argparse
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

import build_research_deck as design
from correct_route_b_in_place import styled_text

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/research-deck-20261114'


def colored_lines(markup, size, width):
    """Retain gray bracket color even when an explanation wraps to a new line."""
    depth = 0
    result = []
    for line in design.wrap(markup, size, width):
        chunks = []
        for text, bold in line:
            for ch in text:
                if ch == '（':
                    depth += 1
                color = design.C['muted'] if depth else design.C['text']
                if chunks and chunks[-1][1:] == [bold, color]:
                    chunks[-1][0] += ch
                else:
                    chunks.append([ch, bold, color])
                if ch == '）':
                    depth -= 1
        result.append(chunks)
    assert depth == 0
    return result


def fill_box(shape, paragraphs, y, size, gap):
    width = shape.width / 914400
    blocks = [colored_lines(t, size, width) for t in paragraphs]
    used = sum(len(b)*size/72*1.22 for b in blocks) + gap*(len(blocks)-1)
    shape.top = Inches(y)
    shape.height = Inches(used+.02)
    tf = shape.text_frame
    tf.clear()
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.word_wrap = False
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    first = True
    for block_index, lines in enumerate(blocks):
        for line_index, chunks in enumerate(lines):
            p = tf.paragraphs[0] if first else tf.add_paragraph()
            first = False
            p.line_spacing = Pt(size*1.22)
            p.space_before = Pt(0)
            p.space_after = Pt(gap*72 if line_index == len(lines)-1 and block_index < len(blocks)-1 else 0)
            for text, bold, color in chunks:
                run = p.add_run()
                run.text = text
                run.font.name = design.FONT
                run.font.size = Pt(size)
                run.font.bold = bold
                run.font.color.rgb = design.rgb(color)
                ea = OxmlElement('a:ea')
                ea.set('typeface', design.EA_FONT)
                run._r.get_or_add_rPr().append(ea)
    return blocks, used


def draw_blocks(canvas, blocks, x, y, size, gap):
    yy = y
    for lines in blocks:
        for chunks in lines:
            px = x * design.SCALE
            baseline = (yy + size/72*.88) * design.SCALE
            for text, bold, color in chunks:
                for part, east_asian in design.language_runs(text):
                    font = design.face(size, bold, east_asian)
                    canvas.draw.text((px, baseline), part, font=font, fill=color, anchor='ls')
                    px += font.getlength(part)
            yy += size/72*1.22
        yy += gap


def main(preview_only=False):
    ppt = ROOT / 'MolHands.pptx'
    original = ppt.read_bytes()
    source_hash = sha256(original).hexdigest()
    prs = Presentation(BytesIO(original))
    original_parts = {id(p): str(p.partname).lstrip('/') for p in prs.part.package.iter_parts()}
    slide = next(s for s in prs.slides if s._element.cSld.get('name') == 'MolHands:motivation-intro')
    shapes = {s.shape_id:s for s in slide.shapes}
    before = {s.shape_id:etree.tostring(s._element) for s in slide.shapes}
    definition = json.loads((RUN/'route_b_categories.json').read_text())
    paragraphs = definition['paragraphs']
    size = definition['font_pt']
    blocks19, used19 = fill_box(shapes[19], paragraphs[:2], 3.82, size, .08)
    y20 = 3.82 + used19 + .12
    blocks20, used20 = fill_box(shapes[20], paragraphs[2:], y20, size, .08)
    assert y20+used20+.02 < shapes[21].top/914400-.08
    assert all(etree.tostring(s._element) == before[s.shape_id] for s in slide.shapes if s.shape_id not in (19,20))

    # Preview the current slide's surviving objects; do not reconstruct old content.
    temp = Presentation()
    temp.slide_width, temp.slide_height = prs.slide_width, prs.slide_height
    canvas = design.Canvas(temp,4,len(prs.slides))
    for sh in slide.shapes:
        x,y,w,h = [v/914400 for v in (sh.left,sh.top,sh.width,sh.height)]
        if sh.shape_id in (19,20):
            draw_blocks(canvas, blocks19 if sh.shape_id==19 else blocks20, x,y,size,.08)
        elif sh.has_text_frame:
            sizes = [r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.font.size]
            font_size = sizes[0] if sizes else 13
            colors = [str(r.font.color.rgb) for p in sh.text_frame.paragraphs for r in p.runs if r.font.color.type==1]
            color = '#'+colors[0] if colors else design.C['text']
            canvas.text(styled_text(sh),x,y,w,h,size=font_size,color=color,line_height=1.22)
        else:
            canvas.line(x,y,x+w,y+h)
    assert not canvas.issues, canvas.issues
    out = RUN/'route-b-categories'
    out.mkdir(exist_ok=True)
    canvas.image.save(out/'motivation.png')

    part_name = original_parts[id(slide.part)]
    changed_xml = etree.tostring(slide._element,encoding='UTF-8',xml_declaration=True,standalone=True)
    buf = BytesIO()
    with ZipFile(BytesIO(original)) as source:
        with ZipFile(buf,'w',ZIP_DEFLATED) as target:
            for entry in source.infolist():
                target.writestr(deepcopy(entry),changed_xml if entry.filename==part_name else source.read(entry.filename))
        with ZipFile(BytesIO(buf.getvalue())) as check:
            assert check.testzip() is None
            differences = [n for n in source.namelist() if source.read(n)!=check.read(n)]
            assert differences == [part_name]
    result = buf.getvalue()
    checked = Presentation(BytesIO(result))
    checked_slide = next(s for s in checked.slides if s.slide_id==slide.slide_id)
    assert [s.shape_id for s in checked_slide.shapes] == list(before)
    gray_runs = [r for s in checked_slide.shapes if s.shape_id in (19,20)
                 for p in s.text_frame.paragraphs for r in p.runs
                 if r.font.color.type==1 and str(r.font.color.rgb)=='617181']
    assert len(gray_runs)>5
    assert len(checked.slides)==len(prs.slides)
    if not preview_only:
        backup = RUN/'user-edit-baseline'/f'before_route_b_categories_{source_hash[:12]}.zip'
        if not backup.exists():
            with ZipFile(backup,'w',ZIP_DEFLATED) as z:
                z.writestr('MolHands.pptx',original)
        assert sha256(ppt.read_bytes()).hexdigest()==source_hash,'PPT changed externally.'
        ppt.write_bytes(result)
    validation = {'preview_only':preview_only,'source_sha256':source_hash,
                  'output_sha256':sha256(result).hexdigest(),'slides':len(prs.slides),
                  'changed_package_entries':differences,'changed_shapes':[19,20],
                  'all_other_shapes_and_package_entries_byte_identical':True,
                  'shape_ids_preserved':True,'gray_explanation_runs':len(gray_runs),
                  'deleted_objects_restored':0,'layout_warnings':canvas.issues,
                  'body_bottom':round(y20+used20,3)}
    (out/'validation.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(validation,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--preview-only',action='store_true')
    main(parser.parse_args().preview_only)
