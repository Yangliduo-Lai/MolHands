#!/usr/bin/env python3
"""Reformat the title-matched comparison slide into two editable columns."""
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
RUN=ROOT/'runs/comparison-two-columns-20261116'
RUN.mkdir(exist_ok=True)

ROWS=[
    ('通用LLM直接三维生成',
     '直接读取口袋与任务条件，一次输出分子图〔原子与键〕和三维坐标。',
     '具体设置：3D-Fit式直接生成基线〔使用与MolHands相同的LLM，生成时无工具〕。'),
    ('通用LLM：SMILES＋对接',
     'LLM先提出分子图，外部工具生成构象并搜索分子在口袋中的结合姿势。',
     '具体流程：同一LLM → RDKit〔构象生成〕→ 固定对接工具〔如Vina〕。'),
    ('口袋条件生成〔Pocket〕',
     '专门训练的生成模型根据蛋白口袋，直接生成分子图及三维姿势。',
     '具体方法：PocketXMol〔主对手〕；LDDM〔补充〕。'),
    ('锚点条件生成〔Anchor〕',
     '指定部分原子的目标位置，评估模型能否围绕这些位置生成新分子。',
     '具体方法：PocketXMol / DiffSBDD〔核验锚点接口，不额外提供完整片段键图〕。'),
    ('药效团条件生成〔PH4〕',
     '在指定区域生成特定化学功能，同时检查功能位置与整体结构质量。',
     '具体方法：MolSnapper / DiffPharma〔适配药效团条件后纳入〕。'),
    ('指定作用／多条件联合',
     '给出指定残基接触，或同时给出锚点、药效团和接触要求生成分子。',
     '具体方法：Interaction—DiffPharma〔仅已支持的作用类型〕；All—同一LLM〔专用基线待核验〕。'),
]


def build(source):
    by={sh.shape_id:sh for sh in source.shapes}
    prs=Presentation();prs.slide_width=Pt(960);prs.slide_height=Pt(540)
    s=prs.slides.add_slide(prs.slide_layouts[6]);p=Painter(s)
    for j,sh in enumerate(list(source.shapes)[:3]):
        x,y,w,h=[getattr(sh,k)/12700 for k in ['left','top','width','height']]
        p.text(sh.text,x,y,w,h,size=9.2,bold=j==0,ink='087D82' if j==0 else C['muted'],
               align='right' if j==2 else 'left',name=f'preserved-header-{j}')
    p.rect(35,36.7,890,.5,'CBD5DE')
    title=next(sh.text for sh in source.shapes if sh.has_text_frame and sh.text.startswith('与谁比较'))
    p.text(title,35,54,890,36,size=24,bold=True,ink=C['ink'],name='comparison-title')
    widths=[220,670];top=113;head=30
    x=35
    for n,(label,w) in enumerate(zip(['比较方法 / 路线','方法描述与具体名称'],widths)):
        p.rect(x,top,w,head,C['ink'])
        p.text(label,x+12,top+7,w-24,18,size=12.0,bold=True,ink=C['white'],name=f'column-{n}')
        x+=w
    y=top+head
    for i,((label,description,names),height) in enumerate(zip(ROWS,[48]*5+[64])):
        p.rect(35,y,890,height,'F3F6F8' if i%2==0 else 'FFFFFF')
        p.text(label,47,y+8,196,height-16,size=13.0,bold=True,ink=C['ink'],middle=True,name=f'method-{i}')
        p.text(description,267,y+7,646,18,size=12.6,ink=C['text'],name=f'description-{i}')
        p.text(names,267,y+29,646,height-33,size=11.9,bold=True,ink='087D82',name=f'actual-methods-{i}')
        p.rect(35,y+height-.5,890,.5,'DCE3EA');y+=height
    assert y==447,y
    # Preserve the current comparison rules and the user's current footer text.
    p.text(by[36].text,36,455,888,31,size=11.8,ink=C['text'],name='comparison-rules')
    p.rect(35,493,890,.7,'087D82')
    p.text(by[38].text,36,502,888,18,size=11.8,bold=True,ink=C['ink'],name='comparison-takeaway')
    p.text(by[39].text,36,524,888,12,size=8.9,ink=C['muted'],name='comparison-sources')
    for sh in s.shapes:
        if sh.has_text_frame:sh.text_frame.word_wrap=True
    return s,p


def main(apply=False):
    before=OUT.read_bytes();digest=sha256(before).hexdigest();prs=Presentation(BytesIO(before))
    targets=[(i,s) for i,s in enumerate(prs.slides) if any(sh.has_text_frame and sh.text.startswith('与谁比较') for sh in s.shapes)]
    assert len(targets)==1,targets
    ix,target=targets[0];new,p=build(target)
    p.image.save(RUN/'comparison-preview.png');(RUN/'layout.json').write_text(json.dumps(p.layout,ensure_ascii=False,indent=2))
    assert not p.issues,p.issues
    backup=RUN/f'before_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,before)
    target._element.cSld.replace(target._element.cSld.spTree,deepcopy(new._element.cSld.spTree));target.__dict__.pop('shapes',None)
    part=str(target.part.partname).lstrip('/');xml=serialize(target._element)
    report={'source_sha256':digest,'slide_index':ix+1,'slide_count':len(prs.slides),'applied':apply,
            'rows':ROWS,'modified_parts':[part],'notes_unchanged':True,'target_identified_by':'title, not stale page counter'}
    if apply:
        assert OUT.read_bytes()==before,'User file changed during build'
        stream=BytesIO()
        with ZipFile(BytesIO(before)) as a,ZipFile(stream,'w') as b:
            for info in a.infolist():b.writestr(info,xml if info.filename==part else a.read(info.filename))
        updated=stream.getvalue()
        with ZipFile(BytesIO(before)) as a,ZipFile(BytesIO(updated)) as b:
            changed=[k for k in a.namelist() if a.read(k)!=b.read(k)];assert changed==[part],changed
        check=Presentation(BytesIO(updated));assert len(check.slides)==len(prs.slides)
        OUT.write_bytes(updated);report['sha256_after']=sha256(updated).hexdigest()
    (RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='rows'},ensure_ascii=False))


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--apply',action='store_true');main(ap.parse_args().apply)
