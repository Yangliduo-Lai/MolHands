#!/usr/bin/env python3
"""Re-layout the latest spatial-capability matrix without changing its content."""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from pptx import Presentation
from pptx.util import Pt
from pptx.enum.text import MSO_AUTO_SIZE

from refresh_related_methods_20261115 import Painter, C, serialize

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'MolHands.pptx'
RUN = ROOT / 'runs/spatial-matrix-layout-20261117'
GROUPS = [('315D86','EDF2F7'),('087D82','EAF4F3'),('7357A7','F2EDF8')]


def read(slide):
    boxes=[s for s in slide.shapes if s.has_text_frame and s.text]
    table_head=next(s for s in boxes if s.text=='方法 / 设置')
    footer=next(s for s in boxes if '真实 SBDD 需要同时满足' in s.text)
    cells=sorted([s for s in boxes if table_head.top-Pt(1)<=s.top<footer.top-Pt(2)],
                 key=lambda s:(round(s.top/Pt(1),1),s.left))
    assert len(cells)==80,len(cells)
    headers=cells[:8];rows=[cells[8+i*8:16+i*8] for i in range(9)]
    assert all(s.text in {'支持','未覆盖'} for row in rows for s in row[1:])
    above=[s for s in boxes if Pt(90)<s.top<table_head.top-Pt(1)]
    legends=sorted([s for s in above if s.text not in {'支持','未覆盖'}],key=lambda s:s.left)
    statuses=sorted([s for s in above if s.text in {'支持','未覆盖'}],key=lambda s:s.left)
    assert len(legends)==3 and len(statuses)==2
    return headers,rows,legends,statuses,footer


def build(source):
    headers,rows,legends,statuses,footer=read(source)
    temp=Presentation();temp.slide_width=Pt(960);temp.slide_height=Pt(540)
    s=temp.slides.add_slide(temp.slide_layouts[6]);p=Painter(s)
    for j,sh in enumerate(list(source.shapes)[:3]):
        assert sh.has_text_frame
        x,y,w,h=[getattr(sh,k)/12700 for k in ['left','top','width','height']]
        p.text(sh.text,x,y,w,h,size=9.2,bold=j==0,
               ink='087D82' if j==0 else C['muted'],align='right' if j==2 else 'left',name=f'preserved-header-{j}')
    p.rect(35,36.7,890,.5,'CBD5DE')
    title=next(sh.text for sh in source.shapes if sh.has_text_frame and 'SBDD 的空间要求' in sh.text)
    p.text(title,35,54,890,36,size=24,bold=True,ink=C['ink'],name='spatial-requirements-title')

    # Compact classification legend on the left, two capability states on right.
    for (x,w),sh,(ink,fill) in zip([(35,97),(141,270),(420,270)],legends,GROUPS):
        p.rect(x,103,w,25,fill)
        p.rect(x+9,111,7,7,ink)
        p.text(sh.text,x+23,108,w-30,16,size=10.6,bold=True,ink=ink,name='category-'+sh.text[:12])
    for x,sh,ink in [(739,statuses[0],'19744A'),(832,statuses[1],'748293')]:
        p.rect(x,111,6,6,ink)
        p.text(sh.text,x+14,106,79,18,size=10.6,bold=sh.text=='支持',ink=ink,name='state-'+sh.text)

    widths=[190,100,100,90,110,100,110,90]
    assert sum(widths)==890
    x,y,hh=35,143,41
    for i,(sh,w) in enumerate(zip(headers,widths)):
        p.rect(x,y,w,hh,C['ink'])
        p.text(sh.text,x+8,y+6,w-16,hh-10,size=11.1,bold=True,ink='FFFFFF',
               middle=True,align='left' if i==0 else 'center',name=f'matrix-column-{i}')
        if i:p.rect(x,y+7,.4,hh-14,'3A5268')
        x+=w
    y+=hh;rh=29.5
    for i,row in enumerate(rows):
        group=0 if i<4 else 1 if i<8 else 2
        ink,fill=GROUPS[group]
        p.rect(35,y,890,rh,'FFFFFF' if i%2==0 else 'F8FAFC')
        p.rect(35,y,widths[0],rh,fill)
        p.rect(35,y,3,rh,ink)
        x=35
        for j,(cell,w) in enumerate(zip(row,widths)):
            is_supported=cell.text=='支持'
            p.text(cell.text,x+9,y+5,w-18,rh-8,size=11.5 if j==0 else 11.2,
                   bold=j==0 or is_supported,
                   ink=ink if j==0 else '19744A' if is_supported else '748293',
                   align='left' if j==0 else 'center',middle=True,name=f'matrix-row-{i}-column-{j}')
            if j:p.rect(x,y,.35,rh,'E4EAF0')
            x+=w
        p.rect(35,y+rh-.4,890,.4,'DAE3EB')
        y+=rh
    assert abs(y-449.5)<.01

    # Draw a preview, then replace only that native box with a faithful copy of
    # the user's current rich text (including all text, line breaks and emphasis).
    p.rect(35,461,890,66,'F4F7F9')
    preview=p.text(footer.text.replace('\v','\n'),46,469,868,55,size=11.2,
                   ink=C['text'],name='matrix-user-summary')
    element=deepcopy(footer._element)
    element.xpath('.//p:cNvPr')[0].set('id',str(preview.shape_id))
    element.xpath('.//p:cNvPr')[0].set('name','matrix-user-summary')
    preview._element.getparent().replace(preview._element,element)
    s.__dict__.pop('shapes',None)
    copied=next(sh for sh in s.shapes if sh.name=='matrix-user-summary')
    copied.left,copied.top,copied.width,copied.height=Pt(46),Pt(469),Pt(868),Pt(55)
    tf=copied.text_frame;tf.word_wrap=True;tf.auto_size=MSO_AUTO_SIZE.NONE
    tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
    for paragraph in tf.paragraphs:
        paragraph.line_spacing=Pt(13.2);paragraph.space_before=paragraph.space_after=Pt(0)
        props=paragraph._p.get_or_add_pPr()
        props.set('hangingPunct','0');props.set('eaLnBrk','1');props.set('latinLnBrk','0')
        for run in paragraph.runs:
            run.font.size=Pt(11.2)
            run._r.get_or_add_rPr().set('noProof','1')
    for sh in s.shapes:
        if sh.has_text_frame:sh.text_frame.word_wrap=True
    assert copied.text==footer.text
    assert Counter(sh.text for sh in source.shapes if sh.has_text_frame and sh.text)==Counter(sh.text for sh in s.shapes if sh.has_text_frame and sh.text)
    return s,p


