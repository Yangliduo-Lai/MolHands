#!/usr/bin/env python3
"""Append three researched benchmark pages to the current user-edited deck."""
from hashlib import sha256
from io import BytesIO
from copy import deepcopy
import argparse
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
from pptx import Presentation
from pptx.util import Pt

from refresh_related_methods_20261115 import Painter, C, serialize

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'MolHands.pptx'
RUN = ROOT / 'runs/additional-benchmarks-20261117'
SOURCES = {
    'cbg': [('ICLR 2025 · Table 2 / Sections 3–4', 'https://proceedings.iclr.cc/paper_files/paper/2025/file/3275db433725892cc96ee2096e9c2d94-Paper-Conference.pdf'),
            ('官方代码', 'https://github.com/EDAPINENUT/CBGBench')],
    'molgen': [('Nature Communications 2026', 'https://www.nature.com/articles/s41467-026-78105-8'),
               ('官方规则', 'https://github.com/Intelligent-Drug-Discovery-Lab/MolGenBench'),
               ('数据', 'https://zenodo.org/records/20233505')],
    'smdd': [('论文 v2 · Tables 1 / 15', 'https://arxiv.org/html/2605.21740v2'),
             ('官方代码', 'https://github.com/t7rs/SMDD-Bench'),
             ('502 任务发行版', 'https://hub.harborframework.com/datasets/looni-lab/smdd-bench/latest')],
}
CBG_ROWS = [
    ['De novo｜从头设计', '仅给口袋 → 生成完整新配体', '100'],
    ['Linker｜连接子设计', '保留两端片段 → 补中间连接链', '43'],
    ['Fragment｜片段生长', '保留一个片段 → 向外扩展', '61'],
    ['Side chain｜侧链修饰', '保留核心骨架 → 生成外围侧链', '64'],
    ['Scaffold｜骨架替换', '保留外围部分 → 更换核心骨架', '64'],
]
SMDD_ROWS = [
    ['2D药效团识别', '从活性／非活性分子中归纳结构规则', '25'],
    ['相互作用点发现', '根据口袋预测3个三维接触点及类型', '25'],
    ['骨架跃迁', '更换核心结构，保留所需作用与性质', '52'],
    ['先导优化', '改善指定性质，同时维持其他要求', '340'],
    ['片段组装', '连接／扩展口袋中的片段并保持姿势', '60'],
]
NOTES = {
    'cbg': '''2026-11-17新增补充Benchmark页：CBGBench。
ICLR2025正式版，表内测试实例数逐项来自Table2：100/43/61/64/64，来自同一个CrossDocked2020测试划分，不能相加称为332个独立口袋。所有任务输入蛋白口袋，局部任务还输入可见部分的分子图和三维坐标。保留部分和待生成部分由官方context/generation mask定义；完整参考分子仅用于评价。五任务是三维复合图补全的不同分解，不是五种任意自然语言条件，也不是3D-Fit的药效团/指定接触/All条件接口。
四评价类别依原文Sections3–4：相互作用、化学性质、几何和子结构分布。几何与子结构指标的名称按原论文理解，不将其统称为PoseBusters联合通过率。表内是基准任务数据，不是MolHands实测。实际对比需使用任务匹配的专用模型配置/检查点。
页底“适合检验”是我们对其在MolHands中用途的判断：用官方局部设计任务验证在已知结构附近构建与修改候选的能力。固定部分图与坐标误差若另加指标，需标明为附加分析，不冒充原始官方指标。''',
    'molgen': '''2026-11-17新增补充Benchmark页：MolGenBench。
正式期刊版：Evaluating generative models for structure-based drug discovery from de novo design to lead optimization，Nature Communications17,11281(2026)。120蛋白目标，H2L挑选每目标5个系列、共600系列；17种方法为10种de novo和7种H2L，不是17种方法全部支持两种任务。
官方README：de novo输入准备后的蛋白或10A口袋，参考配体用于定位口袋；每UniProt目标生成1000样本。结构条件H2L输入口袋＋对应系列保守核心；依据系列SMARTS提取核心图和姿势，其余结构由生成器设计，每系列200样本。论文有三个独立重复（Fig7），当前页面不新增执行预算承诺。若缩减样本/目标数，记录为子集试跑，不能冒充完整基准结果。
评价涵盖化学性质、结构警报、已知活性分子/骨架再发现、目标相关性，以及几何、应变、蛋白碰撞、相互作用、与Vina重对接后的姿势一致性。可按训练集合重叠与否做已见/未见目标分析；不能断言所有方法完全未见这120个目标。
参考分子有实验活性记录；生成分子的恢复、相似性或计算评分并不构成其新实测活性。未恢复已知活性也不证明新分子没有活性。早期作者bioRxiv v2基础库220005活性分子、5433系列未在本页写为正式H2L测试规模。
本页以图/姿势提交为MolHands的接口，不声称所有被比较方法都原生直接输出三维坐标。该Benchmark不内置3D-Fit的锚点/药效团/接触任意组合条件。''',
    'smdd': '''2026-11-17新增补充Benchmark页：SMDD-Bench。
数字版本固定为arXiv2605.21740v2：502任务、102蛋白目标；五类25/25/52/340/60；Lite100按5/5/10/68/12构成。论文v2与官方502任务Harbor发行说明一致；旧t7rs官方README仍写500任务目录，本轮未下载核验任务包，因此不把旧README的500默认为论文502。正式跑时应冻结所选发行版并核对任务manifest。
输入与输出：2D药效团任务给蛋白序列与活性/非活性SMILES，提交Python判别函数；相互作用点给蛋白PDB和口袋位置，提交3个坐标/类型点CSV；骨架/先导优化给起始分子与结构信息，片段组装给口袋内一或两个带姿势片段。三种分子设计任务均提交solution.smi（SMILES），由Boltz2等工具重新预测姿势及性质，因此三维质量不直接等于MolHands提交坐标的质量。
论文基线每任务的共享oracle上限为8次Boltz2、15次ADMET-AI；不是所有题都必须调用两种工具，也不是每候选的预算。普通RDKit/Python等工具与oracle分别记录。
结果表为论文v2 Table1的三行、三列节选并重新排版：GPT5.4总体40.2%、相互作用点0%、片段组装1.7%；ClaudeSonnet4.6对应38.0%、0%、0%；Gemini3.1Pro对应39.0%、4.0%、1.7%。这是原作者minimalist agent设置的历史公开结果，不是MolHands新测试，也不与Lite100榜单混用。总体比例按原始任务分布计算，340道先导优化主导总体，三维任务应分开报告。
任务有隐藏已知解以保证在计算规则下有解；Boltz2亲和力/ADMET等模型预测是计算代理，不是新候选湿实验。该页作为多轮规划与工具反馈迁移评测，不替代3D-Fit直接生成坐标的主任务。''',
}


