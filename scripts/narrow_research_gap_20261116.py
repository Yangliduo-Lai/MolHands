#!/usr/bin/env python3
"""Focus the current Research Gap slide on unresolved questions only."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import argparse
import json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED

from pptx import Presentation
from pptx.util import Pt

from refresh_related_methods_20261115 import Painter,C,serialize

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'MolHands.pptx'
RUN=ROOT/'runs/research-gap-only-20261116'
RUN.mkdir(exist_ok=True)
GAPS=[
    ('01','三维结构与口袋适配',
     '如何同时决定原子、化学键与坐标，保证分子自身几何合理，并适配蛋白口袋？'),
    ('02','多种空间条件共同满足',
     '如何让锚点、药效团和指定相互作用在同一候选上共同成立，并在迭代修改中保持？'),
    ('03','LLM设计决策的实际价值',
     '在相同执行工具与计算预算下，LLM的结构分析和编辑决策能否带来稳定的质量提升？'),
]
CORE='尚需系统验证：通用LLM能否在蛋白口袋中直接构建和编辑三维分子，并可靠满足多样的设计要求。'


def build(source):
    prs=Presentation();prs.slide_width=Pt(960);prs.slide_height=Pt(540)
    s=prs.slides.add_slide(prs.slide_layouts[6]);p=Painter(s)
    for j,sh in enumerate(list(source.shapes)[:3]):
        x,y,w,h=[getattr(sh,k)/12700 for k in ['left','top','width','height']]
        p.text(sh.text,x,y,w,h,size=9.2,bold=j==0,ink='087D82' if j==0 else C['muted'],
               align='right' if j==2 else 'left',name=f'preserved-header-{j}')
    p.rect(35,36.7,890,.5,'CBD5DE')
    p.text('Research Gap',35,54,890,38,size=26,bold=True,ink=C['ink'],name='research-gap-title')
    p.rect(35,116,890,94,'EAF4F3');p.rect(35,116,3,94,'087D82')
    p.text('核心缺口',50,129,858,17,size=11.5,bold=True,ink='087D82',name='core-gap-label')
    p.text(CORE,50,155,858,46,size=17.3,bold=True,ink=C['ink'],name='core-gap')
    for i,(num,title,question) in enumerate(GAPS):
        top=230+i*94
        p.rect(35,top,890,80,'F3F6F8')
        p.text(num,49,top+20,45,37,size=24,bold=True,ink='087D82',align='center',middle=True,name=f'gap-{i}-number')
        p.text(title,112,top+12,793,23,size=15,bold=True,ink=C['ink'],name=f'gap-{i}-title')
        p.text(question,112,top+43,793,34,size=13.2,ink=C['text'],name=f'gap-{i}-question')
    for sh in s.shapes:
        if sh.has_text_frame:sh.text_frame.word_wrap=True
    return s,p


def main(apply=False):
    original=OUT.read_bytes();digest=sha256(original).hexdigest();prs=Presentation(BytesIO(original))
    matches=[(i,s) for i,s in enumerate(prs.slides) if any(sh.has_text_frame and
        (sh.name=='research-gap-title' or sh.text.strip()=='Research Gap') for sh in s.shapes)]
    assert len(matches)==1,matches
    ix,target=matches[0]
    new,painter=build(target);painter.image.save(RUN/'slide-09-preview.png')
    (RUN/'layout.json').write_text(json.dumps(painter.layout,ensure_ascii=False,indent=2))
    assert not painter.issues,painter.issues
    backup=RUN/f'before_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,original)
    target._element.cSld.replace(target._element.cSld.spTree,deepcopy(new._element.cSld.spTree))
    target.__dict__.pop('shapes',None)
    path=str(target.part.partname).lstrip('/');xml=serialize(target._element)
    report={'source_sha256':digest,'slide_index':ix+1,'slide_count':len(prs.slides),
            'applied':apply,'core':CORE,'gaps':GAPS,'notes_unchanged':True,'changed_parts':[path]}
    if apply:
        assert OUT.read_bytes()==original,'Presentation changed during build'
        stream=BytesIO()
        with ZipFile(BytesIO(original)) as a,ZipFile(stream,'w') as b:
            for info in a.infolist():b.writestr(info,xml if info.filename==path else a.read(info.filename))
        updated=stream.getvalue()
        with ZipFile(BytesIO(original)) as a,ZipFile(BytesIO(updated)) as b:
            changed=[k for k in a.namelist() if a.read(k)!=b.read(k)];assert changed==[path],changed
        check=Presentation(BytesIO(updated));assert len(check.slides)==len(prs.slides)
        OUT.write_bytes(updated);report['sha256_after']=sha256(updated).hexdigest()
    (RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--apply',action='store_true');main(ap.parse_args().apply)
