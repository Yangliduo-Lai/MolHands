#!/usr/bin/env python3
"""Insert one LLM design-roles slide into the user's actual deck, preserving edits.

Preview mode renders and validates an in-memory round trip without writing a
PPTX. The raw input is backed up in a ZIP; only an explicit non-preview run
replaces the unique root presentation.
"""
import argparse
from copy import deepcopy
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
from pptx import Presentation
from pptx.enum.action import PP_ACTION
from pptx.util import Inches

import build_research_deck as design

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/research-deck-20261114'
MARKER = 'MolHands:llm-design-roles'
ANCHOR = 'MolHands:motivation-intro'
CHAPTER_IDS = (258, 265, 269, 272)
APPENDIX_ID = 275


def sha(data):
    return hashlib.sha256(data).hexdigest()


def navigation_labels(slides):
    """Whitelist existing numeric labels only; never create a deleted label."""
    labels = {}
    for slide in slides:
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            value = shape.text.strip()
            key = (slide.slide_id, shape.shape_id)
            if re.fullmatch(r'\d{2}\s*/\s*\d{2}', value) and shape.top < Inches(.6):
                labels[key] = ('page', slide.slide_id)
            elif shape.click_action.action == PP_ACTION.NAMED_SLIDE:
                target = shape.click_action.target_slide
                if target is not None and re.fullmatch(r'\d{2}', value):
                    labels[key] = ('jump', target.slide_id)
                elif target is not None and re.fullmatch(r'\d{2}[–-]\d{2}', value):
                    labels[key] = ('range', target.slide_id)
    return labels


def replace_number(shape, text):
    # Keep every paragraph, run and style node in the user's file. Only text
    # payloads may change, even if PowerPoint has split a label into runs.
    nodes = shape._element.xpath('.//a:t')
    if not nodes:
        raise ValueError(f'Numeric label has no text nodes: {shape.shape_id}')
    nodes[0].text = text
    for node in nodes[1:]:
        node.text = ''


def slide_snapshot(slide, allowed):
    element = deepcopy(slide._element)
    for shape in element.spTree:
        props = shape.xpath('.//p:cNvPr')
        if props and (slide.slide_id, int(props[0].get('id'))) in allowed:
            for node in shape.xpath('.//a:t'):
                node.text = '__NAVIGATION_TEXT__'
    return etree.tostring(element, method='c14n')


def links_snapshot(slides):
    result = {}
    for slide in slides:
        for shape in slide.shapes:
            if shape.click_action.action == PP_ACTION.NAMED_SLIDE:
                target = shape.click_action.target_slide
                result[(slide.slide_id, shape.shape_id)] = target.slide_id if target else None
    return result


def images_snapshot(prs):
    return {str(part.partname): sha(part.blob) for part in prs.part.package.iter_parts()
            if part.content_type.startswith('image/')}


def notes_snapshot(prs):
    return {str(part.partname): etree.tostring(part._element, method='c14n')
            for part in prs.part.package.iter_parts()
            if str(part.partname).startswith('/ppt/notesSlides/notesSlide')
            and hasattr(part, '_element')}


