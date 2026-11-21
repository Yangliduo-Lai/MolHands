#!/usr/bin/env python3
"""Apply the user's five-route comparison selection to the current slide only."""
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
RUN=ROOT/'runs/comparison-five-routes-20261117'
RUN.mkdir(exist_ok=True)

ROWS=[
    {'name':'通用LLM〔裸模型〕','role':'基础对照','color':'617181','height':56,
     'description':'固定一个通用LLM，接收口袋与条件，直接输出分子图及三维坐标。',
     'methods':'具体设置：3D-Fit式直接生成基线〔无工具、无额外领域训练〕。'},
    {'name':'LLM生成SMILES','role':'分子图层面的设计','color':'315D86','height':60,
     'description':'LLM提出SMILES〔分子图字符串〕，外部构象生成与对接负责三维摆放。',
     'methods':'代表：MolecureAI / AutoLeadDesign〔SMILES闭环设计〕。'},
    {'name':'LLM直接三维改造','role':'三维操作与反馈','color':'087D82','height':66,
     'description':'LLM选择原子、片段和几何操作，工具直接编辑三维结构，再观察并修改。',
     'methods':'代表：El Agente Estructural〔原报告主要为一般化学案例，需适配蛋白口袋〕。'},
    {'name':'专用模型＋LLM调度','role':'调用专用model pipeline','color':'6E5792','height':66,
     'description':'LLM选择并组织专用模型pipeline，三维候选由专用生成模型产生。',
     'methods':'代表：DrugHarness〔工具体系包含DiffSBDD等专用生成器〕。'},
    {'name':'Transformer领域训练／微调','role':'需要领域训练的强方法','color':'96612A','height':74,
     'description':'以Transformer学习口袋条件生成，通过领域训练、微调或强化学习提升能力。',
     'methods':'代表：BindGPT〔分子预训练→口袋微调→RL〕；Lingo3DMol〔专门训练的Transformer〕。'},
]

NOTES='''

2026-11-17比较方案更新：以用户明确选择的五类路线为准，替代前版按Pocket/Anchor或三类比较角色组织的主对手名单。

本页仅确定一条裸通用LLM基线和四类候选方法路线，代表论文不是已经在MolHands统一协议下重现的SOTA排名。裸LLM固定一个模型版本；其他路线最终对比需说明输入、输出、工具和领域训练的边界。旧页列出的MolSnapper/PocketXMol主名单不再是本页的选择结构。

1. 裸通用LLM：按3D-Fit的文本口袋和条件设置，直接输出原子、键、形式电荷与三维坐标。生成时不用外部工具、不调用专用分子生成器、不额外做领域训练；任务提示和输出格式仍然必要。“什么都不加”不解释为不给任务说明。最终统一评价不属于生成时的额外工具。

2. LLM生成SMILES：以MolecureAI/AutoLeadDesign为代表，LLM提出或修改分子图，外部构象生成和对接承担三维形状与结合摆放。MolecureAI还包括策略、检索、反馈与记忆；AutoLeadDesign包括片段空间与对接反馈。不能只运行一段简单SMILES提示便声称已复现完整原框架。需核查可执行材料，并将论文复现、适配版本和仅参考其路线的控制基线分别标明。

3. LLM直接三维改造：以El Agente Estructural为代表，模型选择原子/片段替换、连接、距离/角度/扭转等动作，自建几何工具执行，PyMOL提供观察，xTB/GFN-FF用于受限松弛。原报告包括300个分子的空间理解测试和7类一般化学案例，非系统蛋白口袋SBDD评测。纳入本任务需要适配蛋白口袋和三维配体文件；如果使用图像，需单列观察输入，不能把视觉差异全部归因于编辑机制。该路线可用于构建/编辑，不等于只能优化已有完整分子，具体起点需按任务定义。

4. 专用模型+LLM调度：以DrugHarness为代表，比较LLM选择、调用与组织专业生成/评价工具的工作方式，其工具表含DiffSBDD、FlowMol3、AutoFragDiff、REINVENT等专用生成器。DrugHarness还有图编辑、检索、代码执行和技能演化，不能说整个原系统只有调度能力。如果实验限制LLM仅调用指定专用model pipeline，应明确这是受限调度设置，不把它冒充完整原框架。CIDD中LLM还做化学修改和反思，因此本页未把它简化成纯调度代表。

5. Transformer领域训练/微调：BindGPT先做分子/口袋预训练，再进行口袋条件监督微调和评分驱动RL，直接生成图与三维结构；训练包括额外领域数据。Lingo3DMol是专门训练的分子Transformer、几何模块和非共价作用预测器，非现成通用LLM只做一次微调。本页用“领域训练/微调”作更准确的家族名称，保留用户要比较Transformer微调方法的意图。
复现状态截至2026-11-17：BindGPT官方项目页仍把代码标为Coming Soon，公开预训练模型不自动等于FT/RL口袋检查点可用；纳入具体BindGPT变体之前必须核验实现与权重。Lingo3DMol官方代码有推理入口及生成器/接触模型权重链接；本轮只核查材料，未运行。裸LLM与领域训练模型比较时应单列额外训练，不能把训练收益归为工具交互收益。

评价边界：统一任务许可输入与最终评价。图生成、已有分子优化、片段设计不同起点分别比较；工具、采样与后处理预算完整记录。各方法不一定支持完整3D-Fit All，未支持任务不伪造结果或额外泄漏参考配体。公开原论文数值仅作背景，正式比较需统一协议。未在本轮运行任何新模型。

原始来源：
3D-Fit：https://arxiv.org/html/2607.18144v1
MolecureAI：https://www.frontiersin.org/journals/pharmacology/articles/10.3389/fphar.2026.1917774/full
AutoLeadDesign：https://arxiv.org/html/2507.13580
El Agente：https://arxiv.org/html/2602.04849v2
DrugHarness（Table6工具表）：https://arxiv.org/html/2610.23791v1
BindGPT官方项目与训练说明：https://bindgpt.github.io/
BindGPT论文：https://arxiv.org/abs/2406.03686
Lingo3DMol：https://www.nature.com/articles/s42256-023-00775-6
Lingo3DMol官方代码/权重：https://github.com/stonewiseAIDrugDesign/Lingo3DMol
'''


