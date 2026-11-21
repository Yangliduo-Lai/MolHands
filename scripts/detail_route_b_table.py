#!/usr/bin/env python3
"""Detail route B on the current related-work slide; leave other slides intact."""
import argparse
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED

from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn

import rebuild_ppt_research_story as design

ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'runs/research-rebuild-20261115/route-b-detail'
OUT=ROOT/'MolHands.pptx'
C=design.C

HEADERS=['工作 / 方式','LLM 读取与分析','LLM 决定 / 输出','工具与专用模型负责什么？']
ROWS=[
    ['MolecureAI\n直接提分子图',
     '参考分子、设计策略、检索记忆、历史评价及性质目标。',
     '结合上下文提出新 SMILES〔分子图字符串〕，决定原子、基团与连接。',
     'RDKit 查有效性；构象工具与 docking〔口袋内姿势搜索〕决定三维摆放，评分反馈进入下一轮。'],
    ['ToolMol\n分子图编辑',
     '两个父分子、原子索引与邻接等摘要，以及分子优化目标。',
     '指定交叉、加/删/换基团的原子位置与参数，输出工具调用。',
     'RDKit〔图编辑库〕执行；遗传算法维护群体，Boltz-2〔亲和预测〕等外部评分参与筛选。'],
    ['El Agente\n调用三维工具',
     'PyMOL〔三维查看器〕图像、当前原子结构与距离/角度测量。',
     '选择原子/片段，给定连接、距离、角度与旋转等几何操作。',
     '几何工具执行，xTB〔几何优化〕调整；新视图与测量进入下一轮，主要为通用分子案例。'],
    ['CIDD\n专用模型协作',
     '候选与 PLIP〔接触分析〕报告；识别关键片段，参考历史反思。',
     '提出基团/骨架修改及新 SMILES；反思、选择候选，不直接放置坐标。',
     '专用三维模型先生成；工具重建、对接并评分，PLIP 重新检测接触，供后续设计。'],
]


def unbreak(text):
    return text.replace('\n','')


def current_content(slide):
    text_shapes=[s for s in slide.shapes if s.has_text_frame]
    def first(starts):
        return next(s.text for s in text_shapes if s.text.startswith(starts))
    a=[unbreak(first(s)) for s in ['传统计算。','专用模型。','已解决的环节。']]
    bands=[unbreak(s.text) for s in text_shapes if s.top/914400>6.5 and s.top/914400<7.2 and s.text.strip()]
    return {'a':a,'band':bands[0] if bands else None,'route_b_heading':first('路线 B'),
            'title':next(s.text for s in text_shapes if '候选由谁提出' in s.text)}


def compact_table(c,x,y,w):
    weights=[1.4,2.03,2.55,2.82]
    widths=[w*a/sum(weights) for a in weights]
    size=12.0
    hh=max(.44,max(len(design.old.wrap(t,12.1,ww-.22,True))*12.1/72*1.22+.17 for t,ww in zip(HEADERS,widths)))
    xx=x
    for t,ww in zip(HEADERS,widths):
        c.rect(xx,y,ww,hh,C['ink'])
        c.text(t,xx+.11,y+.08,ww-.22,hh-.11,size=12.1,bold=True,color=C['white'],line_height=1.22)
        xx+=ww
    yy=y+hh
    for i,row in enumerate(ROWS):
        rh=max(.55,max(len(design.old.wrap(t,size,(ww-.22)*.985,j==0))*size/72*1.24+.11 for j,(t,ww) in enumerate(zip(row,widths))))
        if i%2==0:c.rect(x,yy,w,rh,C['shade'])
        xx=x
        for j,(t,ww) in enumerate(zip(row,widths)):
            c.text(t,xx+.11,yy+.055,ww-.22,rh-.09,size=size,bold=j==0,color=C['ink'] if j==0 else C['text'])
            xx+=ww
        c.line(x,yy+rh,x+w,yy+rh,C['light_line'],.45)
        yy+=rh
    c.layout.append({'kind':'table_extent','x':x,'y':y,'w':w,'h':yy-y})
    return yy


