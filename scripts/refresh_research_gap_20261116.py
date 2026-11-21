#!/usr/bin/env python3
"""Rewrite only the requested Research Gap slide from the user's three points."""
from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from pptx import Presentation
from pptx.util import Pt

from refresh_related_methods_20261115 import Painter, C, serialize

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'MolHands.pptx'
RUN=ROOT/'runs/research-gap-refresh-20261116'
RUN.mkdir(exist_ok=True)

CARDS=[
    {'tag':'01 / 已有能力与短板','color':'315D86','fill':'F0F4F8',
     'title':'已能提出分子图，直接三维生成仍弱',
     'body1':'通用LLM已能提出和修改SMILES〔原子与键的字符串〕；图层面的提案能力已有先例。',
     'body2':'但在3D-Fit无工具设置中，直接生成的内部几何与口袋摆放仍明显弱于强专用模型。',
     'evidence':'原始内部几何：GPT-5.5 23%｜PocketXMol 89%'},
    {'tag':'02 / 为什么仍值得探索','color':'087D82','fill':'EDF5F4',
     'title':'灵活组合多种设计要求',
     'body1':'把自然语言目标、口袋信息、锚点、药效团与指定相互作用放进同一任务描述。',
     'body2':'潜在优势在于理解新要求、组合条件，并依据反馈调整设计策略；实际质量收益需要验证。',
     'evidence':'专用模型也已支持部分多条件组合。'},
    {'tag':'03 / 当前常见应用','color':'6E5792','fill':'F3F0F7',
     'title':'生成协作与工作流已有较多尝试',
     'body1':'生成协作：CIDD / LiFT。\n工作流与经验技能：DrugHarness。',
     'body2':'图编辑已有ToolMol / PROBE；一般分子的直接三维操作已有El Agente。',
     'evidence':'已有操作先例，仍需系统的口袋设计证据。'},
]

NOTES='''

2026-11-16 Research Gap改写：根据已有能力、潜在价值与当前应用三点收束研究问题。

1. 已有图提案能力与直接三维质量的区别。
SMILES描述原子和化学键，不自动包含蛋白口袋中的结合姿势。MolecureAI、AutoLeadDesign等显示通用LLM可以提出SMILES；ToolMol/PROBE显示它可以决定图编辑。这里不声称所有LLM的SMILES生成质量已经超过专用模型，也不把字符串有效性等同药效、化学质量或三维可行性。3D-Fit无工具文本条件生成提供直接三维能力证据：v1 Table1 CrossDocked，GPT-5.5原始内部几何通过率23%，PocketXMol89%；原始UniDock分别+19与−6.3，表明该设置下几何和摆放仍有明显差距。是特定生成任务与模型结果，不泛化为LLM所有空间理解能力都很差。

2. 多要求适配是通用LLM的潜在价值。
3D-Fit的动机是通用模型可通过同一文本接口处理不同的空间要求：口袋、锚点、药效团与指定蛋白作用。MolHands关注这种灵活条件理解能否转化为可靠设计。该潜力不是LLM独占的多约束能力：DiffSBDD、PocketXMol、MolSnapper、FLOWR.ROOT等已支持部分条件控制或组合。不同输入接口、约束类型、额外训练和预算需要分别比较。此处没有断言LLM在质量或全部条件适配上已全面优于专用模型，也不强制禁止通用骨干的后续领域微调。

3. 现有应用常见于生成协作与工作流，但不仅是工具编排。
CIDD：专用三维模型给候选，LLM分析相互作用并提出SMILES修改；LiFT：LLM提SMILES中间条件，语义编码与专用流匹配模型生成三维。DrugHarness：科学执行、候选证据与技能演化，工具包含专用生成器。
同时，ToolMol、PROBE由LLM实质决定化学图修改；El Agente已经通过空间工具直接操作一般三维分子，因此不声称首次LLM编辑、首次三维操作或现有方法仅会安排流程。尚需在蛋白口袋任务中，用系统评测验证通用LLM直接构建/编辑三维配体的可靠性与收益。

Research Gap：仍需系统验证通用LLM能否将多种要求转成有效的口袋内三维构建与编辑，使同一个候选同时化学有效、几何合理、适配口袋并满足指定条件。固定坐标系或接入PyMOL本身不足以构成方法创新；需要机制和对照证据。
MolHands切入点：由LLM决定分子图及三维结构修改，工具执行、检查和反馈；检验灵活条件适配带来的实际联合设计收益。此页不预设复杂框架、模型微调方案或训练限制。

归因边界：3D-Fit的锚点99%→0%发生在包含无锚点约束UniDock局部优化的后处理阶段；不应单独据此宣称LLM不会满足锚点。模型提交、方法内部优化、共同后处理与额外搜索应分别记录，并统一可见输入和预算，区分能力与工具收益。

原始来源：
3D-Fit：https://arxiv.org/html/2607.18144v1
MolecureAI：https://www.frontiersin.org/journals/pharmacology/articles/10.3389/fphar.2026.1917774/full
ToolMol：https://arxiv.org/html/2605.12784
PROBE：https://arxiv.org/html/2606.00555v3
CIDD正式版：https://proceedings.neurips.cc/paper_files/paper/2025/hash/14391f8ff68b7c51314f7897c581af9c-Abstract-Conference.html
LiFT：https://aclanthology.org/2026.findings-emnlp.301/
DrugHarness：https://arxiv.org/html/2610.23791v1
El Agente：https://arxiv.org/html/2602.04849v2
FLOWR.ROOT：https://www.nature.com/articles/s41467-026-74130-9
'''


