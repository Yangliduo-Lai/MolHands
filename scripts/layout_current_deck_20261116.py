#!/usr/bin/env python3
"""Restyle the current user-authored deck, preserving body text and notes.

No historical presentation content is an input. Only slide XML is patched.
Navigation is reconciled to the chapters that remain in the current deck.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import re
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

import build_research_deck as fonts

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'MolHands.pptx'
RUN=ROOT/'runs/full-layout-20261116'
RUN.mkdir(exist_ok=True)
C={'ink':'142C44','text':'273849','muted':'617181','teal':'087D82','line':'CBD5DE','shade':'F3F6F8'}
META=[]


def serialize(element):
    return etree.tostring(element,encoding='UTF-8',xml_declaration=True,standalone=True)


def rgb(value):return RGBColor.from_string(value.lstrip('#'))
def ids(slide):return {sh.shape_id:sh for sh in slide.shapes}
def pos(sh):return [getattr(sh,k)/12700 for k in ['left','top','width','height']]


def box(sh,x=None,y=None,w=None,h=None):
    for key,value in zip(['left','top','width','height'],[x,y,w,h]):
        if value is not None:setattr(sh,key,Pt(max(0,value)))
    return sh


def style(sh,size=None,bold=None,ink=None,align=None,middle=None,leading=1.17):
    if not sh.has_text_frame:return sh
    tf=sh.text_frame;tf.word_wrap=True;tf.auto_size=MSO_AUTO_SIZE.NONE
    tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
    if middle is not None:tf.vertical_anchor=MSO_ANCHOR.MIDDLE if middle else MSO_ANCHOR.TOP
    for p in tf.paragraphs:
        pp=p._p.get_or_add_pPr();pp.set('hangingPunct','0');pp.set('eaLnBrk','1');pp.set('latinLnBrk','0')
        if size is not None:p.font.size=Pt(size);p.line_spacing=Pt(size*leading)
        p.space_before=p.space_after=Pt(0)
        if align is not None:p.alignment={'left':PP_ALIGN.LEFT,'center':PP_ALIGN.CENTER,'right':PP_ALIGN.RIGHT}[align]
        for r in p.runs:
            if size is not None:r.font.size=Pt(size)
            if bold is not None:r.font.bold=bold
            if ink:r.font.color.rgb=rgb(ink)
            r.font.name='Arial'
            rp=r._r.get_or_add_rPr();rp.set('lang','zh-CN');rp.set('dirty','0');rp.set('noProof','1')
            for tag,face in [('a:latin','Arial'),('a:ea','Heiti SC')]:
                el=rp.find('{http://schemas.openxmlformats.org/drawingml/2006/main}'+tag.split(':')[1])
                if el is None:el=OxmlElement(tag);rp.append(el)
                el.set('typeface',face)
    return sh


def size_of(sh,default=12.5):
    fs=[r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.text and r.font.size]
    return fs[0] if fs else default


def line_count(sh,size):
    bold=any(r.font.bold for p in sh.text_frame.paragraphs for r in p.runs)
    return sum(max(1,len(fonts.wrap(p.text.replace('\v','\n'),size,sh.width/914400*.97,bold))) for p in sh.text_frame.paragraphs)


def fit(sh,size,min_size=None,leading=1.17,**kwargs):
    if min_size is None:min_size=size
    while size>min_size and line_count(sh,size)*size*leading>sh.height/12700-.5:
        size=max(min_size,round(size-.15,2))
    # Avoid a short trailing fragment without inserting hard layout line breaks.
    if '\n' not in sh.text and '\v' not in sh.text:
        strong=any(r.font.bold for p in sh.text_frame.paragraphs for r in p.runs)
        def tail_ok(fs):
            lines=fonts.wrap(sh.text,fs,sh.width/914400*.97,strong)
            tail=sum(fonts.measure(t,fs,b) for t,b in lines[-1])*72/fonts.SCALE
            return len(lines)==1 or tail>=min(fs*3.0,sh.width/12700*.16)
        if not tail_ok(size):
            candidate=size
            while candidate>min_size:
                candidate=max(min_size,round(candidate-.1,2))
                if tail_ok(candidate):size=candidate;break
    style(sh,size=size,leading=leading,**kwargs)
    return sh


def label(sh,value,page,kind):
    old=sh.text
    if old==value:return
    first=True
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            r.text=value if first else '';first=False
    if first:sh.text_frame.paragraphs[0].add_run().text=value
    META.append({'page':page,'kind':kind,'old':old,'new':value})


def remove(slide,sh,page,kind):
    if sh.has_text_frame and sh.text.strip():META.append({'page':page,'kind':kind,'old':sh.text,'new':None})
    sh._element.getparent().remove(sh._element)


def background(slide,x,y,w,h,fill):
    sh=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,Pt(x),Pt(y),Pt(w),Pt(h))
    sh.fill.solid();sh.fill.fore_color.rgb=rgb(fill);sh.line.fill.background()
    sh._element.spPr.append(OxmlElement('a:effectLst'))
    slide.shapes._spTree.remove(sh._element);slide.shapes._spTree.insert(2,sh._element)
    return sh


def interpolate(v,old,new):
    n=0
    if v>=old[-1]:n=len(old)-2
    else:
        for k in range(len(old)-1):
            if old[k]<=v<old[k+1]:n=k;break
    return new[n]+(v-old[n])/(old[n+1]-old[n])*(new[n+1]-new[n])


def table(slide,top,hh,rows,widths,new_top,new_hh,new_rows,new_widths,
          body=13,head=12,alignments=None,first_bold=True,old_x=36.72,new_x=35):
    oy=[top,top+hh];ny=[new_top,new_top+new_hh]
    for h,nh in zip(rows,new_rows):oy.append(oy[-1]+h);ny.append(ny[-1]+nh)
    ox=[old_x];nx=[new_x]
    for a,b in zip(widths,new_widths):ox.append(ox[-1]+a);nx.append(nx[-1]+b)
    for sh in list(slide.shapes):
        x,y,w,h=pos(sh)
        if not (top-.05<=y<=oy[-1]+.05):continue
        if x<old_x-.5 or x>ox[-1]+.5:continue
        col=next((k for k in range(len(widths)) if ox[k]-.2<=x<ox[k+1]-.2),len(widths)-1)
        xx=interpolate(x,ox,nx);yy=interpolate(y,oy,ny)
        ww=interpolate(x+w,ox,nx)-xx;hh1=interpolate(y+h,oy,ny)-yy
        box(sh,xx,yy,ww,hh1)
        if sh.has_text_frame and sh.text.strip():
            is_head=y<top+hh-.1
            alignment=(alignments[col] if alignments else 'left')
            if is_head:alignment='left' if col==0 else 'center'
            fs=head if is_head else body
            if not is_head and col==0 and first_bold:style(sh,bold=True)
            fit(sh,fs,min_size=fs-.5,align=alignment,middle=True)
    return ny[-1]


def move_block(slide,lo,hi,new_y,new_h):
    for sh in slide.shapes:
        x,y,w,h=pos(sh)
        if lo-.05<=y<=hi+.05:
            box(sh,y=new_y+(y-lo)*new_h/(hi-lo),h=h*new_h/(hi-lo))


def textmove(by,key,x,y,w,h,size=None,**kwargs):
    if key not in by:return
    sh=box(by[key],x,y,w,h)
    if sh.has_text_frame and sh.text.strip():fit(sh,size or size_of(sh),min_size=(size or size_of(sh))-.4,**kwargs)


def base(prs):
    for n,s in enumerate(prs.slides,1):
        for sh in s.shapes:
            if sh.has_text_frame:
                style(sh)
                if re.fullmatch(r'\d{2}\s*/\s*\d{2}',sh.text.strip()):
                    label(sh,f'{n:02d} / {len(prs.slides):02d}',n,'page_counter')
                    box(sh,856,17,69,15);style(sh,9.2,ink=C['muted'],align='right')
                elif sh.text.strip()=='MOLHANDS':
                    box(sh,35,17,105,15);style(sh,9.2,bold=True,ink=C['teal'])
                elif sh.top/12700<35 and sh.text.strip():
                    if sh.text.startswith('04 /'):label(sh,'03 /'+sh.text.split('/',1)[1],n,'chapter_number')
                    if sh.text=='第 04 章':label(sh,'第 03 章',n,'chapter_number')
                    box(sh,150,17,660,15);style(sh,9.2,ink=C['muted'])
                elif 40<=sh.top/12700<90 and sh.text.strip():
                    box(sh,35,54,890,36);fit(sh,24,23.5,bold=True,ink=C['ink'])
                elif sh.text.startswith('依据：'):
                    box(sh,35,518,890,15);style(sh,8.9,ink=C['muted'])
            sppr=getattr(sh._element,'spPr',None)
            if sppr is not None:
                for e in list(sppr):
                    if etree.QName(e).localname in ['effectLst','effectDag']:sppr.remove(e)
                sppr.append(OxmlElement('a:effectLst'))


def cover(s):
    b=ids(s)
    textmove(b,7,35,115,890,56,34,bold=True,ink=C['ink'])
    textmove(b,8,36,184,888,43,15.4,ink=C['text'])
    box(b[9],35,249,890,0)
    for i,(title,rule,body) in enumerate([(10,11,12),(13,14,15),(16,17,18)]):
        x=35+i*304
        background(s,x,272,282,161,'F3F6F8')
        textmove(b,title,x+14,287,254,24,14.7,bold=True,ink=C['ink'])
        box(b[rule],x+14,319,254,0)
        textmove(b,body,x+14,336,254,83,13.7)
    textmove(b,19,36,496,888,18,10.5,ink=C['muted'])


def toc(s):
    b=ids(s)
    # Navigation entries with no corresponding remaining slides are removed.
    for k in [17,18,19,20,21,27]:
        if k in b:remove(s,b[k],2,'obsolete_navigation')
    sets=[([7,8,9,10,11],154,'01','03–05'),([12,13,14,15,16],264,'02','06–09'),([22,23,24,25,26],374,'03','10–15')]
    for keys,y,num,span in sets:
        a,t,d,r,l=[b[k] for k in keys]
        label(a,num,2,'chapter_number');label(r,span,2,'toc_range')
        textmove(b,keys[0],42,y+2,56,32,22,bold=True,ink=C['teal'])
        textmove(b,keys[1],128,y,650,30,19,bold=True,ink=C['ink'])
        textmove(b,keys[2],129,y+40,650,26,13.7,ink=C['muted'])
        textmove(b,keys[3],818,y+8,106,24,13.5,ink=C['teal'],align='right')
        box(l,42,y+82,882,0)


def divider(s,page,num):
    b=ids(s)
    label(b[7],num,page,'chapter_number')
    textmove(b,7,40,176,150,96,72,bold=True,ink=C['teal'])
    textmove(b,8,220,194,704,58,30,bold=True,ink=C['ink'])
    for k in [14,15]:
        if k in b:remove(s,b[k],page,'obsolete_navigation')
    for i,(line,txt) in enumerate([(10,11),(12,13),(16,17)]):
        x=40+i*302
        box(b[line],x,460,276,0)
        textmove(b,txt,x,475,276,24,12.5)


def page4(s):
    b=ids(s)
    textmove(b,7,36,112,888,52,14.2)
    textmove(b,8,36,187,888,23,14.5,bold=True)
    box(b[9],36,217,888,0)
    # Keep all six steps and their connectors, changing only geometry.
    for i,(bg,stripe,num,title,body) in enumerate([(10,11,12,13,14),(18,19,20,21,22),(26,27,28,29,30),(34,35,36,37,38),(42,43,44,45,46),(50,51,52,53,54)]):
        x=36+i*150
        box(b[bg],x,240,135,119);b[bg].fill.fore_color.rgb=rgb('F6F8FA')
        box(b[stripe],x,240,2.5,119)
        textmove(b,num,x+10,249,20,21,11.8,bold=True,ink=C['teal'])
        textmove(b,title,x+35,248,94,28,13.1,bold=True)
        textmove(b,body,x+10,289,115,61,13.0)
    box(b[55],335,381,445,0)
    textmove(b,56,276,397,560,46,13.3,bold=True,ink=C['teal'],align='center')


def page5(s):
    b=ids(s)
    for k in [8,10,12]:style(b[k],11.6,bold=True)
    for k in [14,16]:box(b[k],y=127,h=7.5,w=7.5)
    for k in [15,17]:box(b[k],y=122,h=17);style(b[k],10.9)
    table(s,169.92,38.88,[27.72]*9,[192.176,90.874,99.812,85.66,110.986,93.854,110.986,99.812],
          146,40,[30]*9,[193,91,100,86,111,94,112,103],body=12.0,head=11.6,
          alignments=['left']+['center']*7)
    textmove(b,136,36,466,888,57,12.8)


def page7(s):
    table(s,119,25,[348/11]*11,[65,111,232,210,272],111,29,[34.6]*11,[65,111,232,210,272],
          body=10.5,head=10.8,first_bold=False,old_x=35)
    for sh in s.shapes:
        if sh.has_text_frame and sh.text.strip() and sh.left/12700<103 and sh.top/12700>140:
            fit(sh,10.6,10.2,bold=True,align='center',middle=True)
        if sh.name=='methods-09-evaluation':box(sh,w=262)


def page8(s):
    b=ids(s)
    for k in [8,11,14]:style(b[k],11.8,bold=True);box(b[k],h=17)
    for k in [9,12,15]:style(b[k],10.7);box(b[k],h=16)
    textmove(b,18,36,153,888,17,11.0)
    table(s,174,27,[44,44,44,49,49],[143,228,112,176,231],178,30,[56,56,56,63,63],[143,228,112,176,231],
          body=12.0,head=11.1,first_bold=False,old_x=35)
    for sh in s.shapes:
        if not sh.has_text_frame or not sh.text.strip():continue
        name=sh.name
        if name.startswith('metric-explanation'):fit(sh,10.8,10.5,middle=False)
        elif name.startswith('metric-'):fit(sh,11.8,11.25,middle=False)
        elif name.startswith('llm-values'):fit(sh,13.0,12.7,bold=True,middle=True)
        elif name.startswith('specialist-name'):fit(sh,10.8,10.5,middle=False)
        elif name.startswith('specialist-values'):fit(sh,12.6,12.3,middle=False)
        elif name.startswith('interpretation'):fit(sh,12.0,11.6,middle=True)
        elif name.startswith('task-group'):fit(sh,11.3,10.7,bold=True,middle=False)
        elif name.startswith('task-definition'):fit(sh,10.3,9.9,middle=False)


def page9(s):
    b=ids(s)
    for sh in s.shapes:
        if not sh.has_text_frame or not sh.text.strip():continue
        if re.fullmatch('point-\\d-headline',sh.name):fit(sh,14.5,14.0,bold=True)
        elif re.fullmatch('point-\\d-body1',sh.name):fit(sh,12.2,11.7)
        elif re.fullmatch('point-\\d-body2',sh.name):fit(sh,11.9,11.5)
        elif re.fullmatch('point-\\d-evidence',sh.name):box(sh,h=23);fit(sh,9.5,9.3)
    textmove(b,33,36,474,888,23,12.7,bold=True)
    textmove(b,34,36,499,888,15,10.4)
    textmove(b,35,36,518,888,15,8.9)
    for sh in s.shapes:
        if not sh.has_text_frame or not sh.text.strip():
            x,y,w,h=pos(sh)
            if abs(y-477)<.1:box(sh,y=465)


def page11(s):
    b=ids(s)
    textmove(b,7,36,112,888,38,13.4)
    table(s,188.64,31.68,[33.12]*5,[198,295.2,390.96],164,34,[39]*5,[215,285,390],body=13.2,head=12.0)
    textmove(b,37,36,410,888,43,12.7)
    textmove(b,38,36,466,888,36,12.4)


def page12(s):
    b=ids(s)
    table(s,133.2,31.68,[48.24]*5,[129.6,370.8,383.76],120,34,[55]*5,[143,365,382],body=13.1,head=12.0)
    textmove(b,36,36,441,888,37,12.7)
    box(b[37],35,484,890,0)
    textmove(b,38,36,493,888,24,12.7,bold=True)


def page13(s):
    b=ids(s)
    textmove(b,7,36,109,888,23,14.5,bold=True)
    box(b[8],36,138,888,0)
    move_block(s,174.96,269.28,150,100)
    for k in [12,20,28,36]:fit(b[k],13.3,13.0,bold=True)
    for k in [13,21,29,37]:fit(b[k],13.0,12.7)
    table(s,289.44,31.68,[34.56]*4,[176.4,707.76],273,33,[42]*4,[192,698],body=13.0,head=12.0)
    textmove(b,56,36,483,888,30,12.2)


def page14(s):
    b=ids(s)
    table(s,134.64,31.68,[35.28]*5,[276.78,115.325,115.325,126.858,111.481,138.39],
          119,34,[39]*5,[280,116,116,126,108,144],body=13.0,head=11.9,
          alignments=['left','right','right','right','right','center'])
    textmove(b,57,36,368,421,23,14.3,bold=True)
    textmove(b,60,494,368,431,23,14.3,bold=True)
    box(b[58],36,398,421,0);box(b[61],494,398,431,0)
    textmove(b,59,37,410,419,53,13.1)
    textmove(b,62,495,410,429,53,13.1)
    box(b[63],35,484,890,0)
    textmove(b,64,36,493,888,23,12.7,bold=True)


def page15(s):
    b=ids(s)
    table(s,133.2,31.68,[57.6]*4,[187.2,371.52,325.44],120,34,[64.5]*4,[197,365,328],body=13.1,head=12.0)
    textmove(b,31,36,430,888,43,12.7)
    box(b[32],35,484,890,0)
    textmove(b,33,36,493,888,25,12.7,bold=True)


def render(slide,path):
    im=Image.new('RGB',(1920,1080),'white');d=ImageDraw.Draw(im)
    for sh in slide.shapes:
        x,y,w,h=pos(sh)
        try:
            if sh.shape_type==MSO_SHAPE_TYPE.LINE:
                ink='#'+str(sh.line.color.rgb);d.line((x*2,y*2,(x+w)*2,(y+h)*2),fill=ink,width=max(1,round((sh.line.width.pt if sh.line.width else .5)*2)))
                continue
            if sh.fill.type==1:d.rectangle((x*2,y*2,(x+w)*2,(y+h)*2),fill='#'+str(sh.fill.fore_color.rgb))
        except (ValueError,AttributeError,TypeError):pass
        if not sh.has_text_frame or not sh.text.strip():continue
        lines=[]
        for p in sh.text_frame.paragraphs:
            runs=[r for r in p.runs if r.text]
            first=runs[0] if runs else None
            fs=first.font.size.pt if first and first.font.size else p.font.size.pt if p.font.size else 12
            bold=bool(first.font.bold) if first else False
            try:ink='#'+str(first.font.color.rgb)
            except (AttributeError,TypeError,ValueError):ink='#273849'
            leading=p.line_spacing.pt if isinstance(p.line_spacing,int) else fs*1.17
            for spans in fonts.wrap(p.text.replace('\v','\n'),fs,w/72*.97,bold):
                lines.append((spans,fs,bold,ink,p.alignment,leading))
        used=sum(t[5] for t in lines)
        va=sh.text_frame.vertical_anchor
        yy=y+(h-used)/2 if va==MSO_ANCHOR.MIDDLE else y+h-used if va==MSO_ANCHOR.BOTTOM else y
        for spans,fs,bold,ink,alignment,leading in lines:
            length=sum(fonts.measure(t,fs,b) for t,b in spans)*72/fonts.SCALE
            xx=x+(w-length)/2 if alignment==PP_ALIGN.CENTER else x+w-length if alignment==PP_ALIGN.RIGHT else x
            for text,strong in spans:
                for chunk,ea in fonts.language_runs(text):
                    face=ImageFont.truetype(fonts.FONT_FILES[(ea,strong)],round(fs*2))
                    d.text((xx*2,(yy+fs*.88)*2),chunk,font=face,fill=ink,anchor='ls');xx+=face.getlength(chunk)/2
            yy+=leading
    im.save(path)


def main(apply=False):
    META.clear();data=OUT.read_bytes();digest=sha256(data).hexdigest();prs=Presentation(BytesIO(data))
    assert len(prs.slides)==15,'Review current structure before applying.'
    before={s.slide_id:Counter(sh.text for sh in s.shapes if sh.has_text_frame and sh.text.strip()) for s in prs.slides}
    before_ids=[s.slide_id for s in prs.slides]
    original_parts={str(s.part.partname).lstrip('/'):serialize(s._element) for s in prs.slides}
    backup=RUN/f'before_layout_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup,'w',ZIP_DEFLATED) as z:z.writestr(OUT.name,data)
    base(prs)
    for n,s in enumerate(prs.slides,1):
        if n==1:cover(s)
        elif n==2:toc(s)
        elif n in [3,6,10]:divider(s,n,{3:'01',6:'02',10:'03'}[n])
        else:{4:page4,5:page5,7:page7,8:page8,9:page9,11:page11,12:page12,13:page13,14:page14,15:page15}[n](s)
    assert [s.slide_id for s in prs.slides]==before_ids
    checks=[]
    for n,s in enumerate(prs.slides,1):
        expected=before[s.slide_id].copy()
        for m in META:
            if m['page']==n:
                expected.subtract([m['old']])
                if m['new'] is not None:expected.update([m['new']])
        after=Counter(sh.text for sh in s.shapes if sh.has_text_frame and sh.text.strip())
        assert +expected==after,{'page':n,'missing':list((+expected-after).elements()),'added':list((after-(+expected)).elements())}
        for sh in s.shapes:
            if sh.has_text_frame and sh.text.strip():
                fs=size_of(sh);used=line_count(sh,fs)*fs*1.17
                checks.append({'page':n,'shape_id':sh.shape_id,'name':sh.name,'text':sh.text,'font':fs,'estimated_h':round(used,2),'h':round(sh.height/12700,2),'x':round(sh.left/12700,2),'y':round(sh.top/12700,2),'w':round(sh.width/12700,2)})
    (RUN/'text_conservation.json').write_text(json.dumps({'source_sha256':digest,'body_text_preserved':True,'page_order_preserved':True,'metadata_changes':META},ensure_ascii=False,indent=2))
    (RUN/'layout_checks.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2))
    previews=RUN/'previews';previews.mkdir(exist_ok=True)
    for n,s in enumerate(prs.slides,1):render(s,previews/f'page-{n:02d}.png')
    contact=Image.new('RGB',(1440,1500),'#E7ECF0');d=ImageDraw.Draw(contact)
    for n in range(1,16):
        im=Image.open(previews/f'page-{n:02d}.png');im.thumbnail((462,260));x=((n-1)%3)*480+9;y=((n-1)//3)*300+25;contact.paste(im,(x,y));d.text((x,y-19),f'{n:02d}',fill='#142C44')
    contact.save(RUN/'after-contact.png')
    patches={str(s.part.partname).lstrip('/'):serialize(s._element) for s in prs.slides if serialize(s._element)!=original_parts[str(s.part.partname).lstrip('/')]}
    report={'source_sha256':digest,'slide_count':15,'applied':apply,'body_text_preserved':True,'notes_preserved':True,'slide_order_preserved':True,'modified_parts':list(patches),'metadata_changes':META,'textframes_checked':len(checks)}
    if apply:
        assert OUT.read_bytes()==data,'User file changed while formatting; aborting.'
        stream=BytesIO()
        with ZipFile(BytesIO(data)) as a,ZipFile(stream,'w') as b:
            for info in a.infolist():b.writestr(info,patches.get(info.filename,a.read(info.filename)))
        updated=stream.getvalue()
        with ZipFile(BytesIO(data)) as a,ZipFile(BytesIO(updated)) as b:
            changed=[k for k in a.namelist() if a.read(k)!=b.read(k)]
            assert set(changed)==set(patches),changed
        check=Presentation(BytesIO(updated));assert len(check.slides)==15
        OUT.write_bytes(updated);report['sha256_after']=sha256(updated).hexdigest()
    (RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    estimated=[x for x in checks if x['estimated_h']>x['h']+1.8]
    print(json.dumps({'applied':apply,'source':digest,'slide_count':15,'body_text_preserved':True,'textframes':len(checks),'estimated_overflow':estimated},ensure_ascii=False))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');main(p.parse_args().apply)
