#!/usr/bin/env python3
"""Add two requested pages to the actual edited PPT, never rebuild old content."""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED

from pptx import Presentation
from pptx.enum.action import PP_ACTION
from pptx.util import Inches, Pt

import build_research_deck as design

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/research-deck-20261114'
PPT = ROOT / 'MolHands.pptx'


def replace_label(shape, value):
    """Change a navigation label while retaining its font and paragraph style."""
    frame = shape.text_frame
    paragraph = frame.paragraphs[0]
    run = paragraph.runs[0] if paragraph.runs else paragraph.add_run()
    run.text = value
    for other in list(paragraph.runs)[1:]:
        paragraph._p.remove(other._r)
    for other in list(frame.paragraphs)[1:]:
        frame._txBody.remove(other._p)


def text_records(slides):
    return {(sl.slide_id, sh.shape_id): sh.text for sl in slides for sh in sl.shapes if sh.has_text_frame}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview-only', action='store_true')
    args = parser.parse_args()
    original_bytes = PPT.read_bytes()
    original_hash = hashlib.sha256(original_bytes).hexdigest()
    prs = Presentation(PPT)
    old_slides = list(prs.slides)
    if any(s._element.cSld.get('name') == 'MolHands:motivation-intro' for s in old_slides):
        raise SystemExit('Requested additions already exist; refusing to duplicate pages.')
    assert len(old_slides) == 20, 'Inspect the edited baseline before applying this one-time update.'
    before = text_records(old_slides)
    shape_ids = {sl.slide_id: {sh.shape_id for sh in sl.shapes} for sl in old_slides}
    changed_labels = set()
    layout_changes = []

    # The two dividers were deliberately simplified by the user. Reposition
    # only their surviving objects; do not re-create any deleted labels.
    for old_index in (2, 9):
        slide = old_slides[old_index]
        heading = next(sh for sh in slide.shapes if sh.has_text_frame and sh.text.strip()
                       and abs(sh.top / 914400 - .65) < .12)
        heading.left = Inches(.80); heading.top = Inches(3.00)
        heading.width = Inches(7.50); heading.height = Inches(1.12)
        heading.text_frame.word_wrap = True
        eyebrow = next(sh for sh in slide.shapes if sh.has_text_frame and sh.text.strip().startswith('CHAPTER'))
        eyebrow.left = Inches(.82); eyebrow.top = Inches(2.45)
        eyebrow.width = Inches(2.8); eyebrow.height = Inches(.30)
        for paragraph in eyebrow.text_frame.paragraphs:
            paragraph.line_spacing = Pt(14.4)
            for run in paragraph.runs:
                run.font.size = Pt(11.5)
                run.font.color.rgb = design.rgb(design.C['teal'])
        for shape in slide.shapes:
            if shape.left >= Inches(8.5) and Inches(1.5) <= shape.top < Inches(6):
                shape.top += Inches(.30)
        layout_changes.append({'old_page': old_index + 1, 'change': 'Repositioned existing divider title and navigator; restored no deleted objects.'})

    # The user removed the subtitle on the related-work page. Close that
    # spacing gap without changing or adding any scientific text.
    related = old_slides[3]
    for shape in related.shapes:
        if shape.top >= Inches(1.60) and shape.top + shape.height <= Inches(6.60):
            shape.top -= Inches(.18)
    layout_changes.append({'old_page': 4, 'change': 'Closed the gap left by the deleted subtitle.'})

    additions = json.loads((RUN / 'chapter1_additions.json').read_text())
    previews = RUN / 'additions'
    previews.mkdir(exist_ok=True)
    canvases = []
    total = len(old_slides) + len(additions['slides'])
    for offset, definition in enumerate(additions['slides']):
        index = 4 + offset
        canvas = design.render_slide(prs, definition, index, total, additions['date'],
                                     {'sections': [], 'pages': {}, 'by_id': {}})
        canvas.slide._element.cSld.set('name', 'MolHands:' + definition['id'])
        slide_id_element = prs.slides._sldIdLst[-1]
        prs.slides._sldIdLst.remove(slide_id_element)
        prs.slides._sldIdLst.insert(index - 1, slide_id_element)
        canvas.image.save(previews / (definition['id'] + '.png'))
        canvases.append(canvas)

    pages = {sl.slide_id: i for i, sl in enumerate(prs.slides, 1)}
    chapter_starts = [old_slides[i].slide_id for i in (2, 9, 13, 16)]
    reference_id = old_slides[19].slide_id
    starts = [pages[sid] for sid in chapter_starts]
    ends = [starts[1] - 1, starts[2] - 1, starts[3] - 1, pages[reference_id] - 1]
    ranges = dict(zip(chapter_starts, zip(starts, ends)))
    for slide in old_slides:
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            old = shape.text.strip()
            new = None
            if re.fullmatch(r'\d{2}\s*/\s*\d{2}', old) and shape.top < Inches(.6):
                new = f'{pages[slide.slide_id]:02d} / {total:02d}'
            elif shape.click_action.action == PP_ACTION.NAMED_SLIDE:
                target = shape.click_action.target_slide
                if target is not None and re.fullmatch(r'\d{2}', old):
                    new = f'{pages[target.slide_id]:02d}'
                elif target is not None and re.fullmatch(r'\d{2}[–-]\d{2}', old):
                    start, end = ranges[target.slide_id]
                    new = f'{start:02d}–{end:02d}'
            if slide is old_slides[1] and old.startswith('相关工作；原论文四幅图表'):
                new = 'Motivation；Research Gap；相关工作与原论文实验证据。'
            if slide is old_slides[1] and old.startswith('点击章节标题或页码可跳转'):
                new = '点击章节标题或页码可跳转。'
            if new is not None and new != shape.text:
                replace_label(shape, new)
                changed_labels.add((slide.slide_id, shape.shape_id))

    # Retained old objects and all non-navigation text must be identical.
    after = text_records(old_slides)
    assert before.keys() == after.keys()
    assert all(before[key] == after[key] for key in before if key not in changed_labels)
    assert all(shape_ids[sl.slide_id] == {sh.shape_id for sh in sl.shapes} for sl in old_slides)
    issues = [f'New page {i + 4}: {issue}' for i, c in enumerate(canvases) for issue in c.issues]
    assert not issues, issues
    out_of_bounds = []
    for n, slide in enumerate(prs.slides, 1):
        for shape in slide.shapes:
            if min(shape.left, shape.top) < 0 or shape.left + shape.width > prs.slide_width + 100 or shape.top + shape.height > prs.slide_height + 100:
                out_of_bounds.append({'page': n, 'shape': shape.shape_id})
    assert not out_of_bounds, out_of_bounds
    design.clean_template_attributes(prs)
    if not args.preview_only:
        assert hashlib.sha256(PPT.read_bytes()).hexdigest() == original_hash, 'Document changed externally; use the newest edited version.'
        with ZipFile(RUN / 'user-edit-baseline/before_additions.zip', 'w', ZIP_DEFLATED) as archive:
            archive.writestr('MolHands.pptx', original_bytes)
        prs.save(PPT)
    validation = {
        'pptx': str(PPT), 'preview_only': args.preview_only,
        'edited_baseline_sha256': original_hash, 'existing_slides': len(old_slides),
        'final_slides': len(prs.slides), 'new_pages': [4, 5],
        'existing_shape_ids_preserved': True,
        'existing_non_navigation_text_preserved': True,
        'deleted_objects_restored': 0, 'navigation_labels_updated': len(changed_labels),
        'layout_changes': layout_changes, 'layout_warnings': issues, 'out_of_bounds': out_of_bounds,
        'first_chapter_range': list(ranges[chapter_starts[0]]),
    }
    (RUN / 'incremental_validation.json').write_text(json.dumps(validation, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(validation, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
