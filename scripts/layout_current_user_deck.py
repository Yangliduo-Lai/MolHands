#!/usr/bin/env python3
"""Layout the user's current text; delete only the requested CIDD detail row."""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json,re
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED

from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches,Pt

import rebuild_ppt_research_story as design

ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'runs/research-rebuild-20261115/user-layout-refresh'
OUT=ROOT/'MolHands.pptx'
C=design.C


def normalized(text):
    return re.sub(r'\s+','',text)


def texts(slide):
    return Counter(normalized(s.text) for s in slide.shapes if s.has_text_frame and s.text.strip())


def reflow(text,keep_newlines=False):
    return (text if keep_newlines else text.replace('\n','')).replace('\v','\n').strip()


def balanced(text,size,width,bold=False):
    """Move layout breaks only, keeping short final lines with whole words."""
    output=[]
    for paragraph in text.split('\n'):
        wrapped=design.old.wrap(paragraph,size,width*.985,bold)
        lines=[[(char,strong) for value,strong in line for char in value] for line in wrapped]
        if len(lines)>1:
            target=design.old.measure('四个汉字',size,bold)
            while sum(design.old.measure(ch,size,strong) for ch,strong in lines[-1])<target and len(lines[-2])>7:
                unit=[lines[-2].pop()]
                if re.fullmatch(r'[A-Za-z0-9_./-]',unit[0][0]):
                    while lines[-2] and re.fullmatch(r'[A-Za-z0-9_./-]',lines[-2][-1][0]):unit.insert(0,lines[-2].pop())
                lines[-1]=unit+lines[-1]
        for line in lines:
            groups=[]
            for char,strong in line:
                if groups and groups[-1][1]==strong:groups[-1][0]+=char
                else:groups.append([char,strong])
            output.append(''.join('**'+value+'**' if strong else value for value,strong in groups))
    return '\n'.join(output)


def replace_label(shape,value):
    frame=shape.text_frame
    runs=[r for p in frame.paragraphs for r in p.runs]
    assert runs
    runs[0].text=value
    for run in runs[1:]:run.text=''


def draw_methods(source,page,total):
    by={s.shape_id:s for s in source.shapes}
    assert by[45].text.startswith('CIDD')
    assert all(k in by for k in [7,9,10,11,12,15,17,19,21,28,29,30,31,34,35,36,37,39,40,41,42])
    generated=Presentation();generated.slide_width=Inches(design.W);generated.slide_height=Inches(design.H)
    c=design.Page(generated,page,total)
    c.header(by[6].text,by[3].text)
    c.text(by[7].text,.52,1.4,12.28,.29,size=14,bold=True,color=C['ink'])
    c.line(.52,1.76,12.8,1.76,C['line'])
    for x,k in zip([.52,4.73,8.94],[9,10,11]):
        t=reflow(by[k].text);lead,tail=t.split('。',1)
        c.text(balanced('**'+lead+'。**'+tail,12.5,3.94),x,1.9,3.94,.65,size=12.5,line_height=1.16)
    c.text(by[12].text,.52,2.67,12.28,.3,size=14.5,bold=True,color=C['ink'])
    old_headers=[by[k].text for k in [15,17,19,21]]
    headers=['工作 / 定位','输入与方法概述','LLM 的设计与迭代','输出形式与实验结论']
    header_changes=list(zip(old_headers,headers))
    rows=[[reflow(by[k].text,keep_newlines=j==0) for j,k in enumerate(ids)]
          for ids in [[28,29,30,31],[34,35,36,37],[39,40,41,42]]]
    x,y=.52,3.09
    widths=[1.5,3.4,3.2,4.18]
    hh=.44;xx=x
    for t,w in zip(headers,widths):
        c.rect(xx,y,w,hh,C['ink'])
        c.text(t,xx+.1,y+.07,w-.2,hh-.09,size=12.1,bold=True,color=C['white'],line_height=1.16)
        xx+=w
    yy=y+hh
    size=12.5;leading=1.16;row_heights=[]
    for i,row in enumerate(rows):
        counts=[len(design.old.wrap(t,size,(w-.2)*.985,j==0)) for j,(t,w) in enumerate(zip(row,widths))]
        height=max(counts)*size/72*leading+.12
        row_heights.append(height)
        if i%2==0:c.rect(x,yy,sum(widths),height,C['shade'])
        xx=x
        for j,(t,w) in enumerate(zip(row,widths)):
            c.text(balanced(t,size,w-.2,j==0),xx+.1,yy+.055,w-.2,height-.09,size=size,bold=j==0,color=C['teal'] if j==0 else C['text'],line_height=leading)
            xx+=w
        c.line(x,yy+height,x+sum(widths),yy+height,C['light_line'],.6)
        yy+=height
    if yy>7.24:c.issues.append(f'Methods table ends below layout area: {yy:.3f}')
    for shape in c.slide.shapes:
        sppr=getattr(shape._element,'spPr',None)
        if sppr is not None:sppr.append(OxmlElement('a:effectLst'))
    c.image.save(RUN/f'page-{page:02d}.png')
    (RUN/f'page-{page:02d}.layout.json').write_text(json.dumps(c.layout,ensure_ascii=False,indent=2))
    boxes=[a for a in c.layout if a['kind']=='text']
    for i,a in enumerate(boxes):
        for b in boxes[i+1:]:
            width=min(a['x']+a['w'],b['x']+b['w'])-max(a['x'],b['x'])
            height=min(a['y']+a['h'],b['y']+b['h'])-max(a['y'],b['y'])
            if width>.025 and height>.025:c.issues.append('Overlapping text: '+a['text'][:30]+' / '+b['text'][:30])
    expected=texts(source)
    for k in [45,46,47,48]:expected.subtract([normalized(by[k].text)])
    for old,new in header_changes:expected.subtract([normalized(old)]);expected.update([normalized(new)])
    expected=+expected
    assert texts(c.slide)==expected,{'missing':list((expected-texts(c.slide)).elements()),'added':list((texts(c.slide)-expected).elements())}
    return c,row_heights,yy,header_changes


