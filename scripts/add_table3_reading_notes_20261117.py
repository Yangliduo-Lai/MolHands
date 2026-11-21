#!/usr/bin/env python3
"""Prepend a readable Table 3 guide to this page's notes, preserving the deck."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from pptx import Presentation
from pptx.util import Pt

from refresh_related_methods_20261115 import serialize

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'MolHands.pptx'
RUN=ROOT/'runs/table3-reading-notes-20261117'
GUIDE='''如何读右侧这张表（汇报时可按以下顺序讲）

1. 先确认任务和比较对象
这是原论文Table 3，只对应“口袋＋药效团”任务。例如：给定蛋白口袋，要求某个三维位置附近出现氢键受体，模型要同时设计分子和它的摆放。它不是左侧五类任务的汇总。每一行是一种模型：上半部分为通用LLM，底部DiffPharma、MolSnapper为专用生成模型。

2. 从上往下读多层表头
Pocket看“与口袋匹配得怎样”；Phar.看“药效团要求是否满足”；Structure看“分子自身是否合理”。CD是CrossDocked，PL是PLINDER，两套数据分别统计。带R/O子列的指标中，R（Raw）是模型提交的原始结构，O（Optimized）是统一UniDock局部优化后的结构。先固定数据集，再比较R或O；不要把CD与PL当作优化前后。Parsed、RO5、N Hvy在这张表中只有CD/PL两列，没有R/O子列。

3. 各列分别回答什么问题？
• UniDock：计算估计分子与口袋的匹配程度，单位kcal/mol，报告可评分样本的中位数，越低、越负越有利。红字表示评分高于−6这一作者采用的阈值，例如−5.9仍标红；红色不是“分数越负越差”。
• PB Inter.：蛋白与配体的空间检查通过率，包括是否离口袋过远、是否过度贴近或穿插蛋白。越高越好。
• Phar. SR：指定类型的化学功能是否出现在要求的位置，例如氢键受体是否落在目标区域。是条件满足率，越高越好。
• Parsed：输出能否被重建、解析并通过化学清理。可解析不等于三维几何合格。
• RO5：满足Lipinski类药性规则的比例，是粗略性质筛查，不代表已经具有药效或可以成药。
• N Hvy：平均非氢原子数，用来观察生成分子大小；不是越大越好，也不是百分比。
• PB Intra.：分子内部几何检查通过率，包括键长、键角、内部碰撞及环/双键平面性等。越高越好。
除UniDock和N Hvy外，上述列是百分比；如99应读成99%。

4. 用同一任务、同一数据集中的两行举例
固定看CD：GPT-5.5的药效团SR为99%→99%，说明这项位置要求在局部优化前后大多能满足；但PB Inter.只有10%→99%，PB Intra.为32%→41%，UniDock为+12→−6.4。也就是说，原始摆放与内部几何仍有问题，外部优化明显改善口袋匹配，但内部几何通过率依然较低。
同样看CD，MolSnapper的PB Intra.为90%→91%，UniDock为−6.1→−8.1；其药效团SR为91%→91%。所以不能只看药效团SR便说LLM整体更好：条件遵循、内部几何与口袋适配是不同能力，需要一起看。

5. 这张表可以支持什么结论？
通用LLM已能遵循部分显式空间要求，但还难同时保证分子自身几何与口袋匹配。O列包含外部局部优化的贡献，不应全部归于模型直接生成能力。这里是局部优化，不是全局重新对接；各列是分别统计的指标，不能相乘推算“全部要求都满足”的比例，也不代表真实结合活性或药效。

来源：3D-Fit论文v1，Section 5.3及Table 3：https://arxiv.org/html/2607.18144v1

——以下保留本页原有备注——
'''


def main(apply=False):
    RUN.mkdir(exist_ok=True)
    original=OUT.read_bytes();digest=sha256(original).hexdigest();prs=Presentation(BytesIO(original))
    matches=[(i,s) for i,s in enumerate(prs.slides) if any(sh.has_text_frame and sh.text.startswith('主 Benchmark：3D-Fit') for sh in s.shapes)]
    assert len(matches)==1
    ix,slide=matches[0];notes=slide.notes_slide;tf=notes.notes_text_frame
    assert tf is not None
    old=tf.text
    assert GUIDE.splitlines()[0] not in old,'Guide already added'
    # Retain all existing paragraph XML and formatting in place, after the guide.
    original_paragraphs=[serialize(p._p) for p in tf.paragraphs]
    insertion=tf._txBody.index(tf.paragraphs[0]._p)
    for offset,line in enumerate(GUIDE.split('\n')):
        paragraph=tf.add_paragraph();paragraph.text=line
        paragraph.space_after=Pt(4)
        for run in paragraph.runs:
            run.font.size=Pt(12)
            run.font.bold=line.startswith(('如何读','1. ','2. ','3. ','4. ','5. '))
        tf._txBody.remove(paragraph._p)
        tf._txBody.insert(insertion+offset,paragraph._p)
    assert tf.text.endswith(old)
    assert [serialize(p._p) for p in list(tf.paragraphs)[len(GUIDE.split('\n')):]]==original_paragraphs
    part=str(notes.part.partname).lstrip('/')
    report={'source_sha256':digest,'slide_index':ix+1,'slide_count':len(prs.slides),'applied':apply,
            'modified_parts':[part],'original_notes_preserved':True,'visible_slides_unchanged':True,
            'guide_sections':['任务与模型行','多层表头','指标与方向','GPT-5.5 / MolSnapper读表示例','结论与边界']}
    backup=RUN/f'before_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,original)
    if apply:
        assert OUT.read_bytes()==original,'New user edits detected'
        buffer=BytesIO()
        with ZipFile(BytesIO(original)) as a,ZipFile(buffer,'w') as b:
            for info in a.infolist():b.writestr(info,serialize(notes._element) if info.filename==part else a.read(info.filename))
        updated=buffer.getvalue()
        with ZipFile(BytesIO(original)) as a,ZipFile(BytesIO(updated)) as b:
            assert a.namelist()==b.namelist()
            changed=[n for n in a.namelist() if a.read(n)!=b.read(n)]
            assert changed==[part]
        check=Presentation(BytesIO(updated));assert len(check.slides)==len(prs.slides)
        assert check.slides[ix].notes_slide.notes_text_frame.text==tf.text
        OUT.write_bytes(updated);report['sha256_after']=sha256(updated).hexdigest()
    (RUN/'guide.txt').write_text(GUIDE)
    (RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--apply',action='store_true');main(a.parse_args().apply)
