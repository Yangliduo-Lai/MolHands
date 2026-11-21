#!/usr/bin/env python3
"""Undo the last row deletion, preserving any intervening edits."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED

from lxml import etree
from pptx import Presentation
from pptx.util import Pt
from refresh_related_methods_20261115 import serialize

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'MolHands.pptx'
RUN=ROOT/'runs/restore-direct3d-row-20261117';RUN.mkdir(exist_ok=True)
prior=json.loads((ROOT/'runs/delete-direct3d-row-20261117/validation.json').read_text())
with ZipFile(ROOT/f"runs/delete-direct3d-row-20261117/before_{prior['source_sha256'][:12]}.zip") as z:
    before_delete=z.read('MolHands.pptx')
old=Presentation(BytesIO(before_delete));source=old.slides[prior['slide_index']-1]
original=OUT.read_bytes();digest=sha256(original).hexdigest();prs=Presentation(BytesIO(original))
matches=[(i,s) for i,s in enumerate(prs.slides) if any(sh.has_text_frame and sh.name=='comparison-title' for sh in s.shapes)]
assert len(matches)==1
ix,slide=matches[0]
assert not any(sh.has_text_frame and sh.text=='LLM直接三维改造' for sh in slide.shapes)
label=next(sh for sh in source.shapes if sh.has_text_frame and sh.text=='LLM直接三维改造')
bg=next(sh for sh in source.shapes if sh.width>Pt(800) and sh.height>Pt(20) and sh.top<=label.top<sh.top+sh.height)
top,bottom,delta=bg.top,bg.top+bg.height,bg.height
restored=[sh for sh in source.shapes if top<=sh.top<bottom]
lower_ids={sh.shape_id for sh in source.shapes if sh.top>=bottom}
source_by_id={sh.shape_id:sh for sh in source.shapes}
current_ids={sh.shape_id for sh in slide.shapes}
assert not (current_ids & {sh.shape_id for sh in restored})
texts=Counter(sh.text for sh in slide.shapes if sh.has_text_frame and sh.text)
for sh in slide.shapes:
    if sh.shape_id in lower_ids:
        sh.top+=delta
        if sh.width>Pt(800) and sh.height>Pt(35) and (not sh.has_text_frame or not sh.text):
            fill=source_by_id[sh.shape_id]._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}solidFill')
            current=sh._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}solidFill')
            assert fill is not None and current is not None
            current.getparent().replace(current,deepcopy(fill))
tree=slide.shapes._spTree
first_lower=next(sh for sh in slide.shapes if sh.shape_id in lower_ids)
position=tree.index(first_lower._element)
for offset,sh in enumerate(restored):tree.insert(position+offset,deepcopy(sh._element))
slide.__dict__.pop('shapes',None)
assert Counter(sh.text for sh in slide.shapes if sh.has_text_frame and sh.text)==texts+Counter(sh.text for sh in restored if sh.has_text_frame and sh.text)
part=str(slide.part.partname).lstrip('/')
with ZipFile(RUN/f'before_{digest[:12]}.zip','w',ZIP_DEFLATED) as z:z.writestr(OUT.name,original)
assert OUT.read_bytes()==original
stream=BytesIO()
with ZipFile(BytesIO(original)) as a,ZipFile(stream,'w') as b:
    for info in a.infolist():b.writestr(info,serialize(slide._element) if info.filename==part else a.read(info.filename))
updated=stream.getvalue()
with ZipFile(BytesIO(original)) as a,ZipFile(BytesIO(updated)) as b:
    assert a.namelist()==b.namelist()
    changed=[n for n in a.namelist() if a.read(n)!=b.read(n)]
    assert changed==[part]
check=Presentation(BytesIO(updated));assert len(check.slides)==len(prs.slides)
OUT.write_bytes(updated)
report={'source_sha256':digest,'sha256_after':sha256(updated).hexdigest(),'slide_index':ix+1,
        'slide_count':len(prs.slides),'restored_row':'LLM直接三维改造','changed_parts':changed,
        'other_pages_and_notes_preserved_bytewise':True,'remaining_text_preserved':True,
        'target_exactly_matches_before_deletion':etree.tostring(slide._element,method='c14n')==etree.tostring(source._element,method='c14n')}
(RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(report,ensure_ascii=False))