def text(p, content, x, y, w, h, size=11.4, **kw):
    return p.text(content, x, y, w, h, size=size, **kw)


def header(p, index, total, title, subtitle, band):
    text(p, 'MOLHANDS', 35, 17, 105, 15, 9.2, bold=True, ink='087D82')
    text(p, '03 / 补充 Benchmark', 150, 17, 660, 15, 9.2, ink=C['muted'])
    text(p, f'{index:02d} / {total:02d}', 856, 17, 69, 15, 9.2, ink=C['muted'], align='right')
    p.rect(35, 36.7, 890, .5, 'CBD5DE')
    text(p, title, 35, 54, 890, 36, 23, bold=True, ink=C['ink'], name='supplement-benchmark-title')
    text(p, subtitle, 36, 99, 888, 29, 11.4, ink=C['text'])
    p.rect(35, 140, 890, 38, 'EAF4F3')
    text(p, band, 47, 150, 866, 18, 12, bold=True, ink='087D82')


def table(p, headers, rows, x, y, widths, rh, fs=11.2, hh=27):
    xx=x
    for i,(label,w) in enumerate(zip(headers,widths)):
        p.rect(xx,y,w,hh,C['ink'])
        text(p,label,xx+8,y+6,w-16,hh-9,10.7,bold=True,ink=C['white'],name=f'table-header-{i}')
        xx+=w
    y+=hh
    for i,row in enumerate(rows):
        p.rect(x,y,sum(widths),rh,'F3F6F8' if i%2==0 else 'FFFFFF')
        xx=x
        for j,(value,w) in enumerate(zip(row,widths)):
            text(p,value,xx+8,y+6,w-16,rh-9,fs,bold=j==0,ink=C['ink'] if j==0 else C['text'],middle=True,
                 align='center' if j==len(widths)-1 else 'left',name=f'table-r{i}-c{j}')
            xx+=w
        p.rect(x,y+rh-.5,sum(widths),.5,'DCE3EA');y+=rh
    return y


