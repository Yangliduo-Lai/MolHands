#!/usr/bin/env python3
"""Keep the user's latest edits; remove the unwanted detail page and fit Route B in place."""
import argparse
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

import build_research_deck as design
from add_ppt_capability_slide import navigation_labels, replace_number, slide_snapshot, links_snapshot

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/research-deck-20261114'
B_PARAGRAPHS = [
    ('MolecureAI：', 'LLM 根据已知分子与反馈提出 SMILES；工具完成构象、对接和性质评价，形成闭环。'),
    ('ToolMol：', 'LLM 决定添加、替换或连接基团；RDKit 执行图编辑，遗传算法组织多目标搜索。'),
    ('CIDD：', '专用模型先给三维候选；LLM 结合化学知识与相互作用分析，提出侧链修改或骨架替换。'),
    ('El Agente Estructural：', '多模态 LLM 看 PyMOL 图像并决定三维操作，几何工具执行；主要是通用分子案例。'),
]
FIT_PARAGRAPH = [('3D-Fit：', '无工具评测中，LLM 直接输出分子图和坐标，能遵循部分空间条件；原始几何与口袋适配仍落后强专用模型。')]


def format_box(shape, box, size):
    shape.left, shape.top, shape.width, shape.height = [Inches(x) for x in box]
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for p in tf.paragraphs:
        p.space_before = p.space_after = Pt(0)
        p.line_spacing = Pt(size * 1.22)
        p.font.size = Pt(size)
        for run in p.runs:
            run.font.size = Pt(size)


def fill_rich(shape, paragraphs, size=13):
    tf = shape.text_frame
    tf.clear()
    for i, (lead, body) in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.line_spacing = Pt(size * 1.22)
        p.space_after = Pt(2.16) if i < len(paragraphs) - 1 else Pt(0)
        for text, bold in ((lead, True), (body, False)):
            run = p.add_run()
            run.text = text
            run.font.name = design.FONT
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = design.rgb(design.C['text'])
            ea = OxmlElement('a:ea')
            ea.set('typeface', design.EA_FONT)
            run._r.get_or_add_rPr().append(ea)


def styled_text(shape):
    paragraphs = []
    for p in shape.text_frame.paragraphs:
        segments = []
        for r in p.runs:
            bold = bool(r.font.bold if r.font.bold is not None else p.font.bold)
            if segments and segments[-1][1] == bold:
                segments[-1][0] += r.text
            else:
                segments.append([r.text, bold])
        paragraphs.append(''.join('**' + t + '**' if b else t for t, b in segments))
    return '\n'.join(paragraphs)