def layout_motivation(slide):
    matches=[s for s in slide.shapes if s.has_text_frame and '真实 SBDD 需要同时满足多种要求' in s.text]
    assert len(matches)==1
    shape=matches[0];original=shape.text
    shape.left=Inches(.53);shape.top=Inches(6.43);shape.width=Inches(12.2);shape.height=Inches(.78)
    frame=shape.text_frame;frame.word_wrap=True;frame.auto_size=MSO_AUTO_SIZE.NONE
    frame.margin_left=frame.margin_right=frame.margin_top=frame.margin_bottom=0
    for p in frame.paragraphs:
        p.line_spacing=Pt(13*1.17);p.space_before=p.space_after=Pt(0);p.font.size=Pt(13)
        for run in p.runs:
            run.font.size=Pt(13);run.font.name=design.old.FONT
            ea=run._r.get_or_add_rPr().find(qn('a:ea'))
            if ea is None:ea=OxmlElement('a:ea');run._r.get_or_add_rPr().append(ea)
            ea.set('typeface',design.old.EA_FONT)
    assert shape.text==original
    lines=len(design.old.wrap(original.replace('\v','\n'),13,12.2*.985))
    assert lines*13/72*1.17<=.78+.01,(lines,original)
    return {'shape_id':shape.shape_id,'lines':lines,'font_pt':13,'text_unchanged':True}


def preview_existing(slide,index,total):
    p=Presentation();p.slide_width=Inches(design.W);p.slide_height=Inches(design.H)
    c=design.Page(p,index,total)
    for shape in slide.shapes:
        x,y,w,h=[v/914400 for v in [shape.left,shape.top,shape.width,shape.height]]
        if shape.shape_type==MSO_SHAPE_TYPE.LINE:
            c.line(x,y,x+w,y+h,C['line']);continue
        try:
            if shape.fill.type==1:
                ink='#'+str(shape.fill.fore_color.rgb)
                c.rect(x,y,w,h,ink)
        except (AttributeError,TypeError,ValueError):pass
        if not shape.has_text_frame or not shape.text.strip():continue
        runs=[r for p in shape.text_frame.paragraphs for r in p.runs if r.text]
        if not runs:continue
        first=runs[0];size=first.font.size.pt if first.font.size else 13
        try:ink='#'+str(first.font.color.rgb)
        except (AttributeError,TypeError,ValueError):ink=C['text']
        c.text(shape.text.replace('\v','\n'),x,y,w,h,size=size,bold=bool(first.font.bold),color=ink,line_height=1.17 if shape.shape_id==136 else 1.2)
    c.image.save(RUN/f'page-{index:02d}.png')
    return c.issues


def xml_bytes(root):
    return etree.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True)


