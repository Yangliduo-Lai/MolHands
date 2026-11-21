#!/usr/bin/env python3
"""Annotate only the current 3D-Fit evidence slide; keep every other part intact."""
from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
from pptx import Presentation
from pptx.util import Pt

from refresh_related_methods_20261115 import Painter, C, serialize

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'MolHands.pptx'
RUN = ROOT / 'runs/3dfit-annotations-20261116'
RUN.mkdir(exist_ok=True)

ROWS = [
    {'metric': '分子内部几何通过率 ↑', 'explain': '键长、键角、环形状等是否合理',
     'llm': '23% → 30%', 'model': 'PocketXMol', 'specialist': '89% → 88%',
     'observation': '局部优化后，分子自身的几何质量仍明显落后。'},
    {'metric': '蛋白–分子碰撞检查通过率 ↑', 'explain': '是否避免与蛋白原子穿插、过近',
     'llm': '6% → 99%', 'model': 'PocketXMol', 'specialist': '91% → 93%',
     'observation': '原始口袋适配较差；局部调整可大幅缓解碰撞。'},
    {'metric': 'UniDock 匹配评分 ↓', 'explain': '计算估计匹配程度；越低越有利',
     'llm': '+19 → −6.5', 'model': 'PocketXMol', 'specialist': '−6.3 → −8.2',
     'observation': '外部优化改善评分，但仍落后于强专用模型。'},
    {'metric': '原子位置满足率 ↑〔Anchor SR〕', 'explain': '指定元素原子是否位于目标位置',
     'llm': '99% → 0%', 'model': 'PocketXMol', 'specialist': '90% → 15%',
     'observation': '调整摆放时，可能移走原本已对齐的原子。'},
    {'metric': '化学功能位置满足率 ↑〔PH4 SR〕', 'explain': '正确类型的功能点是否位于目标区域',
     'llm': '99% → 99%', 'model': 'MolSnapper', 'specialist': '91% → 91%',
     'observation': '可满足显式功能位置；整体几何仍需另查。'},
]

EXTRA_NOTES = '''

2026-11-16：为计算机背景听众补充任务与指标说明。

任务总定义：给定蛋白结合口袋的三维原子坐标，让模型输出一个新的小分子的原子类型、化学键、形式电荷与三维坐标。分子图描述“是什么分子”，坐标描述它的形状以及在蛋白口袋中的摆放。通用LLM生成阶段仅使用文本坐标与条件，不能调用外部工具；本页不是PyMOL交互实验。

任务A（Table1，Pocket-only）：只有口袋，模型自主设计分子图和姿势。本页前三行属于这一任务。内部几何检查分子自身的键长、键角、环平面等；蛋白–配体检查侧重环境中的不合理碰撞；UniDock估计计算匹配程度。PB检查或有利评分不保证真实结合或药效。

任务B（Table2，Pocket+Anchor）：在口袋之外再指定若干元素原子的目标位置，例如在某个三维坐标附近必须存在氧原子。3D-Fit的原子位置判据不同于“保留一个完整片段及其全部化学键”：不能把锚点满足率解释成完整子图被保留。本页第四行来自此任务。

任务C（Table3，Pocket+Pharmacophore/PH4）：再指定化学功能的类型与空间位置，例如某处应出现能接受氢键的功能点。药效团是功能及其空间关系的抽象，不是药物具有疗效的证明。本页第五行来自此任务。

箭头与后处理：原始提交姿势→统一UniDock局部优化后，保持分子图不变，再检查几何与空间条件；不是全局重新对接。局部优化没有显式固定这些原子/功能条件，故可能改善碰撞和评分，却破坏原本满足的位置要求。这里的原始结构来自无工具通用模型基线，不能外推为所有工具增强方法的未经优化坐标。

数据与版本：本页全部数值为3D-Fit论文v1中CrossDocked（CD）结果，Tables1–3。UniDock为可评分样本的中位数，单位kcal/mol，越低越有利；通过率为相应检查的百分比。这些边际指标不可相乘推算联合成功率，也不能将三个任务的不同分子拼作同一候选的联合成绩。当前仓库204/280数据与论文948/505规模不同，本页并非当前仓库重跑结果。

数值保留：GPT-5.5内部几何23→30%、环境检查6→99%、UniDock+19→−6.5、锚点99→0%、药效团99→99%；对应专用参照为PocketXMol89→88%、91→93%、−6.3→−8.2、90→15%，以及MolSnapper药效团91→91%。

解释边界：本页显示显式条件遵循、三维质量与后处理条件保持之间的落差；尚不能证明工具交互一定解决这些问题，或任何计算候选具有真实药效。核心研究问题是在同一候选上共同满足几何、口袋适配与任务条件，并在后处理后保持。

原始论文：https://arxiv.org/html/2607.18144v1
固定实现：https://github.com/insilicomedicine/bench-3d-fit/tree/7df1d57d75586519a5c219395b38c716d85f2c3e
'''


