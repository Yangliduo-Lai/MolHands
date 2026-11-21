#!/usr/bin/env python3
"""Replace only the user's selected requirements slide, preserving the package."""
import argparse
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn

import rebuild_ppt_research_story as design

ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'runs/research-rebuild-20261115/requirements-matrix-professional'
OUT=ROOT/'MolHands.pptx'
C=design.C
STATUS={'有':{'label':'支持','ink':'#19744A'},'没有':{'label':'未覆盖','ink':'#6B7788'}}
GROUPS={
    'no_llm':{'name':'无 LLM','ink':'#315D86','fill':'#EDF2F7'},
    'llm_tools':{'name':'LLM 参与〔工具 / 专用模型〕','ink':'#087D82','fill':'#EAF4F3'},
    'pure_llm':{'name':'纯 LLM〔生成阶段无工具〕','ink':'#7357A7','fill':'#F2EDF8'},
}
HEADERS=['方法 / 设置','口袋内三维\n分子生成','锚点 /\n固定片段','药效团\n空间点','指定残基\n相互作用','口袋＋条件\n联合控制','三维局部\n结构编辑','反馈驱动\n迭代']
ROWS=[
    ('no_llm',['GOLD · 对接','没有','有','有','有','有','没有','有']),
    ('no_llm',['TargetDiff','有','没有','没有','没有','没有','没有','没有']),
    ('no_llm',['DiffSBDD','有','有','没有','没有','有','有','有']),
    ('no_llm',['PocketXMol','有','有','没有','没有','有','有','有']),
    ('llm_tools',['MolecureAI','没有','没有','没有','没有','没有','没有','有']),
    ('llm_tools',['ToolMol','没有','没有','没有','没有','没有','没有','有']),
    ('llm_tools',['CIDD','有','没有','没有','没有','没有','没有','有']),
    ('llm_tools',['El Agente Estructural','没有','有','没有','没有','没有','有','有']),
    ('pure_llm',['通用 LLM · 3D-Fit','有','有','有','有','有','没有','没有']),
]
assert all(value in {'有','没有'} for _,row in ROWS for value in row[1:])