def main(preview_only=False):
    RUN.mkdir(parents=True,exist_ok=True)
    original=OUT.read_bytes();before=sha256(original).hexdigest()
    backup=RUN/f'before_layout_{before[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr('MolHands.pptx',original)
    r=Presentation(BytesIO(original))
    parts={id(p):str(p.partname).lstrip('/') for p in r.part.package.iter_parts()}
    before_xml={id(p):xml_bytes(p._element) for p in r.part.package.iter_parts() if getattr(p,'_element',None) is not None}
    before_text={s.slide_id:texts(s) for s in r.slides}
    methods=[(i,s) for i,s in enumerate(r.slides,1) if any(x.has_text_frame and x.text.startswith('CIDD\n专用模型协作') for x in s.shapes)]
    assert len(methods)==1
    page,target=methods[0]
    removed_texts=[normalized(next(x for x in target.shapes if x.shape_id==k).text) for k in [45,46,47,48]]
    canvas,heights,bottom,header_changes=draw_methods(target,page,len(r.slides))
    assert not canvas.issues,canvas.issues
    target._element.cSld.replace(target._element.cSld.spTree,deepcopy(canvas.slide._element.cSld.spTree))
    target.__dict__.pop('shapes',None)
    motive_page,motive_slide=next((i,s) for i,s in enumerate(r.slides,1) if any(x.has_text_frame and '真实 SBDD 需要同时满足多种要求' in x.text for x in s.shapes))
    motive=layout_motivation(motive_slide)
    allowed_changes=[]
    for i,s in enumerate(r.slides,1):
        for shape in s.shapes:
            if shape.has_text_frame and re.fullmatch(r'\d{2}\s*/\s*\d{2}',shape.text.strip()):
                previous=normalized(shape.text);value=f'{i:02d} / {len(r.slides):02d}'
                replace_label(shape,value)
                allowed_changes.append((s.slide_id,previous,normalized(value)))
    contents=next(s for s in r.slides if any(x.has_text_frame and x.text=='目录' for x in s.shapes))
    chapter_ids=[258,262,267,271]
    positions={s.slide_id:i for i,s in enumerate(r.slides,1)}
    appendix=positions[277]
    starts=[positions[k] for k in chapter_ids]
    ranges=[f'{start:02d}–{end:02d}' for start,end in zip(starts,[starts[1]-1,starts[2]-1,starts[3]-1,appendix-1])]
    by={x.shape_id:x for x in contents.shapes}
    for shape_id,value in zip([10,15,20,25],ranges):
        previous=normalized(by[shape_id].text);replace_label(by[shape_id],value)
        allowed_changes.append((contents.slide_id,previous,normalized(value)))
    for s in r.slides:
        expected=before_text[s.slide_id].copy()
        if s.slide_id==target.slide_id:
            expected.subtract(removed_texts)
            for old,new in header_changes:expected.subtract([normalized(old)]);expected.update([normalized(new)])
        for slide_id,old,new in allowed_changes:
            if slide_id==s.slide_id:expected.subtract([old]);expected.update([new])
        assert +expected==texts(s),{'page':positions[s.slide_id],'missing':list((+expected-texts(s)).elements()),'added':list((texts(s)-(+expected)).elements())}
    preview_issues=preview_existing(motive_slide,motive_page,len(r.slides))
    replacements={parts[id(p)]:xml_bytes(p._element) for p in r.part.package.iter_parts() if id(p) in before_xml and xml_bytes(p._element)!=before_xml[id(p)]}
    with ZipFile(BytesIO(original)) as a:
        buf=BytesIO()
        with ZipFile(buf,'w',ZIP_DEFLATED) as b:
            for info in a.infolist():b.writestr(deepcopy(info),replacements.get(info.filename,a.read(info.filename)))
        result=buf.getvalue()
        with ZipFile(BytesIO(result)) as b:
            assert b.testzip() is None
            diffs=[name for name in a.namelist() if a.read(name)!=b.read(name)]
            assert set(diffs)==set(replacements)
            assert all(name.startswith('ppt/slides/slide') and name.endswith('.xml') for name in diffs)
    check=Presentation(BytesIO(result));assert len(check.slides)==len(r.slides)
    assert [s.slide_id for s in check.slides]==[s.slide_id for s in r.slides]
    out_of_bounds=[(i,x.shape_id) for i,s in enumerate(check.slides,1) for x in s.shapes if min(x.left,x.top)<0 or x.left+x.width>r.slide_width+100 or x.top+x.height>r.slide_height+100]
    assert not out_of_bounds,out_of_bounds
    manifest={'preview_only':preview_only,'slides':len(r.slides),'before_sha256':before,'after_sha256':sha256(result).hexdigest(),'methods_page':page,'removed_row':'CIDD · 专用模型协作','selected_body_text_preserved_ignoring_layout_whitespace':True,'reclassified_column_labels':header_changes,'other_CIDD_mentions_preserved':True,'methods_table_row_heights':heights,'methods_table_bottom':bottom,'motivation':motive,'chapter_ranges':ranges,'changed_package_entries':diffs,'all_non_slide_parts_byte_identical':True,'notes_images_links_and_slide_ids_preserved':True,'layout_warnings':canvas.issues,'motivation_preview_warnings':preview_issues}
    (RUN/'validation.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    if not preview_only:
        assert sha256(OUT.read_bytes()).hexdigest()==before,'Newer user save detected; re-read latest deck.'
        OUT.write_bytes(result)
        policy_path=ROOT/'runs/research-deck-20261114/editing_policy.json'
        policy=json.loads(policy_path.read_text());policy.update(latest_instruction='以用户当前选定信息为准重新排版；只删现有方法页CIDD行，不改其他文字判断，保留用户此前删除内容。',latest_patch=str(RUN/'validation.json'),authoritative_sha256=sha256(result).hexdigest())
        policy_path.write_text(json.dumps(policy,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(manifest,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--preview-only',action='store_true');args=parser.parse_args()
    main(args.preview_only)