def main(apply=False):
    RUN.mkdir(exist_ok=True)
    original=OUT.read_bytes();digest=sha256(original).hexdigest();prs=Presentation(BytesIO(original))
    targets=[(i,s) for i,s in enumerate(prs.slides) if any(sh.has_text_frame and 'SBDD 的空间要求' in sh.text for sh in s.shapes)]
    assert len(targets)==1
    ix,target=targets[0];new,p=build(target)
    p.image.save(RUN/'matrix-preview.png')
    (RUN/'layout.json').write_text(json.dumps(p.layout,ensure_ascii=False,indent=2)+'\n')
    assert not p.issues,p.issues
    backup=RUN/f'before_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,original)
    target._element.cSld.replace(target._element.cSld.spTree,deepcopy(new._element.cSld.spTree))
    part=str(target.part.partname).lstrip('/')
    report={'source_sha256':digest,'slide_index':ix+1,'slide_count':len(prs.slides),
            'applied':apply,'modified_parts':[part],'all_visible_text_preserved_exactly':True,
            'status_cells_preserved':63,'notes_preserved':True,'layout_issues':p.issues}
    if apply:
        assert OUT.read_bytes()==original,'New user edits detected'
        buffer=BytesIO()
        with ZipFile(BytesIO(original)) as a,ZipFile(buffer,'w') as b:
            for info in a.infolist():b.writestr(info,serialize(target._element) if info.filename==part else a.read(info.filename))
        result=buffer.getvalue()
        check=Presentation(BytesIO(result));assert len(check.slides)==len(prs.slides)
        assert [s.slide_id for s in check.slides]==[s.slide_id for s in prs.slides]
        OUT.write_bytes(result);report['sha256_after']=sha256(result).hexdigest()
    (RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--apply',action='store_true');main(a.parse_args().apply)