def metric_rows(p, items, x=630, y=217, w=295, rh=47):
    for i,(title,desc) in enumerate(items):
        p.rect(x,y,w,rh-4,'F3F6F8')
        text(p,title,x+10,y+6,w-20,15,11.4,bold=True,ink='087D82')
        text(p,desc,x+10,y+25,w-20,17,10.3,ink=C['text'])
        y+=rh


def footer(p, takeaway, key):
    p.rect(35,489,890,.7,'087D82')
    text(p,takeaway,36,497,888,25,11.7,bold=True,ink=C['ink'])
    x=36
    for label,url in SOURCES[key]:
        label='来源：'+label if x==36 else ' · '+label
        sh=text(p,label,x,527,380 if x==36 else 220,12,8.4,ink=C['muted'])
        for paragraph in sh.text_frame.paragraphs:
            for run in paragraph.runs: run.hyperlink.address=url
        x+=306 if x==36 else 170


def cbg(slide,index,total):
    p=Painter(slide)
    header(p,index,total,'CBGBench：保留已知结构的三维分子补全',
           '给定蛋白口袋与可见分子部分，设计缺失的原子、化学键和三维位置；覆盖从头生成及局部结构设计。',
           'ICLR 2025  ·  CrossDocked2020派生  ·  5类任务〔各类测试实例数不同〕')
    text(p,'任务｜保留什么，设计什么？',35,193,570,18,13,bold=True,ink=C['ink'])
    text(p,'四类评价',630,193,295,18,13,bold=True,ink=C['ink'])
    table(p,['任务','给定结构 → 生成部分','测试实例'],CBG_ROWS,35,217,[177,311,82],43,11)
    text(p,'各任务由同一测试划分派生，数量不可相加作为独立口袋数。',36,463,570,14,9.5,ink=C['muted'])
    metric_rows(p,[('口袋相互作用','Vina评分及分子–蛋白接触模式'),
                   ('化学性质','类药性、合成难易与理化性质'),
                   ('三维几何','键长、键角、扭转及空间碰撞'),
                   ('子结构分布','原子类型、环与官能团的分布差异')])
    p.rect(630,412,295,65,'EDF2F8')
    text(p,'补充3D-Fit的固定结构任务',640,420,275,16,11.1,bold=True,ink='315D86')
    text(p,'已知部分是分子子图与坐标；\n可检验片段保留、连接和局部替换。',640,442,275,28,10.5,ink=C['text'])
    footer(p,'适合检验：在保留给定结构的前提下，LLM能否完成指定部分的三维构建与修改。','cbg')
    return p


def molgen(slide,index,total):
    p=Painter(slide)
    header(p,index,total,'MolGenBench：设计是否具有靶点相关性？',
           '结合蛋白结构与已知活性分子参考库，评测从头设计及命中化合物到先导化合物的优化〔Hit-to-lead，H2L〕。',
           '120个蛋白靶点  ·  600条H2L化合物系列  ·  原论文评测17种方法')
    text(p,'两类设计任务',35,193,570,18,13,bold=True,ink=C['ink'])
    text(p,'除对接分数外，还测什么？',630,193,295,18,13,bold=True,ink=C['ink'])
    for y,title,inp,out,sample in [
        (217,'01  De novo｜从头设计','输入：蛋白或口袋的三维结构','设计：面向该靶点的全新候选分子','官方采样：每靶点1,000个候选'),
        (331,'02  Hit-to-lead｜先导优化','输入：口袋＋系列保守核心〔同系列共有结构〕','设计：保留核心，生成分子的其余部分','官方采样：每系列200个候选')]:
        p.rect(35,y,570,104,'F3F6F8')
        text(p,title,47,y+9,546,18,12.6,bold=True,ink=C['ink'])
        text(p,inp+'\n'+out,47,y+35,546,33,11.2,ink=C['text'])
        text(p,sample,47,y+79,546,15,10.5,ink='087D82',bold=True)
    text(p,'H2L的600条系列由每个目标的5条系列组成；是优化任务规模。',36,447,570,15,9.7,ink=C['muted'])
    text(p,'17种参照：10种从头设计方法＋7种H2L方法。',36,465,570,14,9.7,ink=C['muted'])
    metric_rows(p,[('靶点相关性','已知活性分子／骨架再发现、目标匹配'),
                   ('候选化学质量','性质、风险基团与多样性'),
                   ('三维结构质量','几何、应变、碰撞与相互作用'),
                   ('泛化与姿势一致性','未见靶点表现、重对接后的结构变化')])
    p.rect(630,412,295,65,'EDF2F8')
    text(p,'实验活性来自参考分子库',640,420,275,16,11.1,bold=True,ink='315D86')
    text(p,'新候选的恢复率、相似性与计算评分，\n仍需与真实活性实验区分。',640,442,275,28,10.5,ink=C['text'])
    footer(p,'适合检验：三维设计是否随目标变化，并接近对应靶点的已知活性化学空间。','molgen')
    return p