def draw_matrix(c):
    c.header('SBDD 的空间要求：已有方法考虑了哪些？','01 / 空间要求与方法对照')
    for x,w,key in [(.52,3.04,'no_llm'),(3.77,4.34,'llm_tools'),(8.32,4.46,'pure_llm')]:
        group=GROUPS[key]
        c.rect(x,1.44,.16,.16,group['ink'])
        # Use the category's solid color for the label, not bracket-muted runs.
        c.text(group['name'].replace('〔','（').replace('〕','）'),x+.27,1.39,w-.27,.3,size=12.2,bold=True,color=group['ink'])
    c.text('共同要求：化学有效、分子几何合理、口袋适配。',.52,1.92,8.8,.3,size=12.1)
    for x,key in [(9.75,'有'),(11.15,'没有')]:
        status=STATUS[key]
        c.rect(x,1.985,.12,.12,status['ink'])
        c.text(status['label'],x+.23,1.92,1.15,.3,size=12.1,bold=key=='有',color=status['ink'])
    x,y,w=.51,2.36,12.28
    weights=[2.58,1.22,1.34,1.15,1.49,1.26,1.49,1.34]
    widths=[w*a/sum(weights) for a in weights]
    size=11.9
    hh=max(.54,max(len(design.old.wrap(t,11.7,ww-.18,True))*11.7/72*1.2+.14 for t,ww in zip(HEADERS,widths)))
    xx=x
    for t,ww in zip(HEADERS,widths):
        c.rect(xx,y,ww,hh,C['ink'])
        c.text(t,xx+.09,y+.07,ww-.18,hh-.1,size=11.7,bold=True,color=C['white'],line_height=1.2)
        xx+=ww
    yy=y+hh
    for key,row in ROWS:
        group=GROUPS[key]
        rh=max(.385,max(len(design.old.wrap(t,size,ww-.18,j==0))*size/72*1.2+.12 for j,(t,ww) in enumerate(zip(row,widths))))
        c.rect(x,yy,w,rh,group['fill'])
        c.rect(x,yy,.037,rh,group['ink'])
        xx=x
        for j,(t,ww) in enumerate(zip(row,widths)):
            ink=group['ink'] if j==0 else STATUS[t]['ink']
            label=t if j==0 else STATUS[t]['label']
            c.text(label,xx+.09,yy+.065,ww-.18,rh-.09,size=size,bold=(j==0 or t=='有'),color=ink,line_height=1.2)
            xx+=ww
        c.line(x,yy+rh,x+w,yy+rh,C['white'],.75)
        yy+=rh
    c.layout.append({'kind':'table_extent','x':x,'y':y,'w':w,'h':yy-y})
    y_notes=yy+.15
    notes=[
        '支持＝原文已明确提供或示范；未覆盖＝原文未直接提供或验证，不代表不能实现。联合＝口袋＋附加条件。',
        'GOLD 仅搜索姿势；CIDD 三维生成来自专用模型；El Agente 为通用分子案例；3D-Fit 锚点只查元素与位置。',
    ]
    c.para(notes,.53,y_notes,12.2,size=10.5,gap=.06)
    if y_notes+.5>7.18:c.issues.append('Matrix footnotes crowd the sources area.')
    c.finish(['gold','td','diff','pxm','fit','molecure','toolmol','cidd','agente'],
        '本页按用户要求采用专业的两状态标记：支持（绿色）、未覆盖（灰色）。方法行的蓝/青/紫色表示LLM参与方式，不表示质量排名。'
        '\n无LLM：GOLD、TargetDiff、DiffSBDD、PocketXMol。LLM参与：MolecureAI、ToolMol、CIDD、El Agente Estructural。纯LLM：3D-Fit论文中生成阶段不调用外部工具的通用LLM直接输出设置；评测工具及论文局部优化仍独立存在。'
        '\n有=原论文/标准设置明确提供或公开示范。没有=未直接提供或未有对应验证，需适配或仅间接使用条件的情形归此类；不表示原则上不能实现，也不推断研究者有没有考虑。按整个方法计能力，而非只计LLM自身。'
        '\nGOLD对已有分子搜索姿势，故分子生成为没有；其scaffold/pharmacophore/protein-contact/distance约束为有。三维局部结构编辑专指可指定原子/片段的局部构建修改，常规整体对接姿势搜索不计，因此GOLD以及仅提分子图再外部对接的LLM方法均没有。GOLD的反馈迭代限于姿势搜索。'
        '\n联合控制仅指口袋+明确附加空间条件，不表示任意全部异构条件。DiffSBDD/PocketXMol固定子结构与多处结构控制属于有；抽象药效团和任意指定残基接触需额外适配，单列为没有。'
        '\n3D-Fit锚点只检查同元素原子接近给定坐标，不检查完整片段键图。其指定接触和联合条件作为明确输入设置为有，不保证实际遵循成功。El Agente的有限定于通用分子三维构建编辑案例，并非同任务蛋白口袋SBDD证据。'
        '\nCIDD调用专用三维生成器提出初始候选，因此口袋三维生成为有；LLM结合相互作用报告决定片段保留和化学修改，再由工具重建与评分。报告已有接触不等于可指定任意残基接触，故该条件控制为没有。保留化学片段不等于固定三维锚点。'
        '\n反馈列包括性质、几何或置信度反馈驱动的迭代编辑/精修，不把常规去噪步数本身当作Agent反馈。MolecureAI和ToolMol主要提SMILES/图修改，不能视为直接改口袋坐标。'
        '\n本表并非全部专用条件模型综述，MolSnapper、DiffPharma等另有药效团/相互作用支持，不可据此宣称全领域没有多条件方法。')
    return c


def xml_bytes(element):
    return etree.tostring(element,encoding='UTF-8',xml_declaration=True,standalone=True)


