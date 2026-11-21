#!/usr/bin/env python3
"""Explicitly authorized 2026-11-15 research-story rebuild; one PPT output.

The new narrative is authored here. Historical slide JSON is not a source.
The latest user-edited deck is snapshotted before the single deliverable changes.
"""
import argparse
import hashlib
import io
import json
import math
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

import build_research_deck as old

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/research-rebuild-20261115'
OUT = ROOT / 'MolHands.pptx'
DATE = '2026-11-15'
C = old.C
W, H = old.W, old.H
PAPER = 'https://arxiv.org/html/2607.18144v1'
COMMIT = '7df1d57d75586519a5c219395b38c716d85f2c3e'
BENCH = f'https://github.com/insilicomedicine/bench-3d-fit/tree/{COMMIT}'
SOURCES = {
 'fit': ('3D-Fit · arXiv v1', PAPER),
 'bench': ('3D-Fit · 固定代码 v0.2.0', BENCH),
 'pxm': ('PocketXMol · Cell 2026 / 官方实现', 'https://github.com/pengxingang/PocketXMol'),
 'diff': ('DiffSBDD · Nature Computational Science 2024', 'https://doi.org/10.1038/s43588-024-00737-x'),
 'td': ('TargetDiff · ICLR 2023', 'https://arxiv.org/html/2303.03543v1'),
 'molecure': ('MolecureAI · 2026', 'https://www.frontiersin.org/journals/pharmacology/articles/10.3389/fphar.2026.1917774/full'),
 'toolmol': ('ToolMol · 2026 预印本', 'https://arxiv.org/html/2605.12784v1'),
 'cidd': ('CIDD · NeurIPS 2025', 'https://proceedings.neurips.cc/paper_files/paper/2025/hash/14391f8ff68b7c51314f7897c581af9c-Abstract-Conference.html'),
 'agente': ('El Agente Estructural · 2026', 'https://arxiv.org/html/2602.04849v2'),
 'pb': ('PoseBusters · Chemical Science 2024', 'https://pmc.ncbi.nlm.nih.gov/articles/PMC10901501/'),
 'gold': ('GOLD · 官方约束接口', 'https://downloads.ccdc.cam.ac.uk/documentation/API/descriptive_docs/docking.html'),
 'lddm': ('LDDM · 官方实现', 'https://github.com/LPDI-EPFL/lddm'),
 'pilot': ('本地开发试验 · 原始记录核验', str(ROOT / 'runs/research-deck-20261114/pilot_evidence.json')),
 'audit': ('固定数据与指标源码核验', str(ROOT / 'runs/research-deck-20261114/benchmark_evidence.json')),
}


def wrap_without_leading_punctuation(text, size, width, bold=False):
    """Keep Chinese closing punctuation attached to the preceding token."""
    tokens=[]
    for token,strong in old.styled_tokens(text,bold):
        if token and token[0] in '，。；：？！、）〕】”’' and tokens and tokens[-1][0]!='\n':
            previous,previous_strong=tokens[-1]
            tokens[-1]=(previous+token,previous_strong)
        else: tokens.append((token,strong))
    lines=[];line=[];length=0;limit=width*old.SCALE
    def finish():
        nonlocal line,length
        while line and line[-1][0].isspace():line.pop()
        lines.append(line);line=[];length=0
    for token,strong in tokens:
        if token=='\n':finish();continue
        pieces=list(token) if old.measure(token,size,strong)>limit else [token]
        for part in pieces:
            advance=old.measure(part,size,strong)
            if line and length+advance>limit:finish()
            if not line and part.isspace():continue
            if line and line[-1][1]==strong:line[-1]=(line[-1][0]+part,strong)
            else:line.append((part,strong))
            length+=advance
    if line or not lines:finish()
    return lines


old.wrap=wrap_without_leading_punctuation


