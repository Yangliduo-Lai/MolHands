#!/usr/bin/env python3
"""Separate controls, specialist references, and task-aligned agent comparisons."""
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
RUN=ROOT/'runs/comparison-corrected-20261117'
RUN.mkdir(exist_ok=True)

ROWS=[
    {'name':'同一LLM：直接三维生成','role':'必要对照','color':'617181',
     'description':'按3D-Fit直接输出分子图与坐标，测量基座模型的原生三维生成能力。',
     'boundary':'用途：检验工具辅助交互相对直接生成的收益。','height':46},
    {'name':'同一LLM：SMILES＋对接','role':'必要对照','color':'617181',
     'description':'LLM提出SMILES，固定构象生成与对接流程负责三维摆放。',
     'boundary':'用途：比较直接三维编辑与图提案后外部摆放的质量和成本。','height':46},
    {'name':'MolSnapper / PocketXMol','role':'3D-Fit专用强参照','color':'087D82',
     'description':'Pocket-only主要对手；比较原始/局部优化后的评分与几何质量。',
     'boundary':'选择依据：3D-Fit原表表现强；正式排名以统一协议重评为准。','height':52},
    {'name':'条件专用模型','role':'按实际支持的任务选用','color':'087D82',
     'description':'Anchor：PocketXMol / DiffSBDD；PH4：MolSnapper / DiffPharma。',
     'boundary':'按各自实际支持的条件匹配任务，接口核验通过后比较。','height':57},
    {'name':'PROBE','role':'同起点优化任务的Agent对照','color':'6E5792',
     'description':'诊断并试探后做分子图编辑，三维姿势由外部对接生成。',
     'boundary':'仅在同起点的优化任务比较；统一可见信息、评价流程与预算。','height':55},
    {'name':'ToolMol / CIDD / El Agente','role':'扩展方法近邻 · 需要适配','color':'6E5792',
     'description':'ToolMol做图编辑；CIDD含专用生成器协作；El Agente直接操作三维结构。',
     'boundary':'须适配口袋任务并对齐输入；原论文成绩不能直接视为本任务的SOTA。','height':59},
]

NOTES='''

2026-11-17：纠正比较方法选择，区分必要对照、强专用参照和方法近邻。

本页是候选比较方案，不是已经确立的最新SOTA排名。MolHands的主任务为通用LLM借助工具直接做蛋白口袋条件的三维构建与编辑，以3D-Fit为主评测。

必要对照：同一基座LLM直接输出图与坐标，以及同一LLM输出SMILES后由固定构象/对接后端形成姿势；它们用于归因方法收益，不是已有SOTA方法名。

专用强参照：Pocket-only主列MolSnapper和PocketXMol。3D-Fit v1 Table1中MolSnapper在CrossDocked/PLINDER的原始与优化后UniDock四列均最佳，CrossDocked为−6.8/−8.6；这不等于它的全部几何指标或联合成功率都最强。原论文没有公布当前代码定义的联合率，不跨版本或跨论文拼排名。Anchor按PocketXMol/DiffSBDD的真实原子/片段接口核验，PH4采用MolSnapper/DiffPharma；DiffPharm是另一篇方法，不混写。

PROBE是反馈优化方法的优先近邻，但主要优化已有分子，Appendix E明确不输出三维构象，只报告Vina Dock。不能让它获得完整起始配体，再与空口袋从头生成直接混排。若单列优化任务，需统一初始分子、可见结构信息和最终三维评价流程，并完整记录构象生成、对接及其他候选/评分预算；不同方法原生的生成执行器不强制替换为同一个模块。

ToolMol为LLM主导图编辑/遗传搜索；CIDD显式依赖专用三维生成器起点，属于混合路线；El Agente是直接三维工具操作近邻，但原报告主要是一般化学案例，没有现成的系统蛋白口袋SBDD成绩。它们需适配后才能比较，不预先宣布为已复现的SBDD SOTA。

LDDM只作为本地已跑通的补充强方法，五口袋试跑不足以确立SOTA。Interaction可比较DiffPharma已经支持且接口对齐的作用类型；完整All任务的统一专用强对手仍未核实，这不意味着没有任何专用模型支持多条件。统一评价、输入与预算后才能确定正式排名。原始、方法内部修复、统一局部优化及全局重新对接分别记录，不能把工具产生的几何收益全部归给LLM。

主实验优先级：MolSnapper＋PocketXMol＋同模型两条生成路线；优化型Agent在另设的同起点任务中比较。不是要求一次性运行本页所有扩展近邻。

原始来源：
3D-Fit v1 §5.2，Tables1–3：https://arxiv.org/html/2607.18144v1
PROBE v3 §5，Appendix E：https://arxiv.org/html/2606.00555v3
ToolMol：https://arxiv.org/html/2605.12784
CIDD正式版本：https://proceedings.neurips.cc/paper_files/paper/2025/hash/14391f8ff68b7c51314f7897c581af9c-Abstract-Conference.html
El Agente v2：https://arxiv.org/html/2602.04849v2
LDDM官方实现：https://github.com/LPDI-EPFL/lddm
'''


