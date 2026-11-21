#!/usr/bin/env python3
"""Enable native wrapping and undo only identified layout line breaks."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json,re
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED

from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'MolHands.pptx'
RUN=ROOT/'runs/research-rebuild-20261115/auto-wrap'
MERGE={
 1:[12,15,18],4:[7],7:[9,10,23,28,29,35],
 9:[9,10,11,14,15,16],12:[12,17,22,27,32,37],13:[15,19,24,28],
 15:[37],16:[28,33],18:[59,62],19:[15,19,24,28],
 21:[10,11,12,13],22:[10,11,12,13],23:[10,11,12,13],24:[10,11,12,13],25:[11,32],
}
# These are user-authored paragraph/list boundaries, not layout decisions.
GROUPS={
 (7,22):[[1],[2,3]],
 (7,24):[[1],[2],[3],[4]],
 (7,25):[[1],[2],[3,4,5]],
 (7,30):[[1,2],[3,4]],
 (7,34):[[1,2],[3,4,5]],
 (7,36):[[1],[2],[3,4,5]],
}
KEEP={
 (4,k) for k in [14,22,30,38,46,54]
}|{(5,k) for k in [21,23,25,27,29,31,33,136]}|{(11,8),(16,23)}|{(17,k) for k in [13,21,29,37]}


def norm(value):return re.sub(r'\s+','',value)


def element_text(node):return ''.join(node.itertext())


def merge_groups(frame,groups,url=False):
    original=frame.text
    paragraphs=list(frame._txBody.findall(qn('a:p')))
    assert sorted(n for g in groups for n in g)==list(range(1,len(paragraphs)+1)),(len(paragraphs),groups)
    merged=[]
    for group in groups:
        base=deepcopy(paragraphs[group[0]-1])
        for child in list(base):
            if child.tag not in {qn('a:pPr'),qn('a:endParaRPr')}:base.remove(child)
        end=base.find(qn('a:endParaRPr'))
        def append(node):
            if end is not None:base.insert(list(base).index(end),node)
            else:base.append(node)
        previous=''
        for n in group:
            p=paragraphs[n-1]
            content=[node for node in p if node.tag not in {qn('a:pPr'),qn('a:endParaRPr')}]
            value=''.join(node.text or '' for child in content for node in child.iter(qn('a:t')))
            if not url and previous and value and re.search(r'[A-Za-z0-9]$',previous) and re.match(r'[A-Za-z0-9]',value):
                spacer=OxmlElement('a:r')
                last_run=next((x for x in reversed(list(base)) if x.tag==qn('a:r')),None)
                if last_run is not None and last_run.find(qn('a:rPr')) is not None:spacer.append(deepcopy(last_run.find(qn('a:rPr'))))
                t=OxmlElement('a:t');t.text=' ';t.set('{http://www.w3.org/XML/1998/namespace}space','preserve');spacer.append(t);append(spacer)
            for child in content:append(deepcopy(child))
            previous=value
        merged.append(base)
    for p in paragraphs:frame._txBody.remove(p)
    for p in merged:frame._txBody.append(p)
    assert norm(original)==norm(frame.text)
    return len(paragraphs),len(merged)


def xml_bytes(node):return etree.tostring(node,encoding='UTF-8',xml_declaration=True,standalone=True)


def main():
    RUN.mkdir(exist_ok=True)
    original=OUT.read_bytes();before_hash=sha256(original).hexdigest()
    backup=RUN/f'before_wrap_{before_hash[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr('MolHands.pptx',original)
    r=Presentation(BytesIO(original))
    parts={id(p):str(p.partname).lstrip('/') for p in r.part.package.iter_parts()}
    before_xml={id(p):xml_bytes(p._element) for p in r.part.package.iter_parts() if getattr(p,'_element',None) is not None}
    geometry={};body={};source=[]
    enabled=0;merged=[];preserved=[];unclassified=[]
    for page,slide in enumerate(r.slides,1):
        for shape in slide.shapes:
            key=(page,shape.shape_id)
            geometry[key]=(shape.left,shape.top,shape.width,shape.height)
            if not shape.has_text_frame:continue
            frame=shape.text_frame;body[key]=shape.text
            source.append({'page':page,'id':shape.shape_id,'text':shape.text,'wrap':frame.word_wrap})
            count=len(frame.paragraphs)
            if key in GROUPS:
                groups=GROUPS[key]
                assert sum(map(len,groups))==count,(key,count,groups)
                a,b=merge_groups(frame,groups);merged.append({'page':page,'id':shape.shape_id,'before_paragraphs':a,'after_paragraphs':b,'groups':groups})
            elif shape.shape_id in MERGE.get(page,[]) and count>1:
                a,b=merge_groups(frame,[list(range(1,count+1))],url=page==25)
                merged.append({'page':page,'id':shape.shape_id,'before_paragraphs':a,'after_paragraphs':b})
            elif count>1:
                (preserved if key in KEEP else unclassified).append({'page':page,'id':shape.shape_id,'paragraphs':count})
            if frame.word_wrap is not True:enabled+=1
            frame.word_wrap=True
    (RUN/'current_user_source.json').write_text(json.dumps({'sha256':before_hash,'frames':source},ensure_ascii=False,indent=2))
    assert not unclassified,unclassified
    for page,slide in enumerate(r.slides,1):
        for shape in slide.shapes:
            key=(page,shape.shape_id)
            assert geometry[key]==(shape.left,shape.top,shape.width,shape.height)
            if shape.has_text_frame:
                assert norm(shape.text)==norm(body[key]),key
                assert shape.text_frame.word_wrap is True
    replacements={parts[id(p)]:xml_bytes(p._element) for p in r.part.package.iter_parts() if id(p) in before_xml and xml_bytes(p._element)!=before_xml[id(p)]}
    with ZipFile(BytesIO(original)) as a:
        buf=BytesIO()
        with ZipFile(buf,'w',ZIP_DEFLATED) as b:
            for info in a.infolist():b.writestr(deepcopy(info),replacements.get(info.filename,a.read(info.filename)))
        result=buf.getvalue()
        with ZipFile(BytesIO(result)) as b:
            assert b.testzip() is None
            differences=[n for n in a.namelist() if a.read(n)!=b.read(n)]
            assert set(differences)==set(replacements)
            assert all(n.startswith('ppt/slides/slide') and n.endswith('.xml') for n in differences)
    checked=Presentation(BytesIO(result));assert len(checked.slides)==len(r.slides)
    assert [s.slide_id for s in checked.slides]==[s.slide_id for s in r.slides]
    total=sum(s.has_text_frame for slide in checked.slides for s in slide.shapes)
    assert all(s.text_frame.word_wrap is True for slide in checked.slides for s in slide.shapes if s.has_text_frame)
    assert sha256(OUT.read_bytes()).hexdigest()==before_hash,'User saved newer changes; re-read.'
    OUT.write_bytes(result)
    manifest={'slides':len(r.slides),'before_sha256':before_hash,'after_sha256':sha256(result).hexdigest(),'text_frames_with_wrap_enabled':total,'frames_changed_to_wrap':enabled,'frames_with_layout_line_breaks_removed':len(merged),'paragraph_merges':merged,'semantic_paragraphs_preserved':preserved,'all_text_and_current_user_edits_preserved_ignoring_layout_whitespace':True,'all_shape_geometry_unchanged':True,'all_non_slide_parts_byte_identical':True,'changed_parts':differences}
    (RUN/'validation.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    policy_path=ROOT/'runs/research-deck-20261114/editing_policy.json';policy=json.loads(policy_path.read_text())
    policy.update(latest_instruction='全稿文本框启用原生自动换行；只合并已确认的排版硬断行，保留用户分段、编号、字体样式与所有当前文字。后续生成正文不得关闭word_wrap或预先按显示宽度拆段。',latest_patch=str(RUN/'validation.json'),authoritative_sha256=manifest['after_sha256'])
    policy_path.write_text(json.dumps(policy,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in manifest.items() if k not in ['paragraph_merges','semantic_paragraphs_preserved','changed_parts']},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