def main(preview_only):
    ppt = ROOT / 'MolHands.pptx'
    original = ppt.read_bytes()
    source_hash = sha256(original).hexdigest()
    prs = Presentation(BytesIO(original))
    old = list(prs.slides)
    target = next(sl for sl in old if sl._element.cSld.get('name') == 'MolHands:motivation-intro')
    extra = [sl for sl in old if sl._element.cSld.get('name') == 'MolHands:llm-design-roles']
    assert len(extra) == 1, 'Inspect the latest file before removing the unwanted standalone page.'
    removed = extra[0]
    removed_id = removed.slide_id
    kept = [sl for sl in old if sl is not removed]
    labels = navigation_labels(kept)
    links_before = links_snapshot(kept)
    assert removed.slide_id not in links_before.values(), 'An incoming link requires explicit repair.'
    before_other = {sl.slide_id: slide_snapshot(sl, labels) for sl in kept if sl is not target}
    texts_before = {sh.shape_id: sh.text for sh in target.shapes if sh.has_text_frame}
    ids_before = [sh.shape_id for sh in target.shapes]
    notes_before = {sl.slide_id: sl.notes_slide._element.xml for sl in kept}
    shape = {sh.shape_id: sh for sh in target.shapes}

    # Only layout changes to existing user text; no deleted objects are rebuilt.
    layout = {
        7: ((.45, 1.35, 12.43, .46), 13),
        8: ((.45, 1.94, 12.43, .30), 14.5),
        10: ((.45, 2.39, 12.43, .23), 12.5),
        11: ((.45, 2.64, 12.43, .23), 12.5),
        12: ((.45, 2.89, 12.43, .23), 12.5),
        13: ((.45, 3.32, 6.008, .30), 14.5),
        15: ((.45, 3.82, 6.008, .70), 13),
        16: ((.45, 4.65, 6.008, .70), 13),
        17: ((6.872, 3.32, 6.008, .30), 14.5),
        19: ((6.872, 3.82, 6.008, 1.90), 13),
        20: ((6.872, 5.83, 6.008, .47), 13),
        21: ((.45, 6.48, 12.43, .46), 12.5),
    }
    assert set(layout).issubset(shape)
    for sid, (box, size) in layout.items():
        format_box(shape[sid], box, size)
    for sid, y in ((9, 2.30), (14, 3.70), (18, 3.70)):
        shape[sid].top = Inches(y)
    fill_rich(shape[19], B_PARAGRAPHS)
    fill_rich(shape[20], FIT_PARAGRAPH)
    assert [sh.shape_id for sh in target.shapes] == ids_before
    assert all(shape[sid].text == text for sid, text in texts_before.items() if sid not in (19, 20))

    # Remove only the page that the user rejected.
    sid_element = next(s for s in prs.slides._sldIdLst if s.id == removed.slide_id)
    prs.part.drop_rel(sid_element.rId)
    prs.slides._sldIdLst.remove(sid_element)
    pages = {sl.slide_id: i for i, sl in enumerate(prs.slides, 1)}
    chapter_ids = [258, 265, 269, 272]
    starts = [pages[sid] for sid in chapter_ids]
    stops = [*starts[1:], pages[275]]
    ranges = {sid: (start, stop-1) for sid, start, stop in zip(chapter_ids, starts, stops)}
    numeric_changes = []
    for slide in kept:
        for sh in slide.shapes:
            key = (slide.slide_id, sh.shape_id)
            if key not in labels:
                continue
            kind, dest = labels[key]
            text = f'{pages[dest]:02d} / {len(kept):02d}' if kind == 'page' else f'{pages[dest]:02d}' if kind == 'jump' else f'{ranges[dest][0]:02d}–{ranges[dest][1]:02d}'
            if sh.text != text:
                numeric_changes.append({'slide_id': slide.slide_id, 'shape_id': sh.shape_id, 'before': sh.text, 'after': text})
                replace_number(sh, text)

    # Preview actual surviving shapes, rather than historical JSON content.
    demo = Presentation()
    demo.slide_width, demo.slide_height = prs.slide_width, prs.slide_height
    canvas = design.Canvas(demo, pages[target.slide_id], len(kept))
    for sh in target.shapes:
        x, y, w, h = [v/914400 for v in (sh.left, sh.top, sh.width, sh.height)]
        if sh.has_text_frame:
            sizes = [r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.font.size]
            size = sizes[0] if sizes else 13
            if sh.shape_id == 19:
                yy = y
                for lead, body in B_PARAGRAPHS:
                    text = f'**{lead}**{body}'
                    hh = len(design.wrap(text, size, w))*size/72*1.22
                    canvas.text(text, x, yy, w, hh+.01, size=size, line_height=1.22)
                    yy += hh+.03
                assert yy-.03 <= y+h+.02
            else:
                canvas.text(styled_text(sh), x, y, w, h, size=size, line_height=1.22)
        else:
            canvas.line(x, y, x+w, y+h)
    assert not canvas.issues, canvas.issues
    out = RUN / 'route-b-in-place'
    out.mkdir(exist_ok=True)
    canvas.image.save(out/'motivation.png')

    buf = BytesIO()
    prs.save(buf)
    result = buf.getvalue()
    final = Presentation(BytesIO(result))
    final_slides = list(final.slides)
    assert [sl.slide_id for sl in final_slides] == [sl.slide_id for sl in kept]
    for sl in final_slides:
        if sl.slide_id != target.slide_id:
            assert slide_snapshot(sl, labels) == before_other[sl.slide_id], sl.slide_id
        assert sl.notes_slide._element.xml == notes_before[sl.slide_id], sl.slide_id
    assert links_snapshot(final_slides) == links_before
    final_target = next(sl for sl in final_slides if sl.slide_id == target.slide_id)
    assert [sh.shape_id for sh in final_target.shapes] == ids_before
    for sh in final_target.shapes:
        if sh.has_text_frame and sh.shape_id not in (19, 20) and (target.slide_id, sh.shape_id) not in labels:
            assert sh.text == texts_before[sh.shape_id]
    assert all(min(sh.left, sh.top) >= 0 and sh.left+sh.width <= final.slide_width+100 and sh.top+sh.height <= final.slide_height+100 for sh in final_target.shapes)
    with ZipFile(BytesIO(result)) as z:
        assert z.testzip() is None
    if not preview_only:
        backup = RUN/'user-edit-baseline'/f'before_route_b_correction_{source_hash[:12]}.zip'
        if not backup.exists():
            with ZipFile(backup, 'w', ZIP_DEFLATED) as z:
                z.writestr('MolHands.pptx', original)
        assert sha256(ppt.read_bytes()).hexdigest() == source_hash, 'PPT changed externally.'
        ppt.write_bytes(result)
    validation = {'preview_only': preview_only, 'source_sha256': source_hash,
                  'output_sha256': sha256(result).hexdigest(), 'slides_before': len(old),
                  'slides_after': len(final_slides), 'removed_slide_id': removed_id,
                  'edited_slide_id': target.slide_id, 'edited_body_shapes': [19, 20],
                  'motivation_shape_ids_preserved': ids_before,
                  'all_other_motivation_text_preserved': True,
                  'all_other_pages_content_style_geometry_preserved': True,
                  'existing_notes_and_links_preserved': True,
                  'deleted_objects_restored': 0, 'layout_warnings': canvas.issues,
                  'numeric_navigation_changes': numeric_changes}
    (out/'validation.json').write_text(json.dumps(validation, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({k:v for k,v in validation.items() if k != 'numeric_navigation_changes'}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview-only', action='store_true')
    args = parser.parse_args()
    main(args.preview_only)