def draw(source):
    prs=Presentation();prs.slide_width=Pt(960);prs.slide_height=Pt(540)
    slide=prs.slides.add_slide(prs.slide_layouts[6]);p=Painter(slide)
    for j,sh in enumerate(list(source.shapes)[:3]):
        assert sh.has_text_frame
        x,y,w,h=[getattr(sh,k)/12700 for k in ['left','top','width','height']]
        p.text(sh.text,x,y,w,h,size=9.19,bold=j==0,ink='087D82' if j==0 else C['muted'],
               align='right' if j==2 else 'left',name=f'preserved-header-{j}')
    p.rect(34.6,36.7,890,.5,'CBD5DE')
    p.text('3D-Fit：任务设置、指标含义与关键发现',34.6,51.8,890,34.6,
           size=24,bold=True,ink=C['ink'],name='evidence-title')

    cards=[
        (35,264,'输入｜蛋白口袋的三维坐标','口袋＝蛋白上容纳小分子的局部空间'),
        (332,282,'输出｜一个新分子＋三维摆放','分子图〔原子、键〕＋每个原子的坐标'),
        (647,278,'评价｜结构、摆放与任务条件','通用LLM读文本坐标，生成时禁工具'),
    ]
    for i,(x,w,title,annotation) in enumerate(cards):
        p.rect(x,97,w,45,'EDF5F5')
        p.text(title,x+10,104,w-20,15,size=11.4,bold=True,ink='16686D',name=f'task-flow-{i}-title')
        p.text(annotation,x+10,123,w-20,13,size=10.2,ink=C['muted'],name=f'task-flow-{i}-annotation')
    p.text('→',306,110,20,18,size=15,bold=True,ink='087D82',align='center')
    p.text('→',620,110,20,18,size=15,bold=True,ink='087D82',align='center')
    p.text('箭头统一表示：原始提交姿势 → UniDock 局部优化后〔不改分子图；优化未显式固定空间条件〕。',36,151,888,14,
           size=10.4,ink=C['text'],name='raw-local-legend')

    widths=[143,228,112,176,231]
    x0,y0,head=35,174,27
    headers=['任务 / 额外要求','指标〔检查的内容〕','GPT-5.5〔通用〕','专用模型〔参照〕','结果说明什么？']
    xx=x0
    for i,(text,w) in enumerate(zip(headers,widths)):
        p.rect(xx,y0,w,head,C['ink'])
        p.text(text,xx+7,y0+7,w-14,16,size=10.8 if i!=2 else 10.1,
               bold=True,ink=C['white'],name=f'column-{i}')
        xx+=w
    heights=[44,44,44,49,49]
    y=y0+head
    for i,(row,h) in enumerate(zip(ROWS,heights)):
        xx=x0+widths[0]
        p.rect(xx,y,sum(widths[1:]),h,'F4F7F9' if i%2==0 else C['white'])
        p.text(row['metric'],xx+8,y+7,widths[1]-16,16,size=11.25,bold=True,ink=C['ink'],name=f'metric-{i}')
        p.text(row['explain'],xx+8,y+27,widths[1]-16,14,size=10.0,ink=C['muted'],name=f'metric-explanation-{i}')
        xx+=widths[1]
        p.text(row['llm'],xx+7,y+5,widths[2]-14,h-10,size=12.0,bold=True,ink=C['ink'],middle=True,name=f'llm-values-{i}')
        xx+=widths[2]
        p.text(row['model'],xx+8,y+6,widths[3]-16,14,size=10.2,ink=C['muted'],name=f'specialist-name-{i}')
        p.text(row['specialist'],xx+8,y+25,widths[3]-16,17,size=11.8,ink=C['ink'],name=f'specialist-values-{i}')
        xx+=widths[3]
        p.text(row['observation'],xx+8,y+5,widths[4]-16,h-10,size=11.15,ink=C['text'],middle=True,name=f'interpretation-{i}')
        p.rect(x0+widths[0],y+h-.5,sum(widths[1:]),.5,'DCE3EA')
        y+=h
    tasks=[
        (0,3,'任务 A｜只给口袋','自主决定分子和摆放\n〔Pocket-only · Table 1〕','087D82','EAF4F3'),
        (3,1,'任务 B｜口袋＋锚点','〔例如：这里要有O原子〕\n指定元素原子的目标位置','315D86','EDF2F8'),
        (4,1,'任务 C｜口袋＋药效团','〔例如：这里需氢键受体〕\n指定化学功能的目标位置','96612A','FBF3E9'),
    ]
    for start,count,title,annotation,ink,fill in tasks:
        top=y0+head+sum(heights[:start]);hh=sum(heights[start:start+count])
        p.rect(x0,top,widths[0],hh,fill)
        offset=37 if count==3 else 4
        p.text(title,x0+8,top+offset,widths[0]-16,15,size=10.75,bold=True,ink=ink,name=f'task-group-{start}')
        p.text(annotation,x0+8,top+offset+20,widths[0]-16,35 if count==3 else 26,
               size=9.65,ink=C['muted'],name=f'task-definition-{start}')
        p.rect(x0,top+hh-.5,widths[0],.5,'DCE3EA')

    assert y==431,y
    p.text('锚点只检查指定元素与位置，不等于保留完整片段的键图。药效团是化学功能的位置要求，不代表真实药效。',36,442,888,14,
           size=10.0,ink=C['muted'],name='condition-boundary')
    p.text('数据：论文v1的CrossDocked〔CD〕；三种任务分开统计。评分为可评分样本中位数〔kcal/mol，越低越有利〕。',36,462,888,14,
           size=9.7,ink=C['muted'],name='data-boundary')
    p.rect(35,485,890,.8,'087D82')
    p.text('核心缺口：在同一个候选上，同时满足几何、口袋适配与空间条件，并在局部优化后继续保持。',36,493,888,24,
           size=12.4,bold=True,ink=C['ink'],name='evidence-takeaway')
    p.text('依据：3D-Fit v1，Tables 1–3。完整链接与判据解释见本页备注。',36,524,888,12,
           size=8.9,ink=C['muted'],name='source-footer')
    for sh in slide.shapes:
        if sh.has_text_frame:sh.text_frame.word_wrap=True
    return slide,p