def build(preview_only=False):
    raise RuntimeError('The user rejected this standalone page. Keep Route B inside the current Motivation slide and preserve user deletions; do not recreate this page.')
    source = ROOT / 'MolHands.pptx'
    definition_path = RUN / 'llm_design_roles.json'
    original = source.read_bytes()
    original_hash = sha(original)
    prs = Presentation(BytesIO(original))
    old_slides = list(prs.slides)
    if any(sl._element.cSld.get('name') == MARKER for sl in old_slides):
        raise ValueError('LLM design-roles slide already exists; refusing duplicate insertion.')
    anchors = [i for i, sl in enumerate(old_slides) if sl._element.cSld.get('name') == ANCHOR]
    if len(anchors) != 1:
        raise ValueError(f'Expected one Motivation marker; found {len(anchors)}.')
    ids = [sl.slide_id for sl in old_slides]
    if not set((*CHAPTER_IDS, APPENDIX_ID)).issubset(ids):
        raise ValueError('Known chapter slide IDs changed; inspect current navigation before editing.')
    labels = navigation_labels(old_slides)
    before = {sl.slide_id: slide_snapshot(sl, labels) for sl in old_slides}
    before_links = links_snapshot(old_slides)
    before_images = images_snapshot(prs)
    before_notes = notes_snapshot(prs)

    definition = json.loads(definition_path.read_text(encoding='utf-8'))
    if definition.get('id') != 'llm-design-roles':
        raise ValueError('Unexpected slide definition ID.')
    total = len(old_slides) + 1
    index = anchors[0] + 2
    canvas = design.render_slide(prs, definition, index, total, definition['date'],
                                 {'sections': [], 'pages': {}, 'by_id': {}})
    canvas.slide._element.cSld.set('name', MARKER)
    appended = prs.slides._sldIdLst[-1]
    prs.slides._sldIdLst.remove(appended)
    prs.slides._sldIdLst.insert(index - 1, appended)
    if canvas.pending_links:
        raise ValueError('New slide contains unresolved navigation links.')
    if canvas.issues:
        raise ValueError(f'New slide layout overflow: {canvas.issues}')
    out_of_bounds = [{'shape': sh.shape_id, 'name': sh.name} for sh in canvas.slide.shapes
                     if min(sh.left, sh.top) < 0 or sh.left + sh.width > prs.slide_width + 100
                     or sh.top + sh.height > prs.slide_height + 100]
    if out_of_bounds:
        raise ValueError(f'New slide shapes exceed canvas: {out_of_bounds}')

    pages = {sl.slide_id: i for i, sl in enumerate(prs.slides, 1)}
    starts = [pages[sid] for sid in CHAPTER_IDS]
    ends = [*starts[1:], pages[APPENDIX_ID]]
    ranges = {sid: (start, stop - 1) for sid, start, stop in zip(CHAPTER_IDS, starts, ends)}
    changes = []
    expected = {}
    for slide in old_slides:
        for shape in slide.shapes:
            key = (slide.slide_id, shape.shape_id)
            if key not in labels:
                continue
            kind, target = labels[key]
            if kind == 'page':
                text = f'{pages[target]:02d} / {total:02d}'
            elif kind == 'jump':
                text = f'{pages[target]:02d}'
            else:
                start, end = ranges[target]
                text = f'{start:02d}–{end:02d}'
            expected[key] = text
            if shape.text != text:
                changes.append({'slide_id': slide.slide_id, 'shape_id': shape.shape_id,
                                'old': shape.text, 'new': text, 'kind': kind})
                replace_number(shape, text)

    # Validate the saved representation, not only the live Python objects.
    buffer = BytesIO()
    prs.save(buffer)
    saved_bytes = buffer.getvalue()
    check = Presentation(BytesIO(saved_bytes))
    old_after = [sl for sl in check.slides if sl.slide_id in before]
    if [sl.slide_id for sl in old_after] != ids:
        raise ValueError('An existing slide was deleted, duplicated or reordered.')
    for slide in old_after:
        if slide_snapshot(slide, labels) != before[slide.slide_id]:
            raise ValueError(f'Existing slide content/style/geometry changed: {slide.slide_id}')
        for shape in slide.shapes:
            key = (slide.slide_id, shape.shape_id)
            if key in expected and shape.text != expected[key]:
                raise ValueError(f'Navigation label mismatch: {key}')
    if links_snapshot(old_after) != before_links:
        raise ValueError('An existing internal link target changed.')
    after_images = images_snapshot(check)
    if any(after_images.get(name) != value for name, value in before_images.items()):
        raise ValueError('An existing embedded image changed.')
    after_notes = notes_snapshot(check)
    if any(after_notes.get(name) != value for name, value in before_notes.items()):
        raise ValueError('An existing speaker note changed.')
    if len(check.slides) != total or check.slides[index - 1]._element.cSld.get('name') != MARKER:
        raise ValueError('Inserted slide position is incorrect.')

    output = RUN / 'llm-roles-addition'
    output.mkdir(parents=True, exist_ok=True)
    preview_path = output / 'llm-design-roles.png'
    canvas.image.save(preview_path)
    (output / 'llm-design-roles.layout.json').write_text(
        json.dumps(canvas.layout, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    backups = RUN / 'user-edit-baseline'
    backups.mkdir(parents=True, exist_ok=True)
    backup = backups / f'before_llm_roles_{original_hash[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup, 'x', ZIP_DEFLATED) as archive:
            archive.writestr('MolHands.pptx', original)
    with ZipFile(backup) as archive:
        if sha(archive.read('MolHands.pptx')) != original_hash:
            raise ValueError('Original archive backup failed checksum verification.')
    if sha(source.read_bytes()) != original_hash:
        raise ValueError('Presentation changed externally; rerun from the latest user edits.')
    if not preview_only:
        source.write_bytes(saved_bytes)
    validation = {
        'presentation': str(source), 'preview_only': preview_only,
        'source_sha256': original_hash, 'definition_sha256': sha(definition_path.read_bytes()),
        'output_sha256': None if preview_only else sha(saved_bytes),
        'existing_slides': len(old_slides), 'final_slides': total,
        'new_page': index, 'new_slide_id': check.slides[index - 1].slide_id,
        'existing_slide_ids_order_preserved': True,
        'existing_shape_ids_geometry_style_and_non_navigation_text_preserved': True,
        'existing_notes_preserved': True,
        'existing_image_hashes_preserved': True, 'existing_image_count': len(before_images),
        'existing_link_targets_preserved': True, 'existing_link_count': len(before_links),
        'navigation_labels_updated': len(changes), 'navigation_changes': changes,
        'chapter_ranges': {str(k): list(v) for k, v in ranges.items()},
        'layout_warnings': canvas.issues, 'out_of_bounds': out_of_bounds,
        'backup_zip': str(backup), 'preview': str(preview_path),
        'presentation_unchanged': sha(source.read_bytes()) == original_hash,
    }
    (output / 'validation.json').write_text(json.dumps(validation, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(validation, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preview-only', action='store_true')
    args = parser.parse_args()
    build(preview_only=args.preview_only)
