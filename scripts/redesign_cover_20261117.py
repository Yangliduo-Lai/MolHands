#!/usr/bin/env python3
"""Re-style only the latest title slide; preserve user-deleted cover content."""
import argparse
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from math import cos,sin,pi
from pathlib import Path
import re
from zipfile import ZipFile,ZIP_DEFLATED

from pptx import Presentation
from pptx.util import Pt
from pptx.enum.shapes import MSO_SHAPE,MSO_CONNECTOR
from pptx.dml.color import RGBColor
from pptx.oxml.xmlchemy import OxmlElement

from refresh_related_methods_20261115 import Painter,C,serialize

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'MolHands.pptx'
RUN=ROOT/'runs/cover-redesign-20261117'


def line(p,x1,y1,x2,y2,color,width=1):
    s=p.slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Pt(x1),Pt(y1),Pt(x2),Pt(y2))
    s.line.color.rgb=RGBColor.from_string(color);s.line.width=Pt(width)
    s._element.spPr.append(OxmlElement('a:effectLst'))
    p.draw.line((x1*2,y1*2,x2*2,y2*2),fill='#'+color,width=max(1,round(width*2)))
    return s


def circle(p,x,y,r,color,outline=None,width=1):
    s=p.slide.shapes.add_shape(MSO_SHAPE.OVAL,Pt(x-r),Pt(y-r),Pt(2*r),Pt(2*r))
    if color:
        s.fill.solid();s.fill.fore_color.rgb=RGBColor.from_string(color)
    else:s.fill.background()
    if outline:
        s.line.color.rgb=RGBColor.from_string(outline);s.line.width=Pt(width)
    else:s.line.fill.background()
    s._element.spPr.append(OxmlElement('a:effectLst'))
    box=((x-r)*2,(y-r)*2,(x+r)*2,(y+r)*2)
    p.draw.ellipse(box,fill='#'+color if color else None,outline='#'+outline if outline else None,width=max(1,round(width*2)))
    return s


def draw(source):
    texts=[s.text for s in source.shapes if s.has_text_frame and s.text.strip()]
    brand=next(t for t in texts if t=='MOLHANDS')
    counter=next(t for t in texts if re.fullmatch(r'\d{2}\s*/\s*\d{2}',t.strip()))
    title=next(t for t in texts if t not in {brand,counter})
    assert len(texts)==3,'Preserve newly added cover text by revising this patch first'
    first,last=title.rsplit(' ',1)
    prs=Presentation();prs.slide_width=Pt(960);prs.slide_height=Pt(540)
    s=prs.slides.add_slide(prs.slide_layouts[6]);p=Painter(s)
    p.rect(0,0,960,540,'FFFFFF')
    # An abstract, editable molecular graph inside a faint spatial envelope.
    # This is a decorative cover motif, not a scientific result or real ligand.
    circle(p,766,270,153,'F2F7F7')
    circle(p,766,270,131,None,'DDEAEA',.7)
    circle(p,766,270,107,None,'E3EEEE',.6)
    outer=[(734,141),(804,142),(861,179),(890,243),(879,312),(830,369),(756,399),(689,360),(646,298),(655,228),(691,174)]
    for i,(x,y) in enumerate(outer):
        xx,yy=outer[(i+1)%len(outer)];line(p,x,y,xx,yy,'CBDEDF',1)
    for a,b in [(0,2),(0,9),(1,3),(2,4),(3,5),(4,6),(5,7),(6,8),(7,9),(8,10),(9,0),(10,1),(0,6),(2,8),(4,9)]:
        line(p,*outer[a],*outer[b],'E0EBEB',.6)
    for i,(x,y) in enumerate(outer):circle(p,x,y,3.4,'C2DADB' if i%3 else 'A4C5C7')
    nodes=[(689,253),(717,229),(754,241),(762,278),(731,302),(696,288),(786,221),(820,243),(828,279),(798,313),(862,298)]
    bonds=[(0,1),(1,2),(2,3),(3,4),(4,5),(5,0),(2,6),(6,7),(7,8),(8,9),(9,3),(8,10)]
    for a,b in bonds:line(p,*nodes[a],*nodes[b],'538E93',2.2)
    for i,(x,y) in enumerate(nodes):
        circle(p,x,y,6.5 if i in [2,3,8] else 4.4,'087D82' if i in [2,3,8] else '376E77',outline='FFFFFF',width=1.2)
    # Keep the cover's original three text items, without restoring deleted copy.
    p.text(brand,64,49,240,20,size=12.2,bold=True,ink='087D82',name='cover-brand')
    p.text(counter,833,51,63,16,size=10,ink='788B99',align='right',name='cover-page-counter')
    p.rect(64,155,44,3,'087D82')
    p.text(first,64,184,520,64,size=47,bold=True,ink='142C44',name='cover-title-first-line')
    p.text(last,62,242,520,77,size=60,bold=True,ink='087D82',name='cover-title-second-line')
    p.rect(64,477,832,.7,'DCE6EB')
    p.rect(64,477,84,1.4,'087D82')
    for sh in s.shapes:
        if sh.has_text_frame:sh.text_frame.word_wrap=True
    assert first+' '+last==title
    assert not p.issues,p.issues
    return s,p,{'brand':brand,'counter':counter,'title':title}


def main(apply=False):
    RUN.mkdir(exist_ok=True)
    original=OUT.read_bytes();digest=sha256(original).hexdigest();prs=Presentation(BytesIO(original))
    target=prs.slides[0];new,p,text=draw(target)
    p.image.save(RUN/'cover-preview.png')
    (RUN/'layout.json').write_text(json.dumps(p.layout,ensure_ascii=False,indent=2)+'\n')
    backup=RUN/f'before_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,original)
    target._element.cSld.replace(target._element.cSld.spTree,deepcopy(new._element.cSld.spTree))
    part=str(target.part.partname).lstrip('/')
    report={'source_sha256':digest,'slide_count':len(prs.slides),'slide_index':1,'applied':apply,
            'modified_parts':[part],'preserved_text':text,'restored_deleted_content':False,
            'all_other_pages_and_notes_preserved':True,'layout_issues':p.issues}
    if apply:
        assert OUT.read_bytes()==original,'Source changed during cover layout'
        stream=BytesIO()
        with ZipFile(BytesIO(original)) as a,ZipFile(stream,'w') as b:
            for info in a.infolist():b.writestr(info,serialize(target._element) if info.filename==part else a.read(info.filename))
        updated=stream.getvalue()
        with ZipFile(BytesIO(original)) as a,ZipFile(BytesIO(updated)) as b:
            assert a.namelist()==b.namelist()
            changed=[n for n in a.namelist() if a.read(n)!=b.read(n)]
            assert changed==[part]
        check=Presentation(BytesIO(updated));assert len(check.slides)==len(prs.slides)
        assert [s.slide_id for s in check.slides]==[s.slide_id for s in prs.slides]
        OUT.write_bytes(updated);report['sha256_after']=sha256(updated).hexdigest()
    (RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--apply',action='store_true');main(a.parse_args().apply)
