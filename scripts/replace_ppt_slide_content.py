#!/usr/bin/env python3
"""Replace one requested slide while preserving every other PPT package entry."""
import argparse
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn

import build_research_deck as design

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/research-deck-20261114'


def xml_bytes(element):
    return etree.tostring(element, encoding='UTF-8', xml_declaration=True, standalone=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('definition', type=Path)
    parser.add_argument('--preview-only', action='store_true')
    args = parser.parse_args()
    definition = json.loads(args.definition.read_text())
    ppt = ROOT / 'MolHands.pptx'
    original = ppt.read_bytes()
    old_hash = sha256(original).hexdigest()
    prs = Presentation(BytesIO(original))
    # Accessing python-pptx's slides property renumbers in-memory part names
    # after insertion/reordering. Keep the original ZIP locations first.
    original_partnames = {id(p): str(p.partname).lstrip('/')
                          for p in prs.part.package.iter_parts()}
    marker = 'MolHands:' + definition['id']
    matches = [(i, s) for i, s in enumerate(prs.slides, 1)
               if s._element.cSld.get('name') == marker]
    assert len(matches) == 1, 'Inspect the current PPT before choosing the requested slide.'
    page, target = matches[0]
    generated = Presentation()
    generated.slide_width = prs.slide_width
    generated.slide_height = prs.slide_height
    canvas = design.render_slide(generated, definition, page, len(prs.slides),
                                 definition.get('date', '2026-11-14'),
                                 {'sections': [], 'pages': {}, 'by_id': {}})
    assert not canvas.issues, canvas.issues
    assert not canvas.pending_links
    assert not canvas.slide._element.xpath('//@r:embed | //@r:link | //a:hlinkClick')
    preview = RUN / 'additions' / (definition['id'] + '.png')
    preview.parent.mkdir(exist_ok=True)
    canvas.image.save(preview)
    preview.with_suffix('.layout.json').write_text(json.dumps(canvas.layout, ensure_ascii=False, indent=2)+'\n')

    slide_root = deepcopy(target._element)
    c_sld = slide_root.find(qn('p:cSld'))
    c_sld.replace(c_sld.find(qn('p:spTree')), deepcopy(canvas.slide._element.cSld.spTree))
    # Only the notes body of this requested slide changes; its other notes
    # placeholders, relationships, slide ID, and incoming links stay intact.
    notes_root = deepcopy(target.notes_slide._element)
    body = next(s for s in notes_root.iter(qn('p:sp'))
                if any(n.get('type') == 'body' for n in s.iter(qn('p:ph'))))
    body.replace(body.find(qn('p:txBody')), deepcopy(canvas.slide.notes_slide.notes_text_frame._txBody))
    replacements = {original_partnames[id(target.part)]: xml_bytes(slide_root),
                    original_partnames[id(target.notes_slide.part)]: xml_bytes(notes_root)}
    with ZipFile(BytesIO(original)) as source:
        buffer = BytesIO()
        with ZipFile(buffer, 'w', ZIP_DEFLATED) as output:
            for entry in source.infolist():
                output.writestr(deepcopy(entry), replacements.get(entry.filename, source.read(entry.filename)))
        result = buffer.getvalue()
        with ZipFile(BytesIO(result)) as check:
            assert check.testzip() is None
            assert source.namelist() == check.namelist()
            differences = [name for name in source.namelist() if source.read(name) != check.read(name)]
            assert set(differences).issubset(replacements)
    check_prs = Presentation(BytesIO(result))
    assert [s.slide_id for s in check_prs.slides] == [s.slide_id for s in prs.slides]
    for i, (old, new) in enumerate(zip(prs.slides, check_prs.slides), 1):
        if i != page:
            assert old._element.xml == new._element.xml, f'Unexpected slide XML change on page {i}'
    oob = [s.shape_id for s in check_prs.slides[page-1].shapes
           if min(s.left, s.top) < 0 or s.left+s.width > prs.slide_width+100
           or s.top+s.height > prs.slide_height+100]
    assert not oob
    if not args.preview_only:
        assert sha256(ppt.read_bytes()).hexdigest() == old_hash, 'PPT changed; inspect latest edits.'
        backup = RUN / 'user-edit-baseline' / (definition['id'] + '-' + old_hash[:12] + '.zip')
        if not backup.exists():
            with ZipFile(backup, 'w', ZIP_DEFLATED) as archive:
                archive.writestr('MolHands.pptx', original)
        ppt.write_bytes(result)
    validation = {'pptx': str(ppt), 'preview_only': args.preview_only,
                  'before_sha256': old_hash, 'after_sha256': sha256(result).hexdigest(),
                  'slides': len(prs.slides), 'updated_page': page,
                  'updated_id': definition['id'], 'changed_package_entries': differences,
                  'all_other_entries_byte_identical': True,
                  'all_slide_ids_unchanged': True, 'layout_warnings': canvas.issues,
                  'out_of_bounds': oob}
    if not args.preview_only:
        (RUN / (definition['id']+'-validation.json')).write_text(json.dumps(validation, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(validation, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