def draw(c,content):
    c.header(content['title'],'02 / 已有能力')
    ax,aw=.52,3.16
    bx,bw=4.01,8.8
    c.head('路线 A｜传统计算与专用生成模型',ax,1.81,aw,size=13.2)
    paragraphs=[]
    for text in content['a']:
        lead,rest=text.split('。',1)
        paragraphs.append('**'+lead+'。**'+rest)
    c.para(paragraphs,ax,2.39,aw,size=12.6,gap=.2)
    c.head(content['route_b_heading'],bx,1.81,bw,size=14.5)
    bottom=compact_table(c,bx,2.32,bw)
    if bottom>6.58:c.issues.append(f'Route B table too tall: {bottom:.3f}')
    # Preserve the current takeaway, if it still exists; do not restore deletions.
    if content['band']:
        c.line(.5,6.79,12.8,6.79,C['teal'],.8)
        c.text(content['band'],.5,6.91,12.28,.28,size=11.9,bold=True,color=C['ink'])
    c.finish(['td','diff','pxm','fit','molecure','toolmol','agente','cidd'],
        '用户要求：在本页把路线B改为详细表格，不另加页；路线A原有措辞保留，只收窄列宽并重新换行。'
        '\n分类依据为候选结构由谁提出、三维由谁决定；LLM不是只做路由。'
        '\n3D-Fit是评测，不是新训练的生成方法。通用LLM读取紧凑坐标文本/空间条件，直接输出图、电荷、坐标；生成阶段无外部工具。独立评价含Raw与局部优化后，不可把后处理当作LLM原始输出。'
        '\nMolecureAI给生成LLM的上下文包括当前策略、设计锚分子、检索记忆、避免事项与性质目标。LLM直接提出SMILES；RDKit执行有效性过滤/修复，外部构象、docking、性质和姿势评价形成反馈。部分策略权重与调度为确定性规则，不能声称LLM决定所有步骤。'
        '\nToolMol的AgentGen获得父代与RDKit提供的原子索引、邻接/可替代氢/中心性等信息，选择交叉、添加、删除、替换等工具及参数。确定性的RDKit工具执行图编辑；遗传/Pareto选择维护群体，外部性质/靶点oracle评分。不是LLM直接编辑蛋白口袋中的坐标。'
        '\nEl Agente Estructural的VLM读取PyMOL图像与结构测量，决定原子、片段及几何操作，工具执行与局部优化后再次观察。主要案例是通用分子、金属配合物、反应结构；不能将其金属配体结合解释为完整药物–蛋白SBDD证据。'
        '\nCIDD由专门训练的三维生成模型先给出候选；工具提取蛋白–配体相互作用报告，LLM分析重要接触、片段和可替换位置，提出侧链/骨架化学修改，再由工具重建、对接和评价。LLM主要提出图/SMILES，三维由生成器与后续工具承担。PLIP等接触分析工具不属于通用LLM自身。'
        '\n表格中的SMILES=原子/键的字符串编码；RDKit=分子图编辑与化学计算库；PyMOL=三维分子查看与操作环境；docking=固定图下的口袋内姿势搜索。')
    # The user's latest saved slide deleted the visible sources footer.
    # Keep citations in notes without restoring that deleted object.
    source_shape=c.slide.shapes[-1]
    assert source_shape.has_text_frame and source_shape.text.startswith('依据：')
    c.slide.shapes._spTree.remove(source_shape._element)
    c.layout=[item for item in c.layout if not (item['kind']=='text' and item['text'].startswith('依据：'))]
    c.draw.rectangle((0,7.2*design.old.SCALE,design.W*design.old.SCALE,design.H*design.old.SCALE),fill=C['white'])
    return c


def xml_bytes(element):
    return etree.tostring(element,encoding='UTF-8',xml_declaration=True,standalone=True)