def draw(source):
    prs=Presentation();prs.slide_width=Pt(960);prs.slide_height=Pt(540)
    slide=prs.slides.add_slide(prs.slide_layouts[6]);p=Painter(slide)
    for j,sh in enumerate(list(source.shapes)[:3]):
        assert sh.has_text_frame
        x,y,w,h=[getattr(sh,k)/12700 for k in ['left','top','width','height']]
        p.text(sh.text,x,y,w,h,size=9.19,bold=j==0,ink='087D82' if j==0 else C['muted'],align='right' if j==2 else 'left',name=f'preserved-header-{j}')
    p.rect(34.6,36.7,890,.5,'CBD5DE')
    p.text('Research Gap｜从分子提案到可靠的三维设计',34.6,51.8,890,34.6,size=24,bold=True,ink=C['ink'],name='research-gap-title')
    p.text('已有能力、潜在优势与当前应用，共同指向需要验证的下一步。',36,95,888,17,size=11.4,ink=C['muted'],name='logic-intro')

    for i,card in enumerate(CARDS):
        x=35+i*304;w=282;top=127;h=224
        p.rect(x,top,w,h,card['fill']);p.rect(x,top,w,3,card['color'])
        p.text(card['tag'],x+13,top+14,w-26,15,size=10.2,bold=True,ink=card['color'],name=f'point-{i}-label')
        p.text(card['title'],x+13,top+39,w-26,39,size=14.3,bold=True,ink=C['ink'],name=f'point-{i}-headline')
        p.text(card['body1'],x+13,top+88,w-26,49,size=11.7,ink=C['text'],name=f'point-{i}-body1')
        p.text(card['body2'],x+13,top+145,w-26,49,size=11.4,ink=C['text'],name=f'point-{i}-body2')
        p.text(card['evidence'],x+13,top+201,w-26,18,size=9.35,ink=card['color'],name=f'point-{i}-evidence')

    p.rect(35,373,890,83,'EAF4F3')
    p.text('Research Gap｜将需求适配能力转化为可靠的三维设计',49,384,862,21,size=15,bold=True,ink='087D82',name='gap-heading')
    p.text('仍需系统验证：通用LLM能否将多种要求转成有效的口袋内三维构建与编辑，使同一候选同时化学有效、几何合理、适配口袋并满足指定条件。',49,415,862,35,size=12.5,ink=C['ink'],name='gap-statement')
    p.rect(35,477,890,.7,'087D82')
    p.text('MolHands切入点：LLM决定分子图与三维修改；工具执行、检查和反馈。',36,486,888,21,size=12.5,bold=True,ink=C['ink'],name='molhands-entry')
    p.text('评价时分开分析模型设计与后处理，统一可见输入和计算预算，检验实际的联合设计收益。',36,509,888,14,size=10.2,ink=C['muted'],name='attribution-boundary')
    p.text('依据：3D-Fit；MolecureAI；ToolMol；PROBE；CIDD；LiFT；DrugHarness；El Agente。原文与边界说明见备注。',36,528,888,11,size=8.7,ink=C['muted'],name='source-footer')
    for sh in slide.shapes:
        if sh.has_text_frame:sh.text_frame.word_wrap=True
    return slide,p


def main(apply=False):
    data=OUT.read_bytes();digest=sha256(data).hexdigest();prs=Presentation(BytesIO(data))
    targets=[(i,s) for i,s in enumerate(prs.slides) if any(sh.has_text_frame and sh.text.strip() in ['Research Gap','从已有能力，收束到一个可检验的 Research Gap','Research Gap｜从分子提案到可靠的三维设计'] for sh in s.shapes)]
    assert len(targets)==1,targets
    index,target=targets[0]
    new,p=draw(target)
    p.image.save(RUN/'slide-09-preview.png');(RUN/'layout.json').write_text(json.dumps(p.layout,ensure_ascii=False,indent=2))
    if p.issues:raise RuntimeError(p.issues)
    backup=RUN/f'before_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,data)
    target._element.cSld.replace(target._element.cSld.spTree,deepcopy(new._element.cSld.spTree));target.__dict__.pop('shapes',None)
    notes=target.notes_slide;old_notes=notes.notes_text_frame.text
    if '2026-11-16 Research Gap改写：' not in old_notes:notes.notes_text_frame.text=old_notes+NOTES
    patch={str(target.part.partname).lstrip('/'):serialize(target._element),str(notes.part.partname).lstrip('/'):serialize(notes._element)}
    report={'source_sha256':digest,'slide_index':index+1,'slide_count':len(prs.slides),'applied':apply,'layout_issues':p.issues,'modified_parts':list(patch),'cards':CARDS}
    if apply:
        assert OUT.read_bytes()==data,'Current user presentation changed; aborting.'
        stream=BytesIO()
        with ZipFile(BytesIO(data)) as a,ZipFile(stream,'w') as b:
            for info in a.infolist():b.writestr(info,patch.get(info.filename,a.read(info.filename)))
        result=stream.getvalue()
        with ZipFile(BytesIO(data)) as a,ZipFile(BytesIO(result)) as b:
            changed=[n for n in a.namelist() if a.read(n)!=b.read(n)]
            assert set(changed)==set(patch),changed
        check=Presentation(BytesIO(result));assert len(check.slides)==len(prs.slides)
        assert all(sh.text_frame.word_wrap for sh in check.slides[index].shapes if sh.has_text_frame)
        OUT.write_bytes(result);report.update(sha256_after=sha256(result).hexdigest(),changed_parts_verified=changed)
    (RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['source_sha256','slide_index','slide_count','applied','layout_issues','modified_parts']},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');main(parser.parse_args().apply)