def build(source):
    prs=Presentation();prs.slide_width=Pt(960);prs.slide_height=Pt(540)
    s=prs.slides.add_slide(prs.slide_layouts[6]);p=Painter(s)
    for j,sh in enumerate(list(source.shapes)[:3]):
        x,y,w,h=[getattr(sh,k)/12700 for k in ['left','top','width','height']]
        p.text(sh.text,x,y,w,h,size=9.2,bold=j==0,ink='087D82' if j==0 else C['muted'],
               align='right' if j==2 else 'left',name=f'preserved-header-{j}')
    p.rect(35,36.7,890,.5,'CBD5DE')
    p.text('比较方案：必要对照、强专用参照与Agent近邻',35,54,890,36,size=24,bold=True,ink=C['ink'],name='comparison-title')
    top,head=114,29;widths=[246,644]
    x=35
    for i,(t,w) in enumerate(zip(['比较方法 / 角色','方法描述与采用边界'],widths)):
        p.rect(x,top,w,head,C['ink'])
        p.text(t,x+12,top+7,w-24,18,size=12,bold=True,ink=C['white'],name=f'column-{i}');x+=w
    y=top+head
    for i,row in enumerate(ROWS):
        h=row['height'];p.rect(35,y,890,h,'F3F6F8' if i%2==0 else 'FFFFFF')
        p.rect(35,y,3,h,row['color'])
        p.text(row['name'],47,y+8,222,19,size=12.7,bold=True,ink=C['ink'],name=f'method-{i}')
        p.text(row['role'],47,y+30,222,h-33,size=10.2,ink=row['color'],name=f'role-{i}')
        p.text(row['description'],293,y+7,620,19,size=12.2,ink=C['text'],name=f'description-{i}')
        p.text(row['boundary'],293,y+30,620,h-33,size=11.2,ink=row['color'],name=f'boundary-{i}')
        p.rect(35,y+h-.5,890,.5,'DCE3EA');y+=h
    assert y==458,y
    p.text('LDDM仅作实测补充；Interaction：DiffPharma〔限支持类型〕；完整All任务的专用强对手尚未核实。',36,469,888,18,
           size=10.4,ink=C['muted'],name='scope-boundary')
    p.rect(35,493,890,.7,'087D82')
    p.text('主实验：MolSnapper＋PocketXMol＋同模型两条路线；优化型Agent在同起点任务中另比。',36,502,888,18,
           size=11.8,bold=True,ink=C['ink'],name='comparison-takeaway')
    p.text('依据：3D-Fit；PROBE；ToolMol；CIDD；El Agente。原始文献与比较边界见备注。',36,524,888,12,
           size=8.9,ink=C['muted'],name='comparison-sources')
    for sh in s.shapes:
        if sh.has_text_frame:sh.text_frame.word_wrap=True
    return s,p


def main(apply=False):
    original=OUT.read_bytes();digest=sha256(original).hexdigest();prs=Presentation(BytesIO(original))
    matches=[(i,s) for i,s in enumerate(prs.slides) if any(sh.has_text_frame and (sh.name=='comparison-title' or sh.text.startswith('与谁比较')) for sh in s.shapes)]
    assert len(matches)==1,matches
    ix,target=matches[0];new,p=build(target)
    p.image.save(RUN/'comparison-preview.png');(RUN/'layout.json').write_text(json.dumps(p.layout,ensure_ascii=False,indent=2))
    assert not p.issues,p.issues
    backup=RUN/f'before_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,original)
    target._element.cSld.replace(target._element.cSld.spTree,deepcopy(new._element.cSld.spTree));target.__dict__.pop('shapes',None)
    notes=target.notes_slide
    if '2026-11-17：纠正比较方法选择' not in notes.notes_text_frame.text:notes.notes_text_frame.text+=NOTES
    patch={str(target.part.partname).lstrip('/'):serialize(target._element),str(notes.part.partname).lstrip('/'):serialize(notes._element)}
    report={'source_sha256':digest,'slide_index':ix+1,'slide_count':len(prs.slides),'applied':apply,'rows':ROWS,'modified_parts':list(patch)}
    if apply:
        assert OUT.read_bytes()==original,'User presentation changed during build'
        stream=BytesIO()
        with ZipFile(BytesIO(original)) as a,ZipFile(stream,'w') as b:
            for info in a.infolist():b.writestr(info,patch.get(info.filename,a.read(info.filename)))
        updated=stream.getvalue()
        with ZipFile(BytesIO(original)) as a,ZipFile(BytesIO(updated)) as b:
            changed=[k for k in a.namelist() if a.read(k)!=b.read(k)];assert set(changed)==set(patch),changed
        check=Presentation(BytesIO(updated));assert len(check.slides)==len(prs.slides)
        OUT.write_bytes(updated);report['sha256_after']=sha256(updated).hexdigest()
    (RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='rows'},ensure_ascii=False))


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--apply',action='store_true');main(a.parse_args().apply)