def smdd(slide,index,total):
    p=Painter(slide)
    header(p,index,total,'SMDD-Bench：多轮工具使用能否完成设计任务？',
           '给定设计目标与分子资料，让Agent在有限评估次数内分析、调用工具并修改候选，按最终任务条件判定成功。',
           '论文v2：502个任务  ·  102个蛋白靶点  ·  Lite子集100题')
    text(p,'五类任务｜分开观察三维相关能力',35,193,570,18,13,bold=True,ink=C['ink'])
    text(p,'论文公开成功率〔Table 1节选，%〕',630,193,295,18,12.5,bold=True,ink=C['ink'])
    table(p,['任务','要求完成什么？','题数'],SMDD_ROWS,35,217,[135,373,62],43,11)
    text(p,'直接输出三维点：相互作用点任务；三种分子设计任务主要提交SMILES。',36,463,570,14,9.2,ink=C['muted'])
    table(p,['模型','总体','接触点','组装'],[
        ['GPT-5.4','40.2','0.0','1.7'],
        ['Sonnet 4.6','38.0','0.0','0.0'],
        ['Gemini 3.1 Pro','39.0','4.0','1.7'],
    ],630,217,[123,57,58,57],34,10.6,hh=28)
    p.rect(630,358,295,57,'EAF4F3')
    text(p,'有限Oracle预算〔外部预测评估〕',640,365,275,16,10.7,bold=True,ink='087D82')
    text(p,'论文基线每题上限：Boltz2 8次、\nADMET-AI 15次；不同任务按需调用。',640,386,275,26,10.1,ink=C['text'])
    p.rect(630,423,295,54,'EDF2F8')
    text(p,'侧重Agent过程与约束满足',640,430,275,16,11.1,bold=True,ink='315D86')
    text(p,'由工具重新预测三维姿势，不能直接\n用其分数评价MolHands提交坐标。',640,450,275,26,10.1,ink=C['text'])
    footer(p,'适合检验：MolHands的工具反馈与修改策略，能否迁移到多轮、多目标的药物设计任务。','smdd')
    return p


