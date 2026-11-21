#!/usr/bin/env python3
"""Delete only the standalone direct-3D route and close the resulting table gap."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from pptx import Presentation
from pptx.util import Pt
from pptx.dml.color import RGBColor
from refresh_related_methods_20261115 import serialize

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'MolHands.pptx'
RUN=ROOT/'runs/delete-direct3d-row-20261117';RUN.mkdir(exist_ok=True)
original=OUT.read_bytes();digest=sha256(original).hexdigest();prs=Presentation(BytesIO(original))
matches=[(i,s,sh) for i,s in enumerate(prs.slides) for sh in s.shapes
         if sh.has_text_frame and sh.text=='LLM直接三维改造']
assert len(matches)==1
ix,slide,label=matches[0]
backgrounds=[sh for sh in slide.shapes if sh.width>Pt(800) and sh.height>Pt(20)
             and sh.top<=label.top<sh.top+sh.height]
assert len(backgrounds)==1
background=backgrounds[0];top=background.top;delta=background.height;bottom=top+delta
removed=[sh for sh in slide.shapes if top<=sh.top<bottom]
assert len(removed)==7,len(removed)
removed_text=[sh.text for sh in removed if sh.has_text_frame and sh.text]
old_text=Counter(sh.text for sh in slide.shapes if sh.has_text_frame and sh.text)
for sh in removed:sh._element.getparent().remove(sh._element)
for sh in slide.shapes:
    if sh.top>=bottom:sh.top-=delta
# Preserve alternating shading after the deletion; change no text or typography.
row_backgrounds=sorted([sh for sh in slide.shapes if sh.width>Pt(800) and sh.height>Pt(35)
                        and (not sh.has_text_frame or not sh.text)],key=lambda sh:sh.top)
assert len(row_backgrounds)==4
for n,sh in enumerate(row_backgrounds):
    sh.fill.solid();sh.fill.fore_color.rgb=RGBColor.from_string('F3F6F8' if n%2==0 else 'FFFFFF')
assert Counter(sh.text for sh in slide.shapes if sh.has_text_frame and sh.text)==old_text-Counter(removed_text)
part=str(slide.part.partname).lstrip('/')
backup=RUN/f'before_{digest[:12]}.zip'
with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,original)
assert OUT.read_bytes()==original
buffer=BytesIO()
with ZipFile(BytesIO(original)) as a,ZipFile(buffer,'w') as b:
    for info in a.infolist():b.writestr(info,serialize(slide._element) if info.filename==part else a.read(info.filename))
updated=buffer.getvalue()
with ZipFile(BytesIO(original)) as a,ZipFile(BytesIO(updated)) as b:
    assert a.namelist()==b.namelist()
    changed=[n for n in a.namelist() if a.read(n)!=b.read(n)]
    assert changed==[part]
check=Presentation(BytesIO(updated));assert len(check.slides)==len(prs.slides)
assert [s.slide_id for s in check.slides]==[s.slide_id for s in prs.slides]
OUT.write_bytes(updated)
report={'source_sha256':digest,'sha256_after':sha256(updated).hexdigest(),'slide_index':ix+1,
        'slide_count':len(prs.slides),'changed_parts':changed,'removed_text':removed_text,
        'remaining_visible_text_preserved':True,'other_pages_and_all_notes_preserved_bytewise':True,
        'moved_lower_rows_up_pt':delta/12700}
(RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(report,ensure_ascii=False))