def main(apply=False):
    data=OUT.read_bytes();digest=sha256(data).hexdigest();prs=Presentation(BytesIO(data))
    targets=[(i,s) for i,s in enumerate(prs.slides) if any(sh.has_text_frame and
        ('3D-Fit 的关键发现' in sh.text or sh.text=='3D-Fit：任务设置、指标含义与关键发现') for sh in s.shapes)]
    assert len(targets)==1,targets
    ix,target=targets[0]
    new,p=draw(target)
    p.image.save(RUN/'slide-08-preview.png')
    (RUN/'layout.json').write_text(json.dumps(p.layout,ensure_ascii=False,indent=2))
    if p.issues:raise RuntimeError(p.issues)
    backup=RUN/f'before_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,data)
    target._element.cSld.replace(target._element.cSld.spTree,deepcopy(new._element.cSld.spTree))
    target.__dict__.pop('shapes',None)
    notes=target.notes_slide;old_notes=notes.notes_text_frame.text
    if '2026-11-16：为计算机背景听众补充任务与指标说明。' not in old_notes:
        notes.notes_text_frame.text=old_notes+EXTRA_NOTES
    patch={str(target.part.partname).lstrip('/'):serialize(target._element),
           str(notes.part.partname).lstrip('/'):serialize(notes._element)}
    report={'source_sha256':digest,'slide_index':ix+1,'slide_count':len(prs.slides),
            'applied':apply,'layout_issues':p.issues,'rows':ROWS,'modified_parts':list(patch)}
    if apply:
        assert OUT.read_bytes()==data,'Current presentation changed; aborting.'
        stream=BytesIO()
        with ZipFile(BytesIO(data)) as a,ZipFile(stream,'w') as b:
            for info in a.infolist():b.writestr(info,patch.get(info.filename,a.read(info.filename)))
        result=stream.getvalue()
        with ZipFile(BytesIO(data)) as a,ZipFile(BytesIO(result)) as b:
            changed=[n for n in a.namelist() if a.read(n)!=b.read(n)]
            assert set(changed)==set(patch),changed
        check=Presentation(BytesIO(result))
        assert len(check.slides)==len(prs.slides)
        assert all(sh.text_frame.word_wrap for sh in check.slides[ix].shapes if sh.has_text_frame)
        OUT.write_bytes(result)
        report.update(sha256_after=sha256(result).hexdigest(),changed_parts_verified=changed)
    (RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['source_sha256','slide_index','slide_count','applied','layout_issues','modified_parts']},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true')
    main(parser.parse_args().apply)