class Page(old.Canvas):
    """Native text with muted computer-science explanations in 〔brackets〕."""
    def text(self, text, x, y, w, h, size=14, bold=False, color=C['text'],
             align='left', min_size=None, line_height=1.24):
        min_size = size if min_size is None else min_size
        # A little reserve accommodates differences between the preview and Office.
        lines = old.wrap(text, size, w * .985, bold)
        while len(lines) * size / 72 * line_height > h + .01 and size > min_size:
            size = max(min_size, size - .25)
            lines = old.wrap(text, size, w * .985, bold)
        used = len(lines) * size / 72 * line_height
        if used > h + .025:
            self.issues.append(f'text overflow {used:.3f}>{h:.3f}: {str(text)[:90]}')
        box = self.slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = box.text_frame
        tf.clear(); tf.word_wrap = False; tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.TOP
        bracket = 0
        for i, spans in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = {'left': PP_ALIGN.LEFT, 'center': PP_ALIGN.CENTER, 'right': PP_ALIGN.RIGHT}[align]
            p.space_before = p.space_after = Pt(0)
            p.line_spacing = Pt(size * line_height)
            width = sum(old.measure(t, size, b) for t, b in spans)
            px = x * old.SCALE if align == 'left' else (x+w)*old.SCALE-width if align == 'right' else (x+w/2)*old.SCALE-width/2
            baseline = (y + i*size/72*line_height + size/72*.88)*old.SCALE
            for text_span, strong in spans:
                groups = []
                for char in text_span:
                    if char == '〔': bracket += 1
                    muted = bracket > 0
                    if groups and groups[-1][1] == muted: groups[-1][0] += char
                    else: groups.append([char, muted])
                    if char == '〕': bracket = max(0, bracket-1)
                for content, muted in groups:
                    ink = C['muted'] if muted else color
                    r = p.add_run(); r.text = content
                    r.font.name = old.FONT; r.font.size = Pt(size); r.font.bold = strong
                    r.font.color.rgb = old.rgb(ink)
                    ea = OxmlElement('a:ea'); ea.set('typeface', old.EA_FONT); r._r.get_or_add_rPr().append(ea)
                    for part, is_ea in old.language_runs(content):
                        font = old.face(size, strong, is_ea)
                        self.draw.text((px, baseline), part, font=font, fill=ink, anchor='ls')
                        px += font.getlength(part)
        self.layout.append({'kind':'text', 'text':str(text), 'x':x, 'y':y, 'w':w, 'h':h, 'font_pt':size, 'lines':len(lines)})
        return used

    def header(self, title, chapter, subtitle=None):
        self.text('MOLHANDS', .48, .23, 1.4, .18, size=9.2, bold=True, color=C['teal'])
        self.text(chapter, 2.05, .23, 9.2, .18, size=9.2, color=C['muted'])
        self.text(f'{self.index:02d} / {self.total:02d}', 11.9, .23, .93, .18, size=9.2, color=C['muted'], align='right')
        self.line(.48, .51, 12.85, .51, C['line'])
        self.text(title, .48, .72, 12.35, .48, size=24, bold=True, color=C['ink'])
        if subtitle: self.text(subtitle, .49, 1.27, 12.31, .3, size=11.5, color=C['muted'])

    def head(self, title, x, y, w, size=14.5):
        self.text(title, x, y, w, .31, size=size, bold=True, color=C['ink'])
        self.line(x, y+.41, x+w, y+.41, C['line'])

    def para(self, text, x, y, w, size=13.5, gap=.1):
        cursor=y
        for t in ([text] if isinstance(text,str) else text):
            used=len(old.wrap(t,size,w*.985))*size/72*1.24
            self.text(t,x,cursor,w,used+.01,size=size)
            cursor+=used+gap
        return cursor

    def band(self, text, y=6.72, size=13.1):
        self.line(.49,y-.13,12.84,y-.13,C['teal'],.9)
        self.text(text,.5,y,12.29,.48,size=size,bold=True,color=C['ink'])

    def table(self, headers, rows, x, y, w, widths, size=12.5, row_min=.47,
              emphasis=(), statuses=None):
        widths=[w*a/sum(widths) for a in widths]
        hh=max(.44,max(len(old.wrap(t,12.1,ww-.22,True))*12.1/72*1.22+.17 for t,ww in zip(headers,widths)))
        xx=x
        for t,ww in zip(headers,widths):
            self.rect(xx,y,ww,hh,C['ink'])
            self.text(t,xx+.11,y+.08,ww-.22,hh-.11,size=12.1,bold=True,color=C['white'],line_height=1.22)
            xx+=ww
        yy=y+hh
        for i,row in enumerate(rows):
            rh=max(row_min,max(len(old.wrap(str(t),size,ww-.22,j==0))*size/72*1.24+.18 for j,(t,ww) in enumerate(zip(row,widths))))
            if i in emphasis:self.rect(x,yy,w,rh,C['teal_shade'])
            elif i%2==0:self.rect(x,yy,w,rh,C['shade'])
            xx=x
            for j,(t,ww) in enumerate(zip(row,widths)):
                col=(statuses or {}).get(str(t),C['text'])
                self.text(str(t),xx+.11,yy+.08,ww-.22,rh-.12,size=size,bold=j==0,color=col)
                xx+=ww
            self.line(x,yy+rh,x+w,yy+rh,C['light_line'],.45)
            yy+=rh
        self.layout.append({'kind':'table_extent','x':x,'y':y,'w':w,'h':yy-y})
        if yy>6.6:self.issues.append(f'table extends below body: {yy:.3f}')
        return yy

    def node(self,n,title,body,x,y,w,h=1.5):
        self.rect(x,y,w,h,C['white'],C['line'])
        self.rect(x,y,.035,h,C['teal'])
        self.text(n,x+.13,y+.13,.3,.28,size=11,bold=True,color=C['teal'])
        self.text(title,x+.49,y+.11,w-.63,.36,size=13.2,bold=True,color=C['ink'])
        self.text(body,x+.14,y+.62,w-.28,h-.73,size=12.7)

    def finish(self, source_keys=(), notes=''):
        sources=[{'key':k,'label':SOURCES[k][0],'url':SOURCES[k][1]} for k in source_keys]
        if sources:
            labels='；'.join(s['label'].split(' · ')[0] for s in sources)
            self.text('依据：'+labels+'。完整链接见备注。',.5,7.27,12.1,.17,size=8.7,color=C['muted'])
        self.slide.notes_slide.notes_text_frame.text=notes+'\n\n来源：\n'+'\n'.join(f"{s['label']}: {s['url']}" for s in sources)
        self.source_keys=list(source_keys)
        self.speaker_notes=notes


def source_figure(c, filename, label, comments, source='fit'):
    path=ROOT/'runs/research-deck-20261114/assets'/filename
    old.image_block(c,{'path':str(path),'alt':label},(.49,1.73,8.95,4.92))
    c.head('如何读这张图',9.72,1.77,3.08)
    c.para(comments,9.72,2.36,3.08,size=12.6,gap=.19)
    c.finish([source], f'原图按比例完整放置，没有裁剪、改动数值或重绘。{label}。所有数值为原论文v1，不能标为当前484例成绩。')


