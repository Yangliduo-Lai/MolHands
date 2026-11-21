#!/usr/bin/env python3
"""Replace only the requested methods slide, preserving other ZIP entries bytewise.

All visible text remains editable with native PowerPoint word wrapping.
Detailed user notes and source links are retained in the slide's speaker notes.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

import build_research_deck as typography

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'MolHands.pptx'
RUN = ROOT / 'runs/related-methods-refresh-20261115'
RUN.mkdir(exist_ok=True)

C = {'ink': '142C44', 'text': '273849', 'muted': '617181', 'line': 'DCE3EA',
     'white': 'FFFFFF', 'graph': '6E5792', 'graph_bg': 'F1EDF6',
     'hybrid': '087D82', 'hybrid_bg': 'EAF4F3', 'direct': 'A86C2C',
     'direct_bg': 'FBF2E7', 'trained': '315D86', 'trained_bg': 'EBF1F7'}

ROWS = [
    {'group': 'graph', 'name': 'MolecureAI',
     'decision': '读参考/检索/历史，选策略并提SMILES；筛选反馈→再生成→记忆。',
     'geometry': 'LLM定分子图；外部构象/对接定姿势，PyMOL反馈。',
     'evaluation': 'EGFR / KRAS / BRD4；3靶点闭环与消融，非统一三维生成基准。'},
    {'group': 'graph', 'name': 'AutoLeadDesign',
     'decision': '根据优选片段提出新SMILES；对接筛选后更新片段空间。',
     'geometry': 'LLM设计图；RDKit构象生成，smina搜索口袋姿势。',
     'evaluation': '10口袋＋2靶点案例；比较生成/优化方法的计算表现。'},
    {'group': 'graph', 'name': 'ToolMol',
     'decision': '对父代选择交叉、增删换位点与参数；RDKit执行，遗传算法选择。',
     'geometry': '输出图编辑调用；外部工具/模型处理三维与评价。',
     'evaluation': '3靶点多目标优化；对手含专用模型、遗传搜索与LLM方法。'},
    {'group': 'graph', 'name': 'PROBE',
     'decision': '位点诊断→受控试探→EditManual→迭代；权衡结合评分与成药性。',
     'geometry': '优化已有分子；输出图编辑，不输出三维构象；外部对接。',
     'evaluation': 'CrossDocked 100口袋＋MOAD；比较生成器与LLM，评Dock/QED/SA。'},
    {'group': 'hybrid', 'name': 'CIDD',
     'decision': '读取相互作用报告，分析、反思并提出新SMILES修改。',
     'geometry': '专用3D生成器给起点；外部工具重建与对接。',
     'evaluation': 'CrossDocked 100口袋；多生成器比较＋Pure LLM基线。'},
    {'group': 'hybrid', 'name': 'LiFT',
     'decision': 'LLM提SMILES作化学条件→化学基础模型提取语义。',
     'geometry': '专门训练的Flow Matching模型生成三维配体。',
     'evaluation': 'CrossDocked2020；从头生成及骨架操控；系统包含训练。'},
    {'group': 'hybrid', 'name': 'DrugHarness',
     'decision': '调用科学工具完成流程；审查历史轨迹并归纳/改进技能。',
     'geometry': '混合工具体系，含DiffSBDD等专用生成器。',
     'evaluation': 'MolBench / SMDD＋HPK1前瞻验证；评价框架及技能收益。'},
    {'group': 'direct', 'name': 'El Agente',
     'decision': 'VLM读坐标/视图/测量，选择原子/片段与连接、距离、角度及旋转。',
     'geometry': '几何工具直接编辑XYZ并松弛；无学习型分子生成器。',
     'evaluation': '300分子空间识别＋7类化学案例；未系统评测蛋白口袋SBDD。'},
    {'group': 'direct', 'name': '3D-Fit〔评测〕',
     'decision': '读文本口袋＋锚点/药效团/接触；生成禁工具，直接输出图与坐标。',
     'geometry': 'LLM直接定图＋坐标；评测时统一局部优化。',
     'evaluation': '当前484复合物、5类任务；论文v1内部几何23→30%，PXM 89→88%。'},
    {'group': 'trained', 'name': 'BindGPT',
     'decision': '领域预训练→口袋配对微调→对接奖励REINFORCE更新参数。',
     'geometry': '专门训练的GPT联合生成分子图与三维构象。',
     'evaluation': '对接FT −5.44→RL −8.60，QED降低；对比Pocket2Mol / TargetDiff。'},
    {'group': 'trained', 'name': 'Lingo3DMol',
     'decision': '训练Transformer＋几何模块＋独立非共价相互作用预测器。',
     'geometry': '给定口袋，从头生成新分子图及三维空间位置。',
     'evaluation': '领域训练的三维生成模型；不是现成通用LLM的能力基线。'},
]

GROUPS = [
    ('graph', '通用LLM\n分子图提案\n与图编辑', 4),
    ('hybrid', '通用LLM\n生成协作\n与工作流', 3),
    ('direct', '通用模型\n直接三维\n输出/操作', 2),
    ('trained', '领域训练\n分子语言\n生成模型', 2),
]

SOURCES = [
    ('MolecureAI', 'https://www.frontiersin.org/journals/pharmacology/articles/10.3389/fphar.2026.1917774/full'),
    ('AutoLeadDesign', 'https://arxiv.org/html/2507.13580'),
    ('ToolMol', 'https://arxiv.org/html/2605.12784'),
    ('PROBE v3', 'https://arxiv.org/html/2606.00555v3'),
    ('CIDD 正式论文', 'https://proceedings.neurips.cc/paper_files/paper/2025/hash/14391f8ff68b7c51314f7897c581af9c-Abstract-Conference.html'),
    ('CIDD 早期方法全文', 'https://arxiv.org/html/2503.01376'),
    ('LiFT', 'https://aclanthology.org/2026.findings-emnlp.301/'),
    ('DrugHarness', 'https://arxiv.org/html/2610.23791v1'),
    ('El Agente v2', 'https://arxiv.org/html/2602.04849v2'),
    ('3D-Fit v1', 'https://arxiv.org/html/2607.18144v1'),
    ('3D-Fit 当前固定代码', 'https://github.com/insilicomedicine/bench-3d-fit/tree/7df1d57d75586519a5c219395b38c716d85f2c3e'),
    ('BindGPT §4.2 / Table3', 'https://arxiv.org/pdf/2406.03686'),
    ('Lingo3DMol', 'https://www.nature.com/articles/s42256-023-00775-6'),
]

NOTES = '''用户关注点与本页完整讲解（2026-11-15）

分类依据：LLM实际输出、三维坐标由谁决定、领域训练和专业生成器是否参与。分类不是把LLM与专用模型视为互斥架构；DrugHarness为混合工作流，3D-Fit是benchmark，不是新方法。

一、通用LLM提出分子图或编辑已有图

MolecureAI：参考分子、设计策略、检索记忆、历史评价及性质目标进入上下文。LLM选择策略、提出SMILES、结合多级筛选反馈修改，历史经验进入memory。SMILES是原子与键的字符串，不直接给出口袋三维坐标；构象与对接由外部工具完成，PyMOL供结构反馈。EGFR、KRAS G12C、BRD4三靶点有组件/模型消融及ChemCrow比较。是自建靶点campaign评估，不宜笼统写“没有benchmark”或“只做流程安排”；亦不足以据此证明在统一3D生成benchmark上超过SOTA。记忆模块的单独收益尚未显著。

AutoLeadDesign：不依赖专门训练的3D分子生成器。LLM根据高分片段提出SMILES，RDKit ETKDG生成构象，smina对接反馈更新片段空间。10口袋及PRMT5/PLpro案例。其SMILES/片段设计与MolHands希望直接在口袋里编辑三维结构的职责不同。原文写CrossDocked2022，不擅改成CrossDocked2020处理版。

ToolMol：对已有父代分子进行优化，不是从空口袋逐原子搭建。LLM实质决定交叉、增删/替换基团的位点和参数，RDKit执行图编辑，遗传算法维护群体与多目标选择。调用工具不等于LLM没有设计；模型输出的是编辑动作而非直接坐标。c-MET、BRD4、ACAA1三靶点；比较包含专用SBDD模型、图遗传搜索和其他LLM方法，不能只称对手全是3D专用模型。外部Boltz-2等参与结构/性质评价，部分候选进一步ABFE；计算评价不等于药效。

PROBE：主要优化已有候选。SBDD希望同时改善结合评分与成药性，二者可能冲突。例如填充口袋的较大疏水基团可能改善对接，但尺寸、极性或复杂度变化损害QED/SA。方法先构建位点/相互作用/碰撞/空腔诊断，再用受控小编辑探测该口袋对不同修改的反应，将结果归纳为EditManual，随后多代理多目标迭代。LLM提出Grow/Replace/Delete与片段语义要求，装配引擎执行。Appendix E明确不输出三维构象，只报告Vina Dock，不能把它当作原位三维生成评测。
PROBE数据：CrossDocked100测试口袋，另Binding MOAD。主实验从TAGMol/MolCRAFT/MolJO候选起步，另有随机初始化。对手包括Pocket2Mol、TAGMol、MolCRAFT、MolJO、DecompDiff等生成路线与MOLLM/CIDD/LIDDIA等LLM方案；不意味着所有方法在每个设置都同任务同预算。成功定义为Dock < −8.18、QED > .25、归一化SA > .59，非3D-Fit joint。作者做预算和best-of-n比较。NeurIPS2026接收目前仅核到作者声明，不作为独立确认。

二、通用LLM与专用生成器/工具体系协作

CIDD：专门训练的3D分子生成模型提供口袋条件初始候选，LLM读取PLIP相互作用和片段信息，分析关键接触、反思并提出分子SMILES修改；随后工具重建、对接与评价。CrossDocked100口袋；比较Pocket2Mol、TargetDiff、DecompDiff、TAGMol、DrugGPS、MolCRAFT、IPDiff等。Pure LLM for SBDD实验表明纯LLM提案与专用三维协作有差距，应谨慎将其解释为特定输入/表示设置下空间信息利用不足，而非证明所有LLM不懂三维。正式NeurIPS2025与早期arXiv版本不混引数值。

LiFT：通用LLM生成目标相关SMILES作为中间化学条件→化学基础模型SMI-TED提语义→训练过的Flow Matching生成器经语义投影与SCDR引导产生3D配体。LLM的SMILES不是最终三维候选。CrossDocked2020，从头生成与骨架任务。动机为化学先验和三维几何生成互补；不能把整个框架写成零额外训练，免进一步微调只限支持的操控设置。

DrugHarness：不是新的分子生成模型，而是科学执行与技能演化的LLM harness。Scientific Execution组织专业工具与候选证据；Skill Evolution从执行轨迹归纳技能，经审查后供后续任务使用。混用图编辑及DiffSBDD、FlowMol3、AutoFragDiff、REINVENT等专用生成器。MolBench/SMDD-Bench、技能消融与人工执行的HPK1前瞻实验；框架收益不能等同LLM自身直接三维构建能力。

三、通用模型直接三维输出或操作

El Agente Estructural：多模态模型读取XYZ、PyMOL图像、缩放/视图及距离/角度/二面角测量，决定原子/片段替换、连接和几何操作。自建工具执行，受限xTB/GFN-FF松弛；PyMOL主要显示，不应说全部编辑都由PyMOL原生命令完成。不依赖学习型分子生成器，也允许SMILES转XYZ、模板与检索路径。实验为300个GeomConf分子的图像邻接识别测试及7类一般分子/金属配合物/反应结构案例；不是7类蛋白口袋SBDD任务，未提供系统SBDD SOTA比较。

3D-Fit：评测通用LLM根据文本口袋和空间条件，直接输出原子类型、形式电荷、键和三维坐标。生成阶段禁外部工具，无多模态实验。当前固定代码0.2.0、commit7df1d57含CrossDocked204＋PLINDER280=484复合物，5种配置最多派生2420任务实例（非2420独立结构）；每例一组锚点、1个药效团点、1个残基接触。论文v1为948/505复合物、四组主表，不能直接与当前数据混算。
3D-Fit任务：Pocket-only测分子内部几何及口袋适配；Pocket+Anchor给元素/坐标/容差，测位置条件；Pocket+Pharmacophore给化学功能与目标点；Pocket+Interaction给接触类型和蛋白残基；All共同满足。原子锚点检查不等于完整固定片段键图。
3D-Fit v1 CrossDocked关键结果（提交→统一局部优化）：
内部几何：GPT-5.5 23%→30%；PocketXMol 89%→88%。
蛋白–配体检查：GPT-5.5 6%→99%；PocketXMol 91%→93%。
UniDock：GPT-5.5 +19→−6.5；PocketXMol −6.3→−8.2。
锚点（Table2）：GPT-5.5 99%→0%；PocketXMol 90%→15%。
药效团（Table3）：GPT-5.5 99%→99%；MolSnapper 91%→91%。
前三项来自pocket-only，后两项为各自条件任务。连续评分为可评分样本中位数，kcal/mol；不能跨任务拼成联合率。结论：显式条件可遵循，原始几何与口袋适配有差距，无约束优化可能破坏已有位置条件。详细任务/数值保留在原有后页，未改动这些页。

四、领域训练的分子语言模型

BindGPT：专门训练的分子语言模型，不是现成通用LLM。大规模三维分子/口袋预训练→口袋配对监督微调→外部对接奖励的REINFORCE更新。联合输出分子图和三维。表3的对接结合能由QVINA计算，不应命名为原位Vina Score，也不能确认与本项目Dock命令完全相同。
BindGPT原文表3（对接评分↓ / QED↑ / 归一化SA↑）：
Pocket2Mol：−7.15 / .57 / .75。
TargetDiff：−7.80 / .48 / .58。
BindGPT-FT：−5.44 / .50 / .78。
BindGPT-RFT：−7.24 / .48 / .74。
BindGPT-RL：−8.60 / .43 / .84。
只微调模型没有赢该对接指标，强化学习带来较大对接收益，同时QED下降；应讨论多指标权衡，不能概括所有药物设计质量均提升。

Lingo3DMol：给定蛋白口袋，从头生成分子图与三维位置。专门训练的Transformer结合几何深度学习，使用片段表示及局部/全局坐标，另训练非共价作用预测模型；属于领域生成模型，不是未经领域适配的通用LLM。

术语：SMILES是原子与化学键的字符串；RDKit是分子图编辑/化学计算工具；XYZ是元素和三维坐标；QED、SA是类药性及合成易度的计算代理，非临床成药性证明。
'''


def color(c):
    return RGBColor.from_string(c.lstrip('#'))


def serialize(element):
    return etree.tostring(element, encoding='UTF-8', xml_declaration=True, standalone=True)


class Painter:
    def __init__(self, slide):
        self.slide = slide
        self.scale = 2
        self.image = Image.new('RGB',(1920,1080),'white')
        self.draw = ImageDraw.Draw(self.image)
        self.layout = []
        self.issues = []

    def rect(self,x,y,w,h,fill):
        sh = self.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,Pt(x),Pt(y),Pt(w),Pt(h))
        sh.fill.solid(); sh.fill.fore_color.rgb=color(fill);sh.line.fill.background()
        sh._element.spPr.append(OxmlElement('a:effectLst'))
        self.draw.rectangle((x*2,y*2,(x+w)*2,(y+h)*2),fill='#'+fill)
        return sh

    def text(self,text,x,y,w,h,size=10.2,bold=False,ink=C['text'],align='left',middle=False,name=None):
        sh=self.slide.shapes.add_textbox(Pt(x),Pt(y),Pt(w),Pt(h))
        sh.name=name or text[:30]
        tf=sh.text_frame;tf.clear();tf.word_wrap=True;tf.auto_size=MSO_AUTO_SIZE.NONE
        tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
        tf.vertical_anchor=MSO_ANCHOR.MIDDLE if middle else MSO_ANCHOR.TOP
        sh._element.spPr.append(OxmlElement('a:effectLst'))
        leading=size*1.15
        paras=text.split('\n')
        lines=[]
        for i,t in enumerate(paras):
            p=tf.paragraphs[0] if i==0 else tf.add_paragraph()
            p.alignment={'left':PP_ALIGN.LEFT,'center':PP_ALIGN.CENTER,'right':PP_ALIGN.RIGHT}[align]
            p.line_spacing=Pt(leading);p.space_before=p.space_after=Pt(0)
            pp=p._p.get_or_add_pPr()
            pp.set('hangingPunct','0');pp.set('eaLnBrk','1');pp.set('latinLnBrk','0')
            muted=False
            pieces=[]
            for ch in t:
                if ch=='〔':muted=True
                col=C['muted'] if muted else ink
                if pieces and pieces[-1][1]==col:pieces[-1][0]+=ch
                else:pieces.append([ch,col])
                if ch=='〕':muted=False
            for value,col in pieces:
                r=p.add_run();r.text=value;r.font.name='Arial';r.font.size=Pt(size)
                r.font.bold=bold;r.font.color.rgb=color(col)
                rp=r._r.get_or_add_rPr();rp.set('lang','zh-CN');rp.set('dirty','0')
                rp.set('noProof','1')
                for tag,face in [('a:ea','Heiti SC'),('a:latin','Arial')]:
                    el=rp.find('{http://schemas.openxmlformats.org/drawingml/2006/main}'+tag.split(':')[1])
                    if el is None:el=OxmlElement(tag);rp.append(el)
                    el.set('typeface',face)
            lines.extend(typography.wrap(t,size,w/72*.97,bold))
        used=len(lines)*leading
        if used>h+1:self.issues.append({'text':text,'used':used,'h':h})
        yy=y+((h-used)/2 if middle else 0)
        for line in lines:
            line_width=sum(typography.measure(t,size,b) for t,b in line)*72/typography.SCALE
            xx=x if align=='left' else x+(w-line_width)/2 if align=='center' else x+w-line_width
            muted=False
            for t,strong in line:
                for chunk,ea in typography.language_runs(t):
                    # Preview uses the same font metrics; native text handles wrapping itself.
                    font=typography.face(size,strong,ea)
                    # Original font cache uses 150 px/in; raster preview is 144 px/in.
                    from PIL import ImageFont
                    font=ImageFont.truetype(typography.FONT_FILES[(ea,strong)],round(size*2))
                    self.draw.text((xx*2,(yy+size*.88)*2),chunk,font=font,fill='#'+ink,anchor='ls')
                    xx+=font.getlength(chunk)/2
            yy+=leading
        self.layout.append({'name':sh.name,'text':text,'x':x,'y':y,'w':w,'h':h,'size':size,'lines':len(lines),'used':used})
        return sh


def build_slide(source):
    temp=Presentation();temp.slide_width=Pt(960);temp.slide_height=Pt(540)
    s=temp.slides.add_slide(temp.slide_layouts[6])
    # Retain the current brand/chapter/page furniture. No deck-wide renumbering.
    for sh in list(source.shapes)[:4]:
        s.shapes._spTree.insert_element_before(deepcopy(sh._element),'p:extLst')
    painter=Painter(s)
    # Preview the preserved header using its current content.
    for sh in list(source.shapes)[:3]:
        if sh.has_text_frame:
            x,y,w,h=[getattr(sh,k)/12700 for k in ['left','top','width','height']]
            painter.draw.text((x*2,(y+8)*2),sh.text,font=typography.face(9.2,False,False),fill='#617181')
    painter.draw.line((69,73,1848,73),fill='#CBD5DE',width=1)
    painter.text('现有方法：LLM 负责什么，三维结构由谁决定？',34.6,51.8,889,34.6,size=23,bold=True,ink=C['ink'])
    painter.text('传统参照：分子库/片段→构象与对接→筛选；TargetDiff / DiffSBDD / PocketXMol 学习口袋条件三维生成。',36,95,888,16,size=10.3,ink=C['muted'])

    widths=[65,111,232,210,272]
    x0,y0=35,119
    header_h=25
    headings=['路线','工作','模型决定什么 / 怎样迭代？','输出与三维结构由谁完成？','任务、评测与结果边界']
    xx=x0
    for j,(w,t) in enumerate(zip(widths,headings)):
        painter.rect(xx,y0,w,header_h,C['ink'])
        painter.text(t,xx+7,y0+6,w-14,15,size=10.3,bold=True,ink=C['white'])
        xx+=w

    # Determine row heights using typography only, without hard-wrapping native text.
    size=10.0
    heights=[]
    for row in ROWS:
        values=[row['name'],row['decision'],row['geometry'],row['evaluation']]
        counts=[len(typography.wrap(v,10.3 if j==0 else size,(w-14)/72*.97,j==0)) for j,(v,w) in enumerate(zip(values,widths[1:]))]
        heights.append(max(29.0,max(counts)*size*1.15+7))
    available=348
    if sum(heights)>available:
        raise RuntimeError(f'Rows need {sum(heights):.1f}pt, available {available}pt: {heights}')
    extra=(available-sum(heights))/len(heights)
    heights=[h+extra for h in heights]
    yy=y0+header_h
    for i,(row,h) in enumerate(zip(ROWS,heights)):
        xx=x0+widths[0]
        fill='F6F8FA' if i%2==0 else 'FFFFFF'
        painter.rect(xx,yy,sum(widths[1:]),h,fill)
        painter.rect(xx,yy,3,h,C[row['group']])
        for j,(key,w) in enumerate(zip(['name','decision','geometry','evaluation'],widths[1:])):
            painter.text(row[key],xx+7,yy+4,w-14,h-7,size=10.3 if j==0 else size,
                         bold=j==0,ink=C[row['group']] if j==0 else C['text'],middle=True,
                         name=f"methods-{i:02d}-{key}")
            xx+=w
        painter.rect(x0+widths[0],yy+h-.5,sum(widths[1:]),.5,C['line'])
        yy+=h
    start=0;yy=y0+header_h
    for key,label,count in GROUPS:
        hh=sum(heights[start:start+count])
        painter.rect(x0,yy,widths[0],hh,C[key+'_bg'])
        painter.text(label,x0+5,yy+4,widths[0]-10,hh-8,size=10.1,bold=True,ink=C[key],align='center',middle=True)
        painter.rect(x0,yy+hh-.5,widths[0],.5,C['line'])
        yy+=hh;start+=count
    painter.text('SMILES〔分子图字符串〕 · RDKit〔化学图编辑库〕 · XYZ〔原子坐标〕 · QED / SA〔类药性 / 合成易度代理〕',36,499,888,12,size=8.7,ink=C['muted'])
    painter.text('3D-Fit 是评测工作；显式条件可遵循，几何/口袋适配仍有差距。完整任务与结果见后页；详细流程、数值及来源见本页备注。',36,516,888,12,size=8.9,ink=C['muted'])
    for shape in s.shapes:
        if shape.has_text_frame:shape.text_frame.word_wrap=True
    return s,painter,heights


def main(apply=False):
    original=OUT.read_bytes();before=sha256(original).hexdigest()
    prs=Presentation(BytesIO(original))
    matches=[(i,s) for i,s in enumerate(prs.slides) if any(sh.has_text_frame and sh.text.strip()=='路线 B｜通用 LLM' for sh in s.shapes)]
    if len(matches)!=1:raise RuntimeError(f'Expected one original methods slide, got {len(matches)}')
    idx,target=matches[0]
    new_slide,painter,heights=build_slide(target)
    painter.image.save(RUN/'slide-07-preview.png')
    (RUN/'slide-07-layout.json').write_text(json.dumps(painter.layout,ensure_ascii=False,indent=2))
    if painter.issues:raise RuntimeError(painter.issues)
    sp_tree=target._element.cSld.spTree
    target._element.cSld.replace(sp_tree,deepcopy(new_slide._element.cSld.spTree))
    target.__dict__.pop('shapes',None)
    slide_path=str(target.part.partname).lstrip('/')
    notes_slide=target.notes_slide
    notes_path=str(notes_slide.part.partname).lstrip('/')
    notes_slide.notes_text_frame.text=NOTES+'\n\n原始来源：\n'+'\n'.join(f'{name}\n{url}' for name,url in SOURCES)
    replacements={slide_path:serialize(target._element),notes_path:serialize(notes_slide._element)}
    for k,v in replacements.items():(RUN/(Path(k).name+'.xml')).write_bytes(v)
    backup=RUN/f'before_{before[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr('MolHands.pptx',original)
    report={'source_sha256':before,'slide_index':idx+1,'slide_count':len(prs.slides),
            'row_count':len(ROWS),'font_pt':10,'word_wrap':True,'row_heights_pt':heights,
            'modified_parts':list(replacements),'applied':apply,'preview_issues':painter.issues,
            'preserve_other_parts_bytewise':True,'sources':SOURCES,'rows':ROWS}
    if apply:
        assert OUT.read_bytes()==original,'Source changed during build; aborting.'
        stream=BytesIO()
        with ZipFile(BytesIO(original)) as src,ZipFile(stream,'w') as dst:
            for info in src.infolist():dst.writestr(info,replacements.get(info.filename,src.read(info.filename)))
        updated=stream.getvalue()
        with ZipFile(BytesIO(original)) as a,ZipFile(BytesIO(updated)) as b:
            changed=[n for n in a.namelist() if a.read(n)!=b.read(n)]
            assert set(changed)==set(replacements),changed
        check=Presentation(BytesIO(updated))
        assert len(check.slides)==len(prs.slides)
        assert all(sh.text_frame.word_wrap for sh in check.slides[idx].shapes if sh.has_text_frame)
        OUT.write_bytes(updated)
        report['sha256_after']=sha256(updated).hexdigest()
        report['changed_parts_verified']=changed
    (RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['source_sha256','slide_index','slide_count','row_count','modified_parts','applied','preview_issues']},ensure_ascii=False,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true')
    main(p.parse_args().apply)