def build(source):
    prs=Presentation();prs.slide_width=Pt(960);prs.slide_height=Pt(540)
    s=prs.slides.add_slide(prs.slide_layouts[6]);p=Painter(s)
    for j,sh in enumerate(list(source.shapes)[:3]):
        x,y,w,h=[getattr(sh,k)/12700 for k in ['left','top','width','height']]
        p.text(sh.text,x,y,w,h,size=9.2,bold=j==0,ink='087D82' if j==0 else C['muted'],
               align='right' if j==2 else 'left',name=f'preserved-header-{j}')
    p.rect(35,36.7,890,.5,'CBD5DE')
    p.text('比较方案：按五类方法路线选择对手',35,54,890,36,size=24,bold=True,ink=C['ink'],name='comparison-title')
    top=113;head=29;widths=[220,670];x=35
    for i,(t,w) in enumerate(zip(['方法路线','方法描述与代表方法'],widths)):
        p.rect(x,top,w,head,C['ink'])
        p.text(t,x+12,top+7,w-24,18,size=12,bold=True,ink=C['white'],name=f'column-{i}');x+=w
    y=top+head
    for i,row in enumerate(ROWS):
        h=row['height'];p.rect(35,y,890,h,'F3F6F8' if i%2==0 else 'FFFFFF');p.rect(35,y,3,h,row['color'])
        p.text(row['name'],47,y+9,196,33,size=13.1,bold=True,ink=C['ink'],name=f'method-{i}')
        p.text(row['role'],47,y+40,196,h-43,size=10.1,ink=row['color'],name=f'role-{i}')
        p.text(row['description'],267,y+9,646,22,size=12.5,ink=C['text'],name=f'description-{i}')
        p.text(row['methods'],267,y+34,646,h-36,size=11.7,bold=True,ink=row['color'],name=f'representative-{i}')
        p.rect(35,y+h-.5,890,.5,'DCE3EA');y+=h
    assert y==464,y
    p.text('一条裸LLM基础对照＋四类方法路线；代表论文需按相同任务适配与复评，复现材料在运行前核验。',36,472,888,16,
           size=10.6,ink=C['muted'],name='comparison-scope')
    p.rect(35,493,890,.7,'087D82')
    p.text('比较重点：分子设计由通用LLM、三维工具、专用生成器，还是领域训练后的模型承担。',36,500,888,18,
           size=11.8,bold=True,ink=C['ink'],name='comparison-takeaway')
    p.text('依据：3D-Fit；MolecureAI；AutoLeadDesign；El Agente；DrugHarness；BindGPT；Lingo3DMol。原文见备注。',36,523,888,12,
           size=8.5,ink=C['muted'],name='comparison-sources')
    for sh in s.shapes:
        if sh.has_text_frame:sh.text_frame.word_wrap=True
    return s,p


def main(apply=False):
    original=OUT.read_bytes();digest=sha256(original).hexdigest();prs=Presentation(BytesIO(original))
    targets=[(i,s) for i,s in enumerate(prs.slides) if any(sh.has_text_frame and (sh.name=='comparison-title' or sh.text.startswith('比较方案：')) for sh in s.shapes)]
    assert len(targets)==1,targets
    ix,target=targets[0];new,p=build(target)
    p.image.save(RUN/'comparison-preview.png');(RUN/'layout.json').write_text(json.dumps(p.layout,ensure_ascii=False,indent=2))
    assert not p.issues,p.issues
    backup=RUN/f'before_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,original)
    target._element.cSld.replace(target._element.cSld.spTree,deepcopy(new._element.cSld.spTree));target.__dict__.pop('shapes',None)
    notes=target.notes_slide
    if '2026-11-17比较方案更新：以用户明确选择的五类路线为准' not in notes.notes_text_frame.text:
        notes.notes_text_frame.text+=NOTES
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