def main(preview_only=False):
    RUN.mkdir(parents=True,exist_ok=True)
    original=OUT.read_bytes();before=sha256(original).hexdigest()
    prs=Presentation(BytesIO(original))
    partnames={id(p):str(p.partname).lstrip('/') for p in prs.part.package.iter_parts()}
    targets=[(i,s) for i,s in enumerate(prs.slides,1) if any(x.has_text_frame and '候选由谁提出' in x.text for x in s.shapes)]
    assert len(targets)==1
    page,target=targets[0]
    content=current_content(target)
    generated=Presentation();generated.slide_width=prs.slide_width;generated.slide_height=prs.slide_height
    canvas=draw(design.Page(generated,page,len(prs.slides)),content)
    canvas.image.save(RUN/f'page-{page:02d}.png')
    (RUN/f'page-{page:02d}.layout.json').write_text(json.dumps(canvas.layout,ensure_ascii=False,indent=2))
    assert not canvas.issues,canvas.issues
    text_boxes=[x for x in canvas.layout if x['kind']=='text']
    overlap=[]
    for i,a in enumerate(text_boxes):
        for b in text_boxes[i+1:]:
            w=min(a['x']+a['w'],b['x']+b['w'])-max(a['x'],b['x'])
            h=min(a['y']+a['h'],b['y']+b['h'])-max(a['y'],b['y'])
            if w>.025 and h>.025:overlap.append([a['text'][:50],b['text'][:50]])
    assert not overlap,overlap
    assert not canvas.pending_links
    assert not canvas.slide._element.xpath('//@r:embed | //@r:link | //a:hlinkClick')
    root=deepcopy(target._element);c_sld=root.find(qn('p:cSld'))
    c_sld.replace(c_sld.find(qn('p:spTree')),deepcopy(canvas.slide._element.cSld.spTree))
    notes=deepcopy(target.notes_slide._element)
    body=next(s for s in notes.iter(qn('p:sp')) if any(n.get('type')=='body' for n in s.iter(qn('p:ph'))))
    body.replace(body.find(qn('p:txBody')),deepcopy(canvas.slide.notes_slide.notes_text_frame._txBody))
    replacements={partnames[id(target.part)]:xml_bytes(root),partnames[id(target.notes_slide.part)]:xml_bytes(notes)}
    with ZipFile(BytesIO(original)) as source:
        buf=BytesIO()
        with ZipFile(buf,'w',ZIP_DEFLATED) as dest:
            for item in source.infolist():dest.writestr(deepcopy(item),replacements.get(item.filename,source.read(item.filename)))
        result=buf.getvalue()
        with ZipFile(BytesIO(result)) as check:
            assert check.testzip() is None
            assert check.namelist()==source.namelist()
            differences=[name for name in source.namelist() if source.read(name)!=check.read(name)]
            assert set(differences).issubset(replacements)
    checked=Presentation(BytesIO(result))
    assert [s.slide_id for s in checked.slides]==[s.slide_id for s in prs.slides]
    for i,(old,new) in enumerate(zip(prs.slides,checked.slides),1):
        if i!=page:assert old._element.xml==new._element.xml
    assert all(min(x.left,x.top)>=0 and x.left+x.width<=prs.slide_width+100 and x.top+x.height<=prs.slide_height+100 for x in checked.slides[page-1].shapes)
    # The user's current route A wording remains unchanged after removing line wraps.
    new_text=''.join(unbreak(x.text) for x in checked.slides[page-1].shapes if x.has_text_frame)
    assert all(a in new_text for a in content['a'])
    manifest={'pptx':str(OUT),'updated_page':page,'slide_count':len(prs.slides),'preview_only':preview_only,'before_sha256':before,'after_sha256':sha256(result).hexdigest(),'changed_package_entries':differences,'other_entries_byte_identical':True,'route_a_wording_preserved':True,'layout_warnings':canvas.issues,'overlaps':overlap,'table_headers':HEADERS,'table_rows':ROWS,'takeaway_preserved':content['band']}
    (RUN/'validation.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    if not preview_only:
        assert sha256(OUT.read_bytes()).hexdigest()==before,'Newer user save detected; read it before replacing.'
        backup=RUN/f'before_route_b_{before[:12]}.zip'
        if not backup.exists():
            with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr('MolHands.pptx',original)
        OUT.write_bytes(result)
        policy_path=ROOT/'runs/research-deck-20261114/editing_policy.json'
        policy=json.loads(policy_path.read_text());policy['latest_patch']=str(RUN/'validation.json');policy['authoritative_sha256']=sha256(result).hexdigest()
        policy['latest_instruction']='只更新现有方法页：路线B在同页改详细职责表格，路线A只排版不改措辞，其余页面保持原样。'
        policy_path.write_text(json.dumps(policy,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(manifest,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--preview-only',action='store_true');args=parser.parse_args()
    main(args.preview_only)