def make_pages():
    pages=[]
    def add(key,title,section,draw,sources=(),notes='',subtitle=None):
        pages.append(dict(id=key,title=title,section=section,draw=draw,sources=sources,notes=notes,subtitle=subtitle))

    def cover(c):
        c.text('基于通用 LLM 的结构驱动候选小分子设计',.5,1.77,11.9,.47,size=22,bold=True,color=C['ink'])
        c.para('给定蛋白结合口袋和空间要求，让 LLM 通过可执行的三维操作提出、检查并修改候选。',.52,2.42,11.6,size=16)
        c.line(.51,3.16,12.81,3.16,C['line'])
        c.head('研究动机',.52,3.55,3.72)
        c.para('真实设计需要同时满足多种空间条件；通用 LLM 展现条件理解能力，三维质量仍是瓶颈。',.52,4.13,3.72,size=14)
        c.head('研究缺口',4.7,3.55,3.72)
        c.para('如何把结构诊断转化为有效编辑，同时改善几何、口袋适配与条件保持？',4.7,4.13,3.72,size=14)
        c.head('验证路径',8.88,3.55,3.92)
        c.para('以 3D-Fit 为主 benchmark，对比同一 LLM 的直接生成与任务匹配的强专用模型。',8.88,4.13,3.92,size=14)
        c.text('研究开题讨论  ·  '+DATE,.53,6.75,11.6,.28,size=11,color=C['muted'])
    add('cover','MolHands','研究开题',cover)

    def toc(c):
        for i,(num,title,detail,target,span) in enumerate([
            ('01','任务与研究动机','SBDD 做什么？难在哪里？为什么探索通用 LLM？','ch1','03–06'),
            ('02','现有工作与 Research Gap','哪些能力已具备？已知结果暴露了什么缺口？','ch2','07–11'),
            ('03','研究问题与拟议方法','如何利用三维状态、结构反馈和受约束编辑？','ch3','12–15'),
            ('04','Benchmark 与验证方案','在什么任务、对手和指标下检验方法？','ch4','16–21'),
        ]):
            y=1.88+i*1.02
            c.text(num,.51,y,.65,.38,size=18,bold=True,color=C['teal'])
            c.text(title,1.59,y-.02,9.4,.38,size=17,bold=True,color=C['ink']);c.link_last(target)
            c.text(detail,1.6,y+.44,9.5,.29,size=13,color=C['muted'])
            c.text(span,11.34,y+.06,1.45,.3,size=13,color=C['teal'],align='right');c.link_last(target)
            c.line(.52,y+.86,12.81,y+.86,C['light_line'])
        c.text('附录：3D-Fit 原论文图表与参考文献',1.6,6.26,10.7,.35,size=13,color=C['muted']);c.link_last('appendix')
    add('contents','汇报逻辑','目录',toc)

    def chapter(number,title,question):
        def draw(c):
            # Minimal divider: deleted left outlines, focus blocks and footers stay absent.
            c.text(number,.52,2.38,2.2,1.2,size=70,bold=True,color=C['teal'])
            c.text(title,3.02,2.63,9.6,.6,size=29,bold=True,color=C['ink'])
            c.text(question,3.05,3.52,9.2,.83,size=16,color=C['muted'])
            for i,(name,target) in enumerate([('任务与动机','ch1'),('现有工作与缺口','ch2'),('研究问题与方法','ch3'),('Benchmark 与验证','ch4')]):
                x=.57+i*3.18
                c.line(x,6.35,x+2.77,6.35,C['teal'] if i==int(number)-1 else C['line'],1.3)
                c.text(name,x,6.56,2.85,.31,size=12.5,bold=i==int(number)-1,color=C['teal'] if i==int(number)-1 else C['muted']);c.link_last(target)
        return draw
    add('ch1','任务与研究动机','第 01 章',chapter('01','任务与研究动机','先说明要解决什么任务，以及什么结果才有意义。'))

    def task(c):
        c.para('SBDD〔Structure-Based Drug Design，基于结构的药物设计〕：利用蛋白质结合口袋的三维结构，提出可能与目标结合的小分子候选，为后续实验提供起点。',.5,1.75,12.26,size=14.4)
        c.head('一次设计的工作流',.5,2.65,12.3)
        nodes=[('1','准备目标','确定蛋白结构\n与结合口袋'),('2','明确要求','空间条件\n与性质目标'),('3','提出候选','分子组成、键\n与三维位置'),('4','检查与评价','几何、碰撞\n条件与评分'),('5','修改与选择','根据反馈改图\n改姿势、再评价'),('6','实验验证','合成、结合\n活性与安全性')]
        nw=1.87;gap=.21
        for i,(n,t,b) in enumerate(nodes):
            x=.51+i*(nw+gap)
            c.node(n,t,b,x,3.31,nw,1.52)
            if i<5:c.arrow(x+nw+.035,4.04,x+nw+gap-.035,4.04)
        c.line(4.64,5.08,10.81,5.08,C['teal'],2)
        c.text('MolHands 研究范围：候选提出 → 工具评价 → 迭代修改',4.65,5.3,6.14,.63,size=13.2,bold=True,color=C['teal'])
        c.para('计算输出：G〔原子与化学键组成的分子图〕 + X〔每个原子的三维坐标〕。候选分子需要后续实验，才能判断真实结合、活性与成药潜力。',.51,6.12,12.24,size=13.3)
    add('task','SBDD：从蛋白结构出发，设计候选小分子','01 / 任务与价值',task,['diff','fit'],notes='MolHands覆盖候选构建、工具评价和迭代修改。蛋白结构准备由固定评测输入提供。计算候选并不等同已发现药物。')

    def difficulties(c):
        c.table(['要求','直观理解','为什么会相互制约'],[
            ['分子内部几何','键长、键角、环形状合理，原子不互相穿插。','把某个基团拉到目标位置，可能扭坏分子内部结构。'],
            ['口袋适配','分子摆入口袋，避免与蛋白原子重叠，并形成有利接触。','消除蛋白碰撞，可能使已对准的位置或接触丢失。'],
            ['原子锚点','指定元素的原子靠近给定坐标。','位置需要保持，同时还要形成合理的连接结构。'],
            ['药效团位置','某类化学功能出现在指定区域，例如氢键受体。','匹配位置还不够，化学类型和整体几何也要正确。'],
            ['指定残基接触','与蛋白的指定局部单元形成某种相互作用。','距离、方向、功能类型及其余条件需要共同满足。'],
        ],.51,1.81,12.28,[1.55,4.7,4.95],size=12.9,row_min=.68)
        c.para('候选可用性还涉及分子性质、可合成性等要求。几何检查与对接评分是计算代理，作用是筛选与诊断。',.52,6.02,12.2,size=13.3)
        c.band('核心难点：在同一个候选上同时满足这些要求，并在每次修改后继续保持。')
    add('difficulties','难点：各项要求可以分别达标，联合满足却很困难','01 / 关键难点',difficulties,['fit','pb'])

    def motivation(c):
        c.para('真实设计会不断增加或组合要求：保留某个位置、把一种化学功能放到指定区域、形成目标接触。我们希望研究，通用 LLM 能否将这些要求与工具反馈转化为具体的三维设计动作。',.51,1.77,12.22,size=15)
        cols=[(.52,'01 直接操作三维结构','在当前口袋和候选坐标上构建与修改。','LLM 决定基团、连接、方向和修改位置；工具计算并执行几何操作，形成可检查的结构变化。'),
              (4.75,'02 统一处理多种条件','用同一个决策过程组合异构要求。','利用语言指令表达锚点、药效团与残基接触；遇到冲突时，选择修改与回退，而非只追求单项分数。'),
              (8.98,'03 复用通用模型能力','以通用预训练 LLM 为设计核心。','利用已有知识、指令理解与工具使用能力。是否需要领域微调，由后续实验决定；微调仍属于额外领域训练。')]
        for x,t,lead,b in cols:
            c.head(t,x,3.14,3.79)
            c.para('**'+lead+'**',x,3.77,3.79,size=14)
            c.para(b,x,4.46,3.79,size=13.5)
        c.band('研究价值：检验通用模型的条件处理与决策能力，能否转化为可靠的三维候选设计。')
    add('motivation','为什么仍值得探索通用 LLM 做 SBDD？','01 / Motivation',motivation,['fit','diff','pxm'],notes='LLM的灵活性是研究动机与待验证假设；专用模型已有多条件和多任务能力。通用与专用描述训练来源/任务适配，语言模型与扩散模型描述建模方式。此处没有引入多模态设定，也不承诺无需任何领域微调。')

    add('ch2','现有工作与 Research Gap','第 02 章',chapter('02','现有工作与 Research Gap','先交代已有能力，再依据实验结果界定尚未解决的问题。'))

    def prior(c):
        c.head('路线 A｜传统计算与专用生成模型',.51,1.81,4.12)
        c.para([
            '**传统计算。**从分子库筛选或拼接片段，通过对接搜索口袋中的姿势；研究人员综合评分与结构分析，选择并修改候选。',
            '**专用模型。**TargetDiff、DiffSBDD、PocketXMol 利用蛋白–配体数据学习口袋条件生成，提出分子及三维结构；部分支持固定片段、局部编辑与优化。',
            '**已解决的环节。**自动提出候选与空间构象，减少手工搜索；强模型的几何质量和口袋适配是性能参照。',
        ],.52,2.39,4.1,size=13.4,gap=.23)
        c.head('路线 B｜通用 LLM 怎样参与设计？',4.98,1.81,7.83)
        c.para([
            '**1. 直接输出分子表示。**3D-Fit 中 LLM 读口袋与条件，输出原子、键和坐标；MolecureAI 读参考分子、历史评价与检索，输出 SMILES〔原子与键的字符串编码〕，工具构象搜索并评分。',
            '**2. 决定修改，再调用工具执行。**ToolMol 分析分子连接与目标，选择编辑位置和参数，由 RDKit〔分子图编辑与化学计算工具〕执行；El Agente 根据三维观察与测量操作原子/片段，案例主要为通用分子结构。',
            '**3. 专用模型生成，LLM 分析与改造。**CIDD 调用专门训练的三维生成模型；LLM 读取相互作用报告，判断保留与替换部分，提出修改，再由工具重建、对接和评价。',
        ],5.0,2.39,7.78,size=13.0,gap=.23)
        c.band('已有人研究 LLM 提案、工具闭环与三维编辑；需要进一步证明它们在空间约束 SBDD 中的有效设计收益。',size=12.8)
    add('prior','现有方法：候选由谁提出，三维结构由谁决定？','02 / 已有能力',prior,['td','diff','pxm','fit','molecure','toolmol','agente','cidd'],notes='3D-Fit是benchmark而非训练的生成方法。MolecureAI生成SMILES，工具承担构象和对接；不能概括为LLM只做流程编排。ToolMol主要编辑分子图。El Agente为三维构建编辑先例，但其金属配体结合并非蛋白口袋药物设计。CIDD确实调用专用3D生成器。LLM路线在同页分类，不新增独立角色介绍页。')

    def capability(c):
        statuses={'支持':C['teal'],'适配':C['amber'],'间接':C['amber'],'部分':C['amber'],'未证':C['muted'],'未设':C['muted']}
        y=c.table(['方法 / 设置','口袋条件\n生成','锚点 /\n固定片段','药效团\n空间点','指定残基\n相互作用','联合\n条件','直接三维\n局部编辑','反馈\n迭代'],[
            ['GOLD · 对接','仅姿势','支持','支持','支持','部分','仅姿势','仅姿势'],
            ['TargetDiff','支持','未设','未设','未设','未设','未设','适配'],
            ['DiffSBDD','支持','支持','适配','适配','部分','支持','支持'],
            ['PocketXMol','支持','支持','适配','适配','部分','支持','支持'],
            ['LLM · 3D-Fit','支持','支持(a)','支持','支持(b)','支持','未设','未设'],
            ['MolecureAI / ToolMol','间接','未证','未证','未证','未证','未设','支持'],
            ['El Agente','未证','支持(c)','未证','未证','未证','支持(c)','支持(c)'],
        ],.51,1.84,12.29,[2.45,1.08,1.22,1.02,1.28,.84,1.38,.96],size=11.7,row_min=.43,emphasis=[4],statuses=statuses)
        c.para('支持＝接口或论文已有示范；适配 / 间接 / 部分＝需要额外流程或支持有限；未设＝标准设置未包含；未证＝未见相同任务证据。',.53,y+.18,12.22,size=11.8)
        c.para('(a) 3D-Fit 锚点仅检查元素与位置，不等于固定完整片段图。 (b) 可接收条件，实际遵循仍较弱。 (c) 通用分子案例，未建立蛋白口袋 SBDD 的同任务证据。',.53,y+.79,12.22,size=11.8)
        c.band('条件接口、反馈机制与生成质量是不同问题；“支持”需要进一步通过联合质量评价。',size=12.8)
    add('capability','能力边界：已有接口支持哪些空间要求？','02 / 能力对照',capability,['gold','td','diff','pxm','fit','molecure','toolmol','agente'],notes='本表是代表方法的标准设置/论文示例，不是性能榜单，更不能把未证解释为不能。专用模型能够借助采样、约束、掩码和优化支持多任务，并非每次都要重新训练。GOLD固定分子图搜索姿势。PocketXMol的flexible选项涉及配体变换，不能当成蛋白诱导契合。')

    def evidence(c):
        c.table(['原论文 v1 · CD','GPT-5.5','专用模型参照','观察'],[
            ['内部几何通过率 ↑','23% → 30%','PocketXMol：89% → 88%','局部优化后，分子自身几何差距仍明显。'],
            ['蛋白–配体检查通过率 ↑','6% → 99%','PocketXMol：91% → 93%','原始摆放差；外部优化可大幅消除碰撞。'],
            ['UniDock 评分 ↓','+19 → −6.5','PocketXMol：−6.3 → −8.2','优化后仍落后于强专用模型。'],
            ['锚点满足率 ↑ · Table 2','99% → 0%','PocketXMol：90% → 15%','无约束后处理可能使位置条件丢失。'],
            ['药效团满足率 ↑ · Table 3','99% → 99%','MolSnapper：91% → 91%','显式条件遵循是 LLM 已展现的能力。'],
        ],.51,1.86,12.28,[2.55,1.72,2.7,5.31],size=12.5,row_min=.68)
        c.para('箭头：提交结构 → 统一局部优化后。前三行为 pocket-only；后两行为各自条件任务。评分单位 kcal/mol，越负越有利；均为计算代理。',.53,6.03,12.2,size=12.2)
        c.band('已有证据支持的缺口：LLM 能理解部分空间要求，但尚难同时保证几何、口袋适配和条件保持。',size=12.7)
    add('evidence','3D-Fit 的关键发现：条件遵循与三维质量存在落差','02 / 实验证据',evidence,['fit'],notes='全部来自v1 Tables1–3的CrossDocked列。百分比是分项通过率，不可相乘计算联合成功。UniDock是中位数。药效团行的专用参照改为MolSnapper，标题已明确，不能误读为PocketXMol。原图见附录。论文通用LLM为紧凑文本输入、无外部工具，不含图像输入。')

    def gap(c):
        c.head('已有工作已经建立了什么？',.51,1.84,5.87)
        c.para([
            '专用模型可生成较合理的口袋条件三维分子，部分具备条件控制与优化能力。',
            'LLM 已能提出化学修改、调用工具并利用反馈；三维构建与编辑也已有先例。',
            '3D-Fit 在统一空间任务中，展示了通用 LLM 的条件理解潜力及结构质量局限。',
        ],.53,2.44,5.82,size=14,gap=.2)
        c.head('仍需要方法与实验回答什么？',6.86,1.84,5.94)
        c.para([
            '**编辑有效性：**给定可定位的结构错误，LLM 能否选出改善质量的图与坐标修改？',
            '**联合可行性：**改善几何与匹配时，能否保留锚点、药效团和接触要求？',
            '**收益来源：**在输入、执行器和预算清楚的条件下，收益是否超出后处理与额外搜索？',
        ],6.88,2.44,5.89,size=14,gap=.2)
        c.rect(.51,5.42,12.29,.81,C['teal_shade'])
        c.text('Research Gap：仍需在统一的 SBDD 空间任务、输入与预算下，验证结构诊断驱动的三维编辑能否提高联合质量。',.7,5.62,11.91,.52,size=14.1,bold=True,color=C['teal'])
        c.band('MolHands 的切入点：研究反馈如何指导设计修改，以及这些修改在什么条件下有效。')
    add('gap','从已有能力，收束到一个可检验的 Research Gap','02 / Research Gap',gap,['fit','agente','molecure','cidd','diff','pxm'],notes='缺口表述是基于所核查文献的研究定位，不是排他性“首次”证明。工具辅助是否足够、是否优于专用模型均需正式实验证明。药物全流程自动化和三维设计决策质量是不同的研究层次。')

    add('ch3','研究问题与拟议方法','第 03 章',chapter('03','研究问题与拟议方法','把能力缺口转化为清晰问题、机制和可控变量。'))

    def rq(c):
        c.rect(.51,1.84,12.28,1.05,C['teal_shade'])
        c.text('通用 LLM 能否利用可操作的三维环境，将结构反馈转化为有效修改，\n提高同时满足几何、口袋适配和空间条件的候选比例？',.73,2.04,11.8,.66,size=17,bold=True,color=C['ink'])
        c.head('研究对象与输出',.52,3.26,5.87)
        c.para([
            '**输入：**蛋白口袋 P，以及任务给定的空间条件 C。',
            '**输出：**候选图 G、形式电荷及口袋坐标系中的 X。',
            '**主要对象：**刚性蛋白口袋中的候选构建、评价与修改。',
        ],.54,3.86,5.81,size=14,gap=.18)
        c.head('拟检验的机制',6.86,3.26,5.93)
        c.para([
            '**反馈定位：**误差关联到具体原子、残基与条件。',
            '**联合修改：**允许改变分子图，也允许改变当前姿势。',
            '**约束保持：**每次执行后复查条件，可拒绝与回退。',
        ],6.88,3.86,5.86,size=14,gap=.18)
        c.band('主张以联合质量提升为依据；PyMOL 提供工作环境，LLM 承担化学与空间设计决策。',size=12.9)
    add('rq','研究问题：把“理解要求”推进到“做出有效修改”','03 / 研究问题',rq,notes='这是拟议方法和待验证问题。刚性口袋是当前实验边界；不声称覆盖溶剂、蛋白构象变化或真实药效。参考完整配体只留评价侧，生成侧按任务获得条件。')

    def method(c):
        c.para('维护显式状态 S = (P, C, G, X, H)：口袋、条件、当前分子图、三维坐标及完整修改历史。',.52,1.77,12.15,size=14.1)
        xs=[.52,4.73,8.94];ys=[2.45,4.48]
        steps=[('1','解析条件与空间计划','标记锚点、功能区域和目标残基；选定可构建的起点与生长方向。'),('2','LLM 提出明确动作','选择原子/基团、连接位置、方向与扭转角，说明预期改善项。'),('3','工具执行并局部整理','PyMOL / RDKit 执行图和坐标编辑；受约束优化限制条件漂移。'),('6','选择、回退与继续','保留可行且多样的候选；失败则回退，在固定预算内继续。'),('5','LLM 诊断并选下一步','区分图的问题与姿势问题，决定替换基团、重连、转动或重新放置。'),('4','计算结构化反馈','返回原子/残基级碰撞、几何异常、条件偏差及口袋评分。')]
        for i,(n,t,b) in enumerate(steps):c.node(n,t,b,xs[i%3],ys[i//3],3.84,1.55)
        c.arrow(4.41,3.23,4.65,3.23);c.arrow(8.62,3.23,8.87,3.23)
        c.arrow(10.86,4.08,10.86,4.38)
        c.arrow(8.86,5.25,8.64,5.25);c.arrow(4.65,5.25,4.43,5.25)
        c.line(.49,5.25,.3,5.25,C['teal'],.9)
        c.line(.3,5.25,.3,3.23,C['teal'],.9)
        c.arrow(.3,3.23,.49,3.23)
        c.band('每轮形成可审查链条：结构误差 → 修改假设 → 工具动作 → 新结构 → 条件复查。')
    add('method','MolHands：在三维状态上进行反馈驱动的设计迭代','03 / 方法总览 · 拟议',method,notes='完整方法尚未在3D-Fit正式实现验证。初始分子由LLM依据允许条件选择；不调用学习型分子生成器替代其化学图决策。可使用固定非学习片段/几何原语执行LLM选择，来源与动作空间在开发集冻结。多候选规模、轮数、优化步数、打分次数和选择规则需预先固定。')

    def mechanism(c):
        c.table(['环节','具体做法','变量与边界'],[
            ['可执行动作','LLM 输出结构化调用：添加/替换片段、改键、旋转局部、改变姿势；明确原子索引与参数。','LLM 决定改什么、在哪里改；工具检查价态、连接与坐标执行。'],
            ['定位反馈','按原子/残基返回最严重碰撞；报告异常键/角、条件偏差、接触和评分变化。','反馈类型与精度固定；记录修改是否消除对应错误。'],
            ['保持约束','映射锚点与化学功能，采用局部约束/信赖区域优化；编辑后重新计算全部条件。','近似约束用于搜索，最终以 benchmark 原判据复查。'],
            ['联合搜索','分别保留不同分子图和姿势；按违约程度修复，得到可行候选后比较匹配与多样性。','限制内部候选数、轮次、优化与评分预算；所有尝试留档。'],
        ],.51,1.85,12.28,[1.25,5.75,5.28],size=12.7,row_min=.78)
        c.para('示例：氢键受体已到目标区域，但相邻基团撞入蛋白。保留该功能位置，比较转动配体可转键与替换较小基团；执行后复查几何、碰撞及全部条件。',.53,5.93,12.2,size=13.1)
        c.band('设计中的数值优化属于方法成本；提交结构与统一后处理结果分别报告。')
    add('mechanism','方法细节：让反馈指向动作，让动作保留空间要求','03 / 方法机制与边界 · 拟议',mechanism,notes='动作示意API可为grow_fragment(anchor_atom,motif,direction,torsion)、replace_group、rotate_bond、transform_pose。工具可计算精确几何而不替LLM决定新分子图。锚点只获得元素与坐标，不能暗中得到参考片段键图；药效团编辑后需要重新识别对应功能。PLI可由软约束引导，但最终按官方相互作用判定。默认不引入视觉/多模态作为本方法必要模块。微调若探索需作为独立设置报告领域数据、训练预算、重叠。')

    add('ch4','Benchmark 与验证方案','第 04 章',chapter('04','Benchmark 与验证方案','评价条件遵循、三维质量和成本，说明方法是否真正缩小差距。'))

    def benchmark(c):
        c.para('3D-Fit 评测空间条件下的分子生成：输入口袋与可组合条件，输出分子图与三维坐标。通用 LLM 基线使用文本坐标，生成不调用工具。',.52,1.77,12.21,size=13.8)
        c.table(['任务','口袋以外的输入','重点测试'],[
            ['Pocket-only','无','候选自身几何与口袋适配。'],
            ['Pocket + Anchor','元素、坐标与容差','原子位置条件与整体结构质量。'],
            ['Pocket + Pharmacophore','化学功能类型与目标位置','功能正确、位置正确，且分子合理。'],
            ['Pocket + Interaction','接触类型与目标蛋白残基','是否形成指定相互作用。'],
            ['All conditions','以上三类附加条件','多种要求能否在同一候选上联合满足。'],
        ],.51,2.62,12.28,[2.75,4.1,5.43],size=12.5,row_min=.46)
        c.para('**数据量：**固定代码 v0.2.0 含 CrossDocked 204 + PLINDER 280 = 484 个复合物；五类任务可派生 2,420 个任务实例。每例含一组锚点、1 个药效团点和 1 个残基接触条件。',.53,5.51,12.2,size=12.7)
        c.para('**特色与版本：**条件可组合，提交与局部优化后均复评。论文 v1 使用 948 / 505 例、主表四组任务；其公开分数与当前数据版本分别标注。',.53,6.2,12.2,size=12.3)
    add('benchmark','主 Benchmark：3D-Fit 的任务、规模与特点','04 / 测什么',benchmark,['fit','bench','audit'],notes=f'固定commit：{COMMIT}。当前五任务接口不等于v1有五组主表；v1没有独立interaction主表。484是复合物数，2420是派生任务数，不是已生成候选数，正式剔除开发集后实际测试数应更新。锚点/PH4容差0.5A，锚点不是完整片段图。当前PLI有90.7%为VdW/疏水，需按类型报告，不能外推所有相互作用。')

    def baselines(c):
        c.table(['比较层次','对手 / 任务','要回答的问题'],[
            ['同一通用 LLM','按 3D-Fit 直接输出图+坐标；相同允许输入。','交互方法能否改善直接生成的结构质量与联合成功率？'],
            ['另一种工具路线','LLM 输出 SMILES，再用固定构象/对接流程生成姿势。','直接三维编辑相对于图提案加外部摆放，有何质量与成本收益？'],
            ['强专用模型 · Pocket','PocketXMol；LDDM 作为补充；完整官方采样流程。','通用模型距离强专用方法还差多少？差距出在哪些指标？'],
            ['条件专用模型','Anchor：PocketXMol / DiffSBDD；PH4：MolSnapper / DiffPharma；适配核验后纳入。','在相同条件信息下，三维质量与条件保持表现如何？'],
            ['Interaction / All','同一 LLM 对应条件设置；专用 / 约束方法通过适配核验后纳入。','指定接触与条件组合能否满足？主要冲突在哪里？'],
        ],.51,1.85,12.28,[1.8,5.15,5.33],size=12.6,row_min=.67)
        c.para('各方法获得相同的口袋原子与任务条件。条件任务不能额外提供参考完整分子图；预算同时报告内部采样、优化、评分、时间与费用。',.53,6.0,12.2,size=13.1)
        c.band('按任务匹配强对手；公开历史表格用于说明问题，正式结论来自统一协议下的重新评测。',size=12.8)
    add('baselines','与谁比较：通用模型参照 + 任务匹配的强专用方法','04 / 比什么',baselines,['fit','pxm','diff','lddm'],notes='SOTA是具体任务和指标上的比较对象，不能预先宣称某一方法全面最优。LDDM/PXM已在旧开发口袋真实运行，正式3D-Fit当前尚无结果。MolSnapper/DiffPharma等本轮尚未运行。不要从固定片段接口额外输入锚点任务未允许的键图。SMILES路线需要相同条件/预算的工具约束适配。用户此前把无评分反馈作为后续工作，本版未把它列作必要核心实验。')

    def evaluation(c):
        c.head('评价流程',.51,1.8,12.29)
        for i,(t,b) in enumerate([('固定输入 / 名额','相同任务与条件\n每例 K 个提交槽位'),('Raw 提交检查','质量、空间条件\nUniDock 原位评分'),('统一局部优化','使用相同后处理\n复查全部条件'),('按口袋配对统计','联合成功、失败\n成本与质量分布')]):
            x=.51+i*3.14
            c.node(str(i+1),t,b,x,2.43,2.87,1.31)
            if i<3:c.arrow(x+2.91,3.08,x+3.1,3.08)
        c.table(['指标','含义与用途'],[
            ['联合成功率 · 主指标','同一候选通过 RO5〔理化性质规则〕、PB 内部与口袋几何检查、UniDock < −6 及本任务条件。'],
            ['分项质量与条件满足率','解释失败来自几何、放置、锚点、药效团还是指定接触；原始与优化后分别报告。'],
            ['匹配分数与生成质量','分数分布及覆盖率；合法率、唯一合格产率、多样性，以及按分子大小分层。'],
            ['成本与可信度','全部提案/工具调用、每合格候选成本；分 CD / PL 统计，按口袋配对区间。'],
        ],.51,4.02,12.28,[2.45,9.83],size=12.5,row_min=.48)
        c.text('失败 / 超时保留在预定槽位分母中；Raw 是方法最终提交，可能包含内部优化。全局重对接另作诊断。',.53,6.43,12.2,.49,size=12.1,color=C['muted'])
    add('evaluation','怎样评价：看同一个候选是否全部达标','04 / 指标与统一协议',evaluation,['bench','audit'],notes='当前joint_conditions_passed = RO5 AND UniDock<−6 AND PB intra AND PB inter AND task conditions；opt版本采用优化后各项，RO5沿用原分子。QED、SA、anchor2D和20–40原子不在当前joint硬门槛。PB是当前3D-Fit配置而非旧pilot22项。Raw score_only与Optimized local_only；全局dock非官方主指标。预定提交槽位失败补None；连续评分报告有效覆盖率。当前代码摘要可能按输出加权，固定K后另外报告每口袋均值和区间。')

    def pilot(c):
        c.table(['方法 / 起点','原位 Score ↓','局部 Min ↓','重对接 Dock ↓','重原子数','有效输出 / 5'],[
            ['Astra + PyMOL · 从头','−2.35','−4.40','−6.73','16.5','5/5'],
            ['MolHands V1 · 既有分子优化','−3.89','−4.43','−6.80','16.5','5/5'],
            ['MolHands V2 · 既有分子优化','−3.35','−4.86','−6.67','16.5','5/5'],
            ['PocketXMol · 官方权重','−5.61','−6.14','−7.81','27.8','5/5'],
            ['LDDM · 官方权重','−6.55','−6.94','−8.35','31.5','4/5'],
        ],.51,1.87,12.28,[3.6,1.5,1.5,1.65,1.45,1.8],size=12.1,row_min=.49)
        c.head('从试跑能看出什么？',.52,5.0,5.85)
        c.para('V1/V2 改善了部分原位或局部表现，重对接收益很小；提示需要同时研究分子图和姿势的修改。',.54,5.58,5.8,size=13.2)
        c.head('这些数字的使用边界',6.87,5.0,5.91)
        c.para('共同 4 口袋的可评分均值，分子大小与任务起点不同；使用 Vina，属于开发诊断，正式 3D-Fit 结果尚未获得。',6.89,5.58,5.85,size=13.2)
        c.band('现有证据帮助定位问题；完整方法是否有效，需要在固定 3D-Fit 任务与协议下验证。',size=12.8)
    add('pilot','当前开发证据：已跑通强基线，设计质量仍有差距','04 / 已有实测',pilot,['pilot','pxm','lddm'],notes='没有为本PPT运行任何新实验或评分。所有五种方法均有完整分数的共同case001/002/003/005，因LDDM004失败形成存活子集。失败仍计全部5尝试的有效率。每方法分数是共同4口袋均值，不是5口袋总体性能。单位kcal/mol。PB与3D-Fit配置不同，不能将旧pilot PB全通过理解为正式benchmark高分。PXM原始图4/5，经官方重构5/5。V1/V2优化起点来自Astra。')

    def conclusions(c):
        c.table(['研究问题','需要观察的结果','由此能支持的结论'],[
            ['反馈是否转化为有效修改？','被指出的错误减少；同 LLM、同工具与可比预算下，联合成功率提升。','具体反馈与编辑决策对设计质量有贡献。'],
            ['能否兼顾多种要求？','在 All conditions 中保持几何与口袋质量；报告每类条件丢失与恢复。','方法能在本 benchmark 覆盖范围内协调条件冲突。'],
            ['距离强专用方法还有多远？','逐任务比较联合质量与成本；分分子大小、数据来源和失败类型统计。','明确质量差距缩小在哪些方面，以及适用边界。'],
            ['三维交互路线是否有价值？','相对 SMILES→3D 路线，展示质量、条件保持或成本的具体优势。','说明直接三维编辑在哪些任务上值得采用。'],
        ],.51,1.85,12.28,[2.6,5.16,4.52],size=12.8,row_min=.8)
        c.para('方法在开发集完成调整后冻结；正式测试隔离开发口袋，记录训练重叠、全部失败和预算。若收益仅来自更多优化或更大分子，需要相应缩小结论。',.53,5.99,12.2,size=13.1)
        c.band('预期形成的论文：针对已知三维设计瓶颈提出机制，并用统一任务验证其有效性与边界。',size=12.8)
    add('conclusions','实验如何回答研究问题，而非只得到一个好分数？','04 / 研究闭环',conclusions,notes='本页是未来实验判定标准，没有宣称已获得这些结论。关键变量是结构化反馈、图/姿势动作、约束执行和搜索预算。必要机制比较可通过相同工具处理/固定候选/局部组件替换完成，本版不把无评分反馈列为必做对照。通用预训练模型与领域微调需分开实验记录。')

    def appendix(c):
        c.text('附录',.52,2.5,2.2,.9,size=40,bold=True,color=C['teal'])
        c.text('3D-Fit 原论文图表',3.03,2.63,9.4,.59,size=29,bold=True,color=C['ink'])
        c.para('保留原始图表，辅助解释分项指标、局部优化的影响和通用模型的能力边界。',3.06,3.56,9.13,size=16)
        for i,(t,target) in enumerate([('Figure 1 · 总览','fig1'),('Table 1 · Pocket-only','table1'),('Table 2 · Anchor','table2'),('Table 3 · PH4','table3')]):
            c.text(t,.57+i*3.18,6.22,2.9,.6,size=12.5,color=C['teal']);c.link_last(target)
    add('appendix','原论文图表与参考文献','附录',appendix)

    add('fig1','Figure 1：优化帮助摆放，内部几何仍需改进','附录 / 原论文图',lambda c:source_figure(c,'3dfit_figure1.png','Pocket-only / CrossDocked',[
        '**颜色与双轴：**蓝色读左轴，是对接评分；橙/绿读右轴，是碰撞/构象检查通过率。',
        '**填充：**实心为 Raw；斜纹为局部优化后。正的 Raw 评分被截到 0。',
        '**观察：**LLM 优化后更少碰撞，但内部几何通过率通常仍弱。',
        '**结论：**需要同时看评分、几何与原始姿势。',
    ]))
    add('table1','Table 1：可解析的分子，未必有合理三维结构','附录 / Pocket-only',lambda c:source_figure(c,'3dfit_table1.png','Table 1 · Pocket-only',[
        '**缩写：**CD / PL 是两套数据；R / O 为提交/局部优化后。',
        '**指标：**Parsed 解析率；RO5 性质规则；N Hvy 重原子数；PB Intra / Inter 为内部/蛋白接触检查。',
        '**关键结果：**GPT-5.5 解析率 99%，内部几何仅 23%；PocketXMol 为 89%。',
        '**结论：**格式正确与几何质量必须分别评价。',
    ]))
    add('table2','Table 2：锚点位置可以满足，也可能在优化后丢失','附录 / Pocket + Anchor',lambda c:source_figure(c,'3dfit_table2.png','Table 2 · Pocket+Anchor',[
        '**Anchor SR：**同元素原子进入指定位置容差球；该判据不检查完整片段键图。',
        '**关键结果：**CD 上 GPT-5.5 为 99%→0%；PocketXMol 为 90%→15%。',
        '**观察：**局部优化改善匹配，却可能移动已满足条件的原子。',
        '**结论：**优化后必须复查条件；约束保持对两类模型都重要。',
    ]))
    add('table3','Table 3：遵循药效团位置，仍需保证整体分子质量','附录 / Pocket + PH4',lambda c:source_figure(c,'3dfit_table3.png','Table 3 · Pocket+Pharmacophore',[
        '**Phar. SR：**指定化学功能的中心位于目标区域。',
        '**条件优势：**CD 上 GPT-5.5 为 99%→99%，说明显式位置条件可较好遵循。',
        '**质量差距：**其 PB Intra 为 32%→41%；MolSnapper 为 90%→91%。',
        '**结论：**需要在同一分子上联合检查功能、位置、几何与口袋匹配。',
    ]))

    def references(c):
        groups=[(.53,['fit','bench','td','diff','pxm','lddm']),(6.87,['molecure','toolmol','cidd','agente','pb','gold'])]
        for x,keys in groups:
            y=1.84
            for k in keys:
                label,url=SOURCES[k]
                c.text(label,x,y,5.85,.34,size=13.1,bold=True,color=C['ink'])
                c.text(url.replace('https://',''),x,y+.39,5.83,.39,size=10.7,color=C['muted'])
                # Both title and URL are clickable, full URL is also in notes.
                for shape in list(c.slide.shapes)[-2:]:shape.click_action.hyperlink.address=url
                c.line(x,y+.73,x+5.82,y+.73,C['light_line'])
                y+=.8
        c.text('论文数值、固定代码与本地开发实验分别注明来源；本轮为PPT重构，没有新增模型推理或实验成绩。',.54,6.89,12.16,.29,size=11.5,color=C['muted'])
    add('references','参考文献','附录 / 可点击文献链接',references,list(SOURCES),notes='各页备注中同时记录来源链接、统计版本与实验边界。本地数据审计和pilot证据不在本页独立恢复为工程索引。')
    return pages


def save_snapshot():
    RUN.mkdir(parents=True,exist_ok=True)
    data=OUT.read_bytes();digest=hashlib.sha256(data).hexdigest()
    target=RUN/f'before_rebuild_{digest[:12]}.zip'
    if not target.exists():
        with ZipFile(target,'w',ZIP_DEFLATED) as z:z.writestr('MolHands.pptx',data)
    p=Presentation(io.BytesIO(data))
    inventory=[]
    for i,s in enumerate(p.slides,1):
        inventory.append({'page':i,'slide_id':s.slide_id,'texts':[x.text for x in s.shapes if x.has_text_frame]})
    (RUN/'source_inventory.json').write_text(json.dumps({'sha256':digest,'slides':inventory},ensure_ascii=False,indent=2))
    return digest


def build(preview_only=False):
    digest=save_snapshot()
    pages=make_pages();prs=Presentation()
    prs.slide_width=Inches(W);prs.slide_height=Inches(H);prs._element.sldSz.set('type','screen16x9')
    prs.core_properties.title='MolHands｜通用 LLM 的结构驱动候选小分子设计'
    prs.core_properties.subject='任务与价值 → 关键难点 → 现有方法 → 已知不足 → 研究问题与方法 → 验证'
    prs.core_properties.author='MolHands'
    previews=RUN/'previews';previews.mkdir(exist_ok=True)
    canvases=[];issues=[];outline=[]
    for i,s in enumerate(pages,1):
        c=Page(prs,i,len(pages));c.header(s['title'],s['section'],s['subtitle'])
        s['draw'](c)
        if not hasattr(c,'source_keys'):c.finish(s['sources'],s['notes'])
        # Browser-like shadows in default Office shapes are removed explicitly.
        for shape in c.slide.shapes:
            sppr=getattr(shape._element,'spPr',None)
            if sppr is not None and sppr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}effectLst') is None:
                sppr.append(OxmlElement('a:effectLst'))
        c.image.save(previews/f'slide-{i:02d}.png')
        (previews/f'slide-{i:02d}.layout.json').write_text(json.dumps(c.layout,ensure_ascii=False,indent=2))
        issues.extend(f'page {i}: {issue}' for issue in c.issues)
        canvases.append(c)
        outline.append({k:s[k] for k in ['id','title','section']})
        outline[-1].update(page=i,sources=c.source_keys,notes=c.speaker_notes,texts=[x.text for x in c.slide.shapes if x.has_text_frame])
    by_id={s['id']:i for i,s in enumerate(pages)};links=0
    for c in canvases:
        for shape,target in c.pending_links:
            shape.click_action.target_slide=prs.slides[by_id[target]];links+=1
    old.clean_template_attributes(prs)
    bounds=[]
    for i,s in enumerate(prs.slides,1):
        for shape in s.shapes:
            if min(shape.left,shape.top)<0 or shape.left+shape.width>prs.slide_width+100 or shape.top+shape.height>prs.slide_height+100:
                bounds.append({'page':i,'shape':shape.name})
    buf=io.BytesIO();prs.save(buf);output=buf.getvalue()
    xml_count=0
    with ZipFile(io.BytesIO(output)) as z:
        assert z.testzip() is None
        for name in z.namelist():
            if name.endswith(('.xml','.rels')):ET.fromstring(z.read(name));xml_count+=1
    check=Presentation(io.BytesIO(output));assert len(check.slides)==len(pages)
    pics=sum(x.shape_type==13 for s in check.slides for x in s.shapes)
    assert pics==4,f'{pics} paper figures rather than 4'
    assert not bounds,bounds
    tw,th=667,375;rows=math.ceil(len(canvases)/3)
    montage=Image.new('RGB',(tw*3,(th+26)*rows),C['white']);d=ImageDraw.Draw(montage)
    for i,c in enumerate(canvases):
        x,y=i%3*tw,i//3*(th+26)
        montage.paste(c.image.resize((tw,th),Image.Resampling.LANCZOS),(x,y));d.text((x+9,y+th+3),f'{i+1:02d}',font=old.face(8),fill=C['muted'])
    montage.save(RUN/'montage.png')
    (RUN/'outline.json').write_text(json.dumps(outline,ensure_ascii=False,indent=2))
    manifest={'output':str(OUT),'preview_only':preview_only,'slides':len(pages),'paper_images':pics,'native_shapes':sum(len(s.shapes) for s in check.slides),'internal_links':links,'xml_parts_validated':xml_count,'layout_warnings':issues,'out_of_bounds':bounds,'source_sha256':digest,'output_sha256':hashlib.sha256(output).hexdigest(),'authorizing_user_request':'可以可以，你按照这个思路把ppt完全重做一下。','preserved_deletions':['无独立LLM角色页','无旧章节左侧导览/阅读重点','无被删的Motivation页尾模板','无投稿计划或时间线','无PDF','无新增实验或无评分反馈必做项'],'new_narrative':'任务与价值→关键难点→现有方法→已知不足→研究问题与方法→验证','preview_method':'Pillow preview of native shapes. Office rendering is checked separately when available.'}
    (RUN/'validation.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    if not preview_only:
        assert not issues,issues
        assert hashlib.sha256(OUT.read_bytes()).hexdigest()==digest,'User saved new edits during build; re-read the latest PPT before replacing.'
        OUT.write_bytes(output)
        policy_path=ROOT/'runs/research-deck-20261114/editing_policy.json'
        policy=json.loads(policy_path.read_text())
        policy.update(mode='new_user_authorized_rebuild',latest_instruction=manifest['authorizing_user_request'],current_source='scripts/rebuild_ppt_research_story.py',current_snapshot=str(RUN/f'before_rebuild_{digest[:12]}.zip'),preserve_user_deletions=True,allow_full_rebuild_from_historical_json=False,current_outline=str(RUN/'outline.json'))
        policy['instruction']='用户2026-11-15明确授权按新研究逻辑整份重做。此次新写内容源可重建；不得使用历史JSON恢复已删除内容。后续编辑以当前MolHands.pptx为准。'
        policy_path.write_text(json.dumps(policy,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(manifest,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--preview-only',action='store_true');args=parser.parse_args()
    build(args.preview_only)