def main(preview_only=False):
    RUN.mkdir(parents=True,exist_ok=True)
    original=OUT.read_bytes();old_hash=sha256(original).hexdigest()
    prs=Presentation(BytesIO(original))
    parts={id(p):str(p.partname).lstrip('/') for p in prs.part.package.iter_parts()}
    target=prs.slides[4]
    target_text='\n'.join(s.text for s in target.shapes if s.has_text_frame)
    assert '05 / 27' in target_text and ('各项要求可以分别达标' in target_text or 'SBDD 的空间要求' in target_text)
    assert len(prs.slides)==27
    generated=Presentation();generated.slide_width=prs.slide_width;generated.slide_height=prs.slide_height
    canvas=draw_matrix(design.Page(generated,5,len(prs.slides)))
    assert not canvas.issues,canvas.issues
    assert not canvas.pending_links
    assert not canvas.slide._element.xpath('//@r:embed | //@r:link | //a:hlinkClick')
    canvas.image.save(RUN/'page-05.png')
    (RUN/'page-05.layout.json').write_text(json.dumps(canvas.layout,ensure_ascii=False,indent=2))
    # Check text boxes and intended image bounds, not intentional table backgrounds.
    text_boxes=[s for s in canvas.layout if s['kind']=='text']
    overlaps=[]
    for i,a in enumerate(text_boxes):
        for b in text_boxes[i+1:]:
            w=min(a['x']+a['w'],b['x']+b['w'])-max(a['x'],b['x'])
            h=min(a['y']+a['h'],b['y']+b['h'])-max(a['y'],b['y'])
            if w>.025 and h>.025:overlaps.append([a['text'][:30],b['text'][:30]])
    assert not overlaps,overlaps
    slide_root=deepcopy(target._element)
    c_sld=slide_root.find(qn('p:cSld'))
    c_sld.replace(c_sld.find(qn('p:spTree')),deepcopy(canvas.slide._element.cSld.spTree))
    notes_root=deepcopy(target.notes_slide._element)
    body=next(s for s in notes_root.iter(qn('p:sp')) if any(n.get('type')=='body' for n in s.iter(qn('p:ph'))))
    body.replace(body.find(qn('p:txBody')),deepcopy(canvas.slide.notes_slide.notes_text_frame._txBody))
    replacements={parts[id(target.part)]:xml_bytes(slide_root),parts[id(target.notes_slide.part)]:xml_bytes(notes_root)}
    with ZipFile(BytesIO(original)) as source:
        buffer=BytesIO()
        with ZipFile(buffer,'w',ZIP_DEFLATED) as output:
            for entry in source.infolist():output.writestr(deepcopy(entry),replacements.get(entry.filename,source.read(entry.filename)))
        result=buffer.getvalue()
        with ZipFile(BytesIO(result)) as check:
            assert check.testzip() is None
            assert source.namelist()==check.namelist()
            differences=[n for n in source.namelist() if source.read(n)!=check.read(n)]
            assert set(differences).issubset(replacements)
    check_prs=Presentation(BytesIO(result))
    assert [s.slide_id for s in prs.slides]==[s.slide_id for s in check_prs.slides]
    for i,(a,b) in enumerate(zip(prs.slides,check_prs.slides),1):
        if i!=5:assert a._element.xml==b._element.xml
    assert all(min(s.left,s.top)>=0 and s.left+s.width<=prs.slide_width+100 and s.top+s.height<=prs.slide_height+100 for s in check_prs.slides[4].shapes)
    manifest={'pptx':str(OUT),'preview_only':preview_only,'updated_page':5,'page_count':27,'before_sha256':old_hash,'after_sha256':sha256(result).hexdigest(),'changed_package_entries':differences,'other_package_entries_byte_identical':True,'slide_ids_preserved':True,'layout_warnings':canvas.issues,'overlaps':overlaps,'categories':GROUPS,'status_styles':STATUS,'headers':HEADERS,'rows':[(key,[row[0]]+[STATUS[v]['label'] for v in row[1:]]) for key,row in ROWS]}
    (RUN/'validation.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    if not preview_only:
        assert sha256(OUT.read_bytes()).hexdigest()==old_hash,'User saved newer changes; re-read the current PPT.'
        backup=RUN/f'before_matrix_{old_hash[:12]}.zip'
        if not backup.exists():
            with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr('MolHands.pptx',original)
        OUT.write_bytes(result)
        policy_path=ROOT/'runs/research-deck-20261114/editing_policy.json'
        policy=json.loads(policy_path.read_text())
        policy['latest_instruction']='只更新第5页表格的两状态用语与颜色：支持为绿色、未覆盖为灰色；保留方法三色分类和其他页面。'
        policy['latest_patch']=str(RUN/'validation.json')
        policy['authoritative_sha256']=sha256(result).hexdigest()
        policy_path.write_text(json.dumps(policy,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(manifest,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--preview-only',action='store_true');args=parser.parse_args()
    main(args.preview_only)