def main(apply=False):
    RUN.mkdir(exist_ok=True)
    original=OUT.read_bytes();digest=sha256(original).hexdigest()
    prs=Presentation(BytesIO(original));before_count=len(prs.slides)
    assert not any(sh.has_text_frame and sh.name=='supplement-benchmark-title'
                   for s in prs.slides for sh in s.shapes),'Benchmark pages already added'
    assert prs.slide_width==Pt(960) and prs.slide_height==Pt(540)
    target=[(i,s) for i,s in enumerate(prs.slides) if any(sh.has_text_frame and sh.text.startswith('主 Benchmark：3D-Fit') for sh in s.shapes)]
    assert len(target)==1
    anchor=target[0][0]
    total=before_count+3;new=[];layouts={}
    for k,fn in [('cbg',cbg),('molgen',molgen),('smdd',smdd)]:
        slide=prs.slides.add_slide(prs.slide_layouts[6]);new.append(slide)
        painter=fn(slide,anchor+len(new)+1,total)
        for sh in slide.shapes:
            if sh.has_text_frame:sh.text_frame.word_wrap=True
        assert not painter.issues,(k,painter.issues)
        painter.image.save(RUN/f'{k}-preview.png');layouts[k]=painter.layout
        notes=slide.notes_slide
        if notes.notes_text_frame is None:
            # PowerPoint's current notes master omits a body placeholder. Borrow
            # only its native BODY shape definition from this saved deck.
            template=next(s.notes_slide.notes_placeholder for s in list(prs.slides)[:before_count]
                          if s.notes_slide.notes_text_frame is not None)
            body=deepcopy(template._element)
            body.xpath('.//p:cNvPr')[0].set('id',str(max((sh.shape_id for sh in notes.shapes),default=1)+1))
            notes.shapes._spTree.insert_element_before(body,'p:extLst')
        notes.notes_text_frame.text=NOTES[k]+'\n\n来源：\n'+'\n'.join(f'{label}: {url}' for label,url in SOURCES[k])
    # Insert new pages directly after the main benchmark; retain all existing order.
    ids=prs.slides._sldIdLst
    added_ids=list(ids)[-3:]
    for sid in added_ids:ids.remove(sid)
    for j,sid in enumerate(added_ids):ids.insert(anchor+1+j,sid)
    counter_parts=[]
    for i,slide in enumerate(prs.slides,1):
        if slide in new:continue
        for sh in slide.shapes:
            if (sh.has_text_frame and re.fullmatch(r'\d{2}\s*/\s*\d{2}',sh.text.strip())
                and sh.left>Pt(800) and sh.top<Pt(40)):
                value=f'{i:02d} / {total:02d}'
                if sh.text!=value:
                    nodes=sh._element.xpath('.//a:t')
                    assert nodes
                    nodes[0].text=value
                    for node in nodes[1:]:node.text=''
                    counter_parts.append(str(slide.part.partname).lstrip('/'))
    backup=RUN/f'before_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,original)
    saved=BytesIO();prs.save(saved)
    with ZipFile(BytesIO(original)) as a,ZipFile(BytesIO(saved.getvalue())) as b:
        added_parts=sorted(set(b.namelist())-set(a.namelist()))
        metadata=['[Content_Types].xml','ppt/presentation.xml','ppt/_rels/presentation.xml.rels']
        patch={n:b.read(n) for n in added_parts+metadata+counter_parts}
        # Preserve the existing extended-properties file except its slide count.
        app=etree.fromstring(a.read('docProps/app.xml'))
        slides=app.find('{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}Slides')
        if slides is not None:slides.text=str(total)
        patch['docProps/app.xml']=serialize(app)
        updated_stream=BytesIO()
        with ZipFile(updated_stream,'w') as z:
            for info in a.infolist():z.writestr(info,patch.get(info.filename,a.read(info.filename)))
            for n in added_parts:z.writestr(n,patch[n])
    updated=updated_stream.getvalue()
    check=Presentation(BytesIO(updated));assert len(check.slides)==total
    existing_ids=[s.slide_id for s in check.slides if s.slide_id not in [s.slide_id for s in new]]
    assert existing_ids==[s.slide_id for s in Presentation(BytesIO(original)).slides]
    report={'source_sha256':digest,'applied':apply,'slides_before':before_count,'slides_after':total,
            'insert_after':anchor+1,'new_pages':list(range(anchor+2,anchor+5)),
            'new_benchmarks':['CBGBench','MolGenBench','SMDD-Bench'],
            'counter_only_parts':sorted(set(counter_parts)), 'new_parts':added_parts,
            'modified_existing_parts':metadata+sorted(set(counter_parts))+['docProps/app.xml'],
            'existing_page_content_preserved':True,'sources':SOURCES,'layout_issues':[]}
    if apply:
        assert OUT.read_bytes()==original,'Source changed during build'
        OUT.write_bytes(updated);report['sha256_after']=sha256(updated).hexdigest()
    (RUN/'layout.json').write_text(json.dumps(layouts,ensure_ascii=False,indent=2)+'\n')
    (RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ['sources','new_parts']},ensure_ascii=False))


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--apply',action='store_true')
    main(a.parse_args().apply)
