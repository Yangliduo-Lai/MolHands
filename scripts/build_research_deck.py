#!/usr/bin/env python3
"""Dense, editable scientific presentation for MolHands.

The content file uses a 12-column by 10-row body grid. All diagrams, tables,
axes and text remain native PowerPoint elements. PNGs are separate previews.
Only one presentation is written: the project-root MolHands.pptx.
"""
import argparse
import json
import math
import re
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'runs/research-deck-20261114'
OUTPUT=ROOT/'MolHands.pptx'
W,H=13.333333,7.5
SCALE=150
FONT='Arial'
EA_FONT='Heiti SC'
FONT_FILES={
    (False,False):'/System/Library/Fonts/Supplemental/Arial.ttf',
    (False,True):'/System/Library/Fonts/Supplemental/Arial Bold.ttf',
    (True,False):'/System/Library/Fonts/STHeiti Light.ttc',
    (True,True):'/System/Library/Fonts/STHeiti Medium.ttc',
}
C={'ink':'#142C44','text':'#273849','muted':'#617181','teal':'#087D82',
   'line':'#CBD5DE','light_line':'#E5EAF0','shade':'#F3F6F8','teal_shade':'#EAF4F3',
   'white':'#FFFFFF','amber':'#8C671D','red':'#A34E4E','blue':'#315D86'}
PALETTE=[C['ink'],C['teal'],'#8594A3','#A28A68']


def rgb(value):
    return RGBColor.from_string(value.lstrip('#'))


def cjk(char):
    return ord(char)>=0x2E80


@lru_cache(maxsize=256)
def face(size,bold=False,east_asian=False):
    return ImageFont.truetype(FONT_FILES[(east_asian,bold)],round(size*SCALE/72))


def language_runs(text):
    pieces=[]
    for char in text:
        if not pieces or pieces[-1][1]!=cjk(char):pieces.append([char,cjk(char)])
        else:pieces[-1][0]+=char
    return pieces


def measure(text,size,bold=False):
    return sum(face(size,bold,ea).getlength(part) for part,ea in language_runs(text))


def styled_tokens(text,bold=False):
    """Keep English identifiers intact and allow lightweight inline emphasis."""
    pieces=re.split(r'(\*\*.*?\*\*)',str(text),flags=re.S)
    result=[]
    for piece in pieces:
        strong=bold or (piece.startswith('**') and piece.endswith('**'))
        if piece.startswith('**') and piece.endswith('**'):piece=piece[2:-2]
        for token in re.findall(r'\[\d+(?:[–,−-]\d+)*\]|\n|[A-Za-z0-9][A-Za-z0-9_./:%→+−-]*|[^\S\n]+|.',piece):
            result.append((token,strong))
    return result


def wrap(text,size,width,bold=False):
    limit=width*SCALE
    lines=[];line=[];length=0
    def finish():
        nonlocal line,length
        while line and line[-1][0].isspace():line.pop()
        lines.append(line);line=[];length=0
    for token,strong in styled_tokens(text,bold):
        if token=='\n':finish();continue
        tokens=list(token) if measure(token,size,strong)>limit else [token]
        for part in tokens:
            advance=measure(part,size,strong)
            if line and length+advance>limit:finish()
            if not line and part.isspace():continue
            if line and line[-1][1]==strong:line[-1]=(line[-1][0]+part,strong)
            else:line.append((part,strong))
            length+=advance
    if line or not lines:finish()
    return lines


class Canvas:
    def __init__(self,prs,index,total):
        self.slide=prs.slides.add_slide(prs.slide_layouts[6])
        self.image=Image.new('RGB',(round(W*SCALE),round(H*SCALE)),C['white'])
        self.draw=ImageDraw.Draw(self.image)
        self.index=index;self.total=total;self.issues=[];self.layout=[]
        self.pending_links=[]

    def rect(self,x,y,w,h,fill=C['white'],stroke=None):
        s=self.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(x),Inches(y),Inches(w),Inches(h))
        s.fill.solid();s.fill.fore_color.rgb=rgb(fill)
        if stroke:s.line.color.rgb=rgb(stroke);s.line.width=Pt(.6)
        else:s.line.fill.background()
        self.draw.rectangle([x*SCALE,y*SCALE,(x+w)*SCALE,(y+h)*SCALE],fill=fill,outline=stroke,width=1)
        self.layout.append({'kind':'rect','x':x,'y':y,'w':w,'h':h})
        return s

    def line(self,x1,y1,x2,y2,color=C['line'],width=.6):
        s=self.slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Inches(x1),Inches(y1),Inches(x2),Inches(y2))
        s.line.color.rgb=rgb(color);s.line.width=Pt(width)
        self.draw.line([x1*SCALE,y1*SCALE,x2*SCALE,y2*SCALE],fill=color,width=max(1,round(width*SCALE/72)))

    def arrow(self,x1,y1,x2,y2,color=C['teal']):
        self.line(x1,y1,x2,y2,color,.9)
        angle=math.atan2(y2-y1,x2-x1);length=.075
        for offset in [-.48,.48]:
            self.line(x2,y2,x2-length*math.cos(angle+offset),y2-length*math.sin(angle+offset),color,.9)

    def text(self,text,x,y,w,h,size=14.5,bold=False,color=C['text'],align='left',min_size=None,line_height=1.25):
        min_size=size if min_size is None else min_size
        lines=wrap(text,size,w,bold)
        while len(lines)*size/72*line_height>h+.01 and size>min_size:
            size=max(min_size,size-.25);lines=wrap(text,size,w,bold)
        used=len(lines)*size/72*line_height
        if used>h+.025:self.issues.append(f'text overflow {used:.3f}>{h:.3f} at ({x:.2f},{y:.2f}): {str(text)[:80]}')
        box=self.slide.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h))
        tf=box.text_frame;tf.clear();tf.word_wrap=False
        tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
        tf.vertical_anchor=MSO_ANCHOR.TOP
        for i,spans in enumerate(lines):
            p=tf.paragraphs[0] if i==0 else tf.add_paragraph()
            p.alignment={'left':PP_ALIGN.LEFT,'center':PP_ALIGN.CENTER,'right':PP_ALIGN.RIGHT}[align]
            p.space_before=p.space_after=Pt(0);p.line_spacing=Pt(size*line_height)
            line_width=sum(measure(t,size,b) for t,b in spans)
            px=x*SCALE if align=='left' else (x+w)*SCALE-line_width if align=='right' else (x+w/2)*SCALE-line_width/2
            baseline=(y+i*size/72*line_height+size/72*.88)*SCALE
            for content,strong in spans:
                run=p.add_run();run.text=content;run.font.name=FONT;run.font.size=Pt(size)
                run.font.bold=strong;run.font.color.rgb=rgb(color)
                rpr=run._r.get_or_add_rPr()
                ea=OxmlElement('a:ea');ea.set('typeface',EA_FONT);rpr.append(ea)
                for part,is_ea in language_runs(content):
                    f=face(size,strong,is_ea)
                    self.draw.text((px,baseline),part,font=f,fill=color,anchor='ls')
                    px+=f.getlength(part)
        self.layout.append({'kind':'text','text':str(text),'x':x,'y':y,'w':w,'h':h,'font_pt':size,'lines':len(lines)})
        return used

    def link_last(self,target_id):
        self.pending_links.append((self.slide.shapes[-1],target_id))


def block_bounds(block,body):
    col,row,cols,rows=block.get('grid',[0,0,12,10])
    x,y,w,h=body
    return x+col*w/12,y+row*h/10,cols*w/12,rows*h/10


def section(canvas,block,bounds):
    x,y,w,h=bounds
    if block.get('title'):
        canvas.text(block['title'],x,y,w,.31,size=15.3,bold=True,color=C['ink'],min_size=14.5)
        canvas.line(x,y+.39,x+w,y+.39,C['line'])
        return x,y+.53,w,h-.53
    return bounds


def paragraph_block(canvas,block,bounds):
    x,y,w,h=section(canvas,block,bounds)
    size=block.get('font_size',14.5)
    paragraphs=block.get('paragraphs',block.get('bullets',[]))
    if isinstance(paragraphs,str):paragraphs=[paragraphs]
    if block.get('body'):paragraphs=[block['body']]+list(paragraphs)
    texts=[]
    for paragraph in paragraphs:
        if isinstance(paragraph,dict):
            lead=paragraph.get('lead','')
            text=(f'**{lead}** ' if lead else '')+paragraph.get('text','')
        else:text=str(paragraph)
        texts.append(text)
    gap=block.get('paragraph_gap',.12)
    heights=[len(wrap(t,size,w))*size/72*1.25 for t in texts]
    if sum(heights)+gap*max(0,len(texts)-1)>h and size>14:
        size=14;heights=[len(wrap(t,size,w))*size/72*1.25 for t in texts]
    cursor=y
    for text,height in zip(texts,heights):
        canvas.text(text,x,cursor,w,height+.01,size=size)
        cursor+=height+gap
    if cursor-gap>y+h+.03:canvas.issues.append(f'paragraph block exceeds bounds: {block.get("title","")}')


def table_block(canvas,block,bounds):
    x,y,w,h=section(canvas,block,bounds)
    headers=block.get('headers',[]);rows=block.get('rows',[])
    weights=block.get('widths',[1]*len(headers));widths=[w*a/sum(weights) for a in weights]
    size=block.get('font_size',13)
    reserve=.5 if block.get('takeaway') else 0
    def heights(font_size):
        hh=max(.38,max((len(wrap(v,12.5,ww-.18,True))*12.5/72*1.2+.13 for v,ww in zip(headers,widths)),default=.38))
        rh=[max(.36,max((len(wrap(str(v),font_size,ww-.18))*font_size/72*1.22+.12 for v,ww in zip(row,widths)),default=.36)) for row in rows]
        return hh,rh
    hh,rh=heights(size)
    while hh+sum(rh)>h-reserve+.01 and size>12.5:
        size=max(12.5,size-.25);hh,rh=heights(size)
    if hh+sum(rh)>h-reserve+.035:canvas.issues.append(f'table exceeds block: {block.get("title","")} ({hh+sum(rh):.2f}>{h-reserve:.2f})')
    xx=x
    for head,ww in zip(headers,widths):
        canvas.rect(xx,y,ww,hh,C['ink'])
        canvas.text(head,xx+.09,y+.07,ww-.18,hh-.1,size=12.5,bold=True,color=C['white'],line_height=1.2)
        xx+=ww
    yy=y+hh
    emphasis=set(block.get('emphasis_rows',[]))
    for i,(row,height) in enumerate(zip(rows,rh)):
        xx=x
        if i in emphasis:canvas.rect(x,yy,w,height,C['teal_shade'])
        elif i%2==0:canvas.rect(x,yy,w,height,C['shade'])
        for j,(value,ww) in enumerate(zip(row,widths)):
            numeric=isinstance(value,(int,float))
            align='right' if numeric or j in block.get('numeric_columns',[]) else 'left'
            canvas.text(str(value),xx+.09,yy+.06,ww-.18,height-.08,size=size,
                        bold=(j==0),color=(block.get('status_colors',{}).get(str(value)) if j>0 else None) or (C['teal'] if i in emphasis else C['text']),align=align,line_height=1.22)
            xx+=ww
        canvas.line(x,yy+height,x+w,yy+height,C['light_line'],.45)
        yy+=height
    if block.get('takeaway'):
        canvas.text(block['takeaway'],x,y+h-.39,w,.39,size=11.2,color=C['muted'],min_size=10.5)


def flow_block(canvas,block,bounds):
    x,y,w,h=section(canvas,block,bounds)
    steps=block.get('steps',[]);n=len(steps)
    vertical=block.get('direction')=='vertical'
    gap=.30 if not vertical else .19
    node_w=w if vertical else (w-gap*(n-1))/max(n,1)
    node_h=(h-gap*(n-1))/max(n,1) if vertical else min(h,1.60)
    for i,step in enumerate(steps):
        xx=x if vertical else x+i*(node_w+gap)
        yy=y+i*(node_h+gap) if vertical else y
        canvas.rect(xx,yy,node_w,node_h,C['white'],C['line'])
        canvas.rect(xx,yy,.035,node_h,C['teal'] if i%2 else C['ink'])
        canvas.text(step.get('title',''),xx+.13,yy+.10,node_w-.26,.42,size=14.3,bold=True,min_size=13.5)
        canvas.text(step.get('body',''),xx+.13,yy+.58,node_w-.26,max(.30,node_h-.68),size=13.2,min_size=12.5)
        if i<n-1:
            if vertical:canvas.arrow(xx+node_w/2,yy+node_h+.035,xx+node_w/2,yy+node_h+gap-.035)
            else:canvas.arrow(xx+node_w+.045,yy+node_h/2,xx+node_w+gap-.045,yy+node_h/2)
    if block.get('caption'):
        canvas.text(block['caption'],x,y+node_h+.17,w,max(.3,h-node_h-.17),size=12.2,color=C['muted'])


def bars_block(canvas,block,bounds):
    x,y,w,h=section(canvas,block,bounds)
    categories=block.get('categories',[]);series=block.get('series',[])
    vals=[v for s in series for v in s.get('values',[]) if isinstance(v,(int,float)) and math.isfinite(v)]
    if not vals:
        canvas.text('尚无可绘制的有效数值。',x,y,w,h,size=14,color=C['muted']);return
    lo=block.get('min_value',min(0,math.floor(min(vals)/2)*2))
    hi=block.get('max_value',max(0,math.ceil(max(vals)/2)*2))
    if lo==hi:hi=lo+1
    label_w=min(1.65,w*.23);px=x+label_w;pw=w-label_w-.48
    plot_y=y+.4;ph=h-.95
    def position(v):return px+(v-lo)/(hi-lo)*pw
    group_h=ph/max(1,len(categories));bar_h=min(.16,(group_h-.12)/max(1,len(series)))
    for i in range(5):
        value=lo+(hi-lo)*i/4;xx=position(value)
        canvas.line(xx,plot_y,xx,plot_y+ph,C['light_line'],.45)
        canvas.text(f'{value:g}',xx-.25,plot_y+ph+.08,.5,.23,size=10,color=C['muted'],align='center')
    for j,s in enumerate(series):
        color=s.get('color',PALETTE[j%len(PALETTE)])
        lx=x+j*w/max(len(series),1)
        canvas.rect(lx,y+.07,.14,.09,color)
        canvas.text(s['name'],lx+.21,y,w/max(len(series),1)-.22,.25,size=11,color=C['muted'])
    for i,category in enumerate(categories):
        yy=plot_y+i*group_h
        canvas.text(category,x,yy+.08,label_w-.12,group_h-.02,size=12.5,min_size=12)
        for j,s in enumerate(series):
            if i>=len(s['values']):continue
            value=s['values'][i]
            if not isinstance(value,(int,float)) or not math.isfinite(value):continue
            color=s.get('color',PALETTE[j%len(PALETTE)])
            by=yy+.05+j*(bar_h+.045)
            start,end=sorted([position(0),position(value)])
            canvas.rect(start,by,max(.008,end-start),bar_h,color)
            label_x=end+.04
            canvas.text(f'{value:.2f}',label_x,by-.025,.44,.23,size=10.4,color=color)
    canvas.text(block.get('unit',''),x,y+h-.20,w,.2,size=9.5,color=C['muted'])


def note_block(canvas,block,bounds):
    x,y,w,h=section(canvas,block,bounds)
    canvas.line(x+.02,y,x+.02,y+h,C['teal'],1.5)
    paragraph_block(canvas,{**block,'title':'','font_size':block.get('font_size',14)},(x+.18,y,w-.18,h))


def image_block(canvas,block,bounds):
    """Place an unaltered source illustration with its aspect ratio preserved."""
    x,y,w,h=section(canvas,block,bounds)
    path=Path(block['path'])
    if not path.is_absolute():path=ROOT/path
    with Image.open(path) as source:
        source=source.convert('RGB')
        scale=min(w/source.width,h/source.height)
        iw,ih=source.width*scale,source.height*scale
        xx,yy=x+(w-iw)/2,y+(h-ih)/2
        picture=canvas.slide.shapes.add_picture(str(path),Inches(xx),Inches(yy),width=Inches(iw),height=Inches(ih))
        picture._element.nvPicPr.cNvPr.set('descr',block.get('alt',path.stem))
        preview=source.resize((max(1,round(iw*SCALE)),max(1,round(ih*SCALE))),Image.Resampling.LANCZOS)
        canvas.image.paste(preview,(round(xx*SCALE),round(yy*SCALE)))
        canvas.layout.append({'kind':'image','source':str(path),'x':xx,'y':yy,'w':iw,'h':ih})


RENDERERS={'text':paragraph_block,'panels':paragraph_block,'table':table_block,
           'matrix':table_block,'flow':flow_block,'figure':flow_block,'bars':bars_block,
           'note':note_block,'table+takeaway':table_block,'image':image_block}


def contents_page(canvas,slide,navigation):
    """Editable contents with native links to the chapter opening slides."""
    x,y,w=.46,1.72,12.4
    for section in navigation['sections']:
        start=navigation['pages'][section['id']]
        end=max(navigation['pages'][s] for s in section['content_ids'])
        canvas.text(f'{section["chapter_number"]:02d}',x,y+.08,.64,.32,size=15,bold=True,color=C['teal'])
        canvas.text(section['chapter_title'],x+.93,y+.02,9.5,.34,size=16.5,bold=True,color=C['ink'])
        canvas.link_last(section['id'])
        canvas.text(section['summary'],x+.93,y+.43,10.1,.31,size=12.5,color=C['muted'])
        canvas.text(f'{start:02d}–{end:02d}',x+10.85,y+.10,1.48,.3,size=13,color=C['teal'],align='right')
        canvas.link_last(section['id'])
        canvas.line(x,y+.86,x+w,y+.86,C['light_line'])
        y+=1.02
    for target in slide.get('appendix_ids',[]):
        entry=navigation['by_id'][target]
        canvas.text('附录',x,y+.03,.7,.3,size=12.5,bold=True,color=C['muted'])
        canvas.text(entry['title'],x+.93,y,9.5,.33,size=14.5,color=C['ink'])
        canvas.link_last(target)
        canvas.text(f'{navigation["pages"][target]:02d}',x+10.85,y+.02,1.48,.3,size=13,color=C['muted'],align='right')
        canvas.link_last(target)
        y+=.65
    canvas.text('点击章节标题或页码可跳转；章节首页列出本章内容。',x,6.62,11.9,.3,size=11.5,color=C['muted'])


def chapter_page(canvas,slide,navigation):
    """A compact chapter divider with an outline and a chapter navigator."""
    x,y=.46,1.72
    canvas.text(slide['summary'],x,y,7.75,.72,size=16,color=C['text'],min_size=15)
    canvas.text('本章内容',x,2.69,7.72,.31,size=15.3,bold=True,color=C['ink'])
    canvas.line(x,3.07,x+7.72,3.07,C['line'])
    yy=3.25
    row_step=min(.81,2.70/max(1,len(slide['content_ids'])))
    title_height=min(.53,row_step-.08)
    for target in slide['content_ids']:
        entry=navigation['by_id'][target]
        canvas.text(entry['title'],x,yy,6.95,title_height,size=14.5,color=C['text'],min_size=13.5)
        canvas.link_last(target)
        canvas.text(f'{navigation["pages"][target]:02d}',x+7.02,yy+.01,.7,.30,size=12.5,color=C['teal'],align='right')
        canvas.link_last(target)
        canvas.line(x,yy+row_step-.11,x+7.72,yy+row_step-.11,C['light_line'])
        yy+=row_step
    canvas.text('阅读重点',x,6.06,1.1,.3,size=12.5,bold=True,color=C['teal'])
    canvas.text(slide.get('focus',''),x+1.25,6.04,6.47,.60,size=12.5,color=C['muted'],min_size=12)
    rx,rw=8.82,4.01
    canvas.text('章节导航',rx,1.74,rw,.31,size=14.5,bold=True,color=C['ink'])
    yy=2.28
    for section in navigation['sections']:
        current=section['id']==slide['id']
        if current:canvas.rect(rx-.11,yy-.08,rw+.11,.69,C['teal_shade'])
        canvas.text(f'{section["chapter_number"]:02d}',rx,yy,.42,.29,size=12.5,bold=True,color=C['teal'] if current else C['muted'])
        canvas.text(section['chapter_title'],rx+.57,yy,rw-.64,.46,size=13.5,bold=current,color=C['ink'] if current else C['muted'],min_size=12.5)
        canvas.link_last(section['id'])
        yy+=.84


def render_slide(prs,slide,index,total,date,navigation):
    canvas=Canvas(prs,index,total)
    canvas.text('MOLHANDS',.44,.23,1.3,.19,size=9.2,bold=True,color=C['teal'])
    canvas.text(slide.get('eyebrow','RESEARCH BRIEF').upper(),1.88,.23,9.4,.19,size=9.2,color=C['muted'])
    canvas.text(f'{index:02d} / {total:02d}',11.8,.23,1.08,.19,size=9.2,color=C['muted'],align='right')
    canvas.line(.44,.50,12.89,.50,C['line'],.6)
    canvas.text(slide['title'],.44,.65,12.43,.47,size=24,bold=True,color=C['ink'],min_size=23)
    if slide.get('subtitle'):
        canvas.text(slide['subtitle'],.45,1.16,12.4,.25,size=11.5,color=C['muted'],min_size=10.8)
    body=(.45,1.62 if slide.get('subtitle') else 1.40,12.43,4.83 if slide.get('subtitle') else 5.05)
    if not slide.get('takeaway'):body=(*body[:3],body[3]+.38)
    if slide.get('kind')=='contents':contents_page(canvas,slide,navigation)
    elif slide.get('kind')=='chapter':chapter_page(canvas,slide,navigation)
    else:
        for block in slide.get('blocks',[]):
            bounds=block_bounds(block,body)
            if bounds[0]<body[0]-.01 or bounds[1]<body[1]-.01 or bounds[0]+bounds[2]>body[0]+body[2]+.01 or bounds[1]+bounds[3]>body[1]+body[3]+.01:
                canvas.issues.append('block outside grid: '+block.get('title',block.get('type','')))
            RENDERERS.get(block.get('type','text'),paragraph_block)(canvas,block,bounds)
    if slide.get('takeaway'):
        canvas.line(.45,6.65,12.88,6.65,C['teal'],.8)
        canvas.text(slide['takeaway'],.46,6.78,12.4,.31,size=13.1,bold=True,color=C['ink'],min_size=12.3)
    canvas.line(.44,7.18,12.89,7.18,C['light_line'],.45)
    labels='  |  '.join(s.get('label','Source') for s in slide.get('sources',[]))
    if len(wrap(labels,9,10.8))>1:
        labels='  |  '.join(dict.fromkeys(s.get('label','Source').split('·')[0].strip() for s in slide.get('sources',[])))+' · links in notes'
    canvas.text(labels or 'MolHands · internal research discussion',.45,7.27,10.9,.18,size=9,color=C['muted'])
    canvas.text(date,11.45,7.27,1.43,.18,size=9,color=C['muted'],align='right')
    notes=slide.get('notes',slide.get('speaker_notes',''))
    if slide.get('subtitle'):notes+='\n\n'+slide['subtitle']
    if slide.get('takeaway'):notes+='\n\nTakeaway: '+slide['takeaway']
    notes+='\n\nSources:\n'+'\n'.join(f'{s.get("label","")}: {s.get("url","")}' for s in slide.get('sources',[]))
    notes_slide=canvas.slide.notes_slide
    notes_frame=notes_slide.notes_text_frame
    if notes_frame is None:
        # Office may save a notes master without a body placeholder. Add a
        # standard body only to this newly created slide's notes.
        template=Presentation()
        template_slide=template.slides.add_slide(template.slide_layouts[6])
        body_shape=next(s for s in template_slide.notes_slide.shapes
                        if s.is_placeholder and s.placeholder_format.type==2)
        body_element=deepcopy(body_shape._element)
        body_element.nvSpPr.cNvPr.set('id',str(max((s.shape_id for s in notes_slide.shapes),default=0)+1))
        notes_slide.shapes._spTree.insert_element_before(body_element,'p:extLst')
        notes_frame=notes_slide.notes_text_frame
    notes_frame.text=notes.strip()
    return canvas


def clean_template_attributes(prs):
    """Remove a non-schema attribute inherited from python-pptx's template."""
    removed=0
    for part in prs.part.package.iter_parts():
        element=getattr(part,'_element',None)
        if element is not None:
            for node in element.iter():
                if 'smtClean' in node.attrib:
                    node.attrib.pop('smtClean');removed+=1
    return removed


def build(content,preview_only=False):
    if (RUN/'editing_policy.json').exists():
        raise RuntimeError('MolHands.pptx contains user edits and is authoritative. Use incremental editing; the old JSON must not rebuild deleted content.')
    RUN.mkdir(parents=True,exist_ok=True)
    previews=RUN/'previews';previews.mkdir(exist_ok=True)
    prs=Presentation();prs.slide_width=Inches(W);prs.slide_height=Inches(H)
    prs._element.sldSz.set('type','screen16x9')
    prs.core_properties.title=content.get('title','MolHands')
    prs.core_properties.subject='Scientific research design, evidence and evaluation protocol'
    prs.core_properties.author='MolHands'
    slides=content['slides'];canvases=[];issues=[]
    navigation={'pages':{s['id']:i for i,s in enumerate(slides,1) if s.get('id')},
                'by_id':{s['id']:s for s in slides if s.get('id')},
                'sections':[s for s in slides if s.get('kind')=='chapter']}
    for i,slide in enumerate(slides,1):
        canvas=render_slide(prs,slide,i,len(slides),content.get('date','2026-11-14'),navigation)
        canvas.image.save(previews/f'slide-{i:02d}.png')
        (previews/f'slide-{i:02d}.layout.json').write_text(json.dumps(canvas.layout,ensure_ascii=False,indent=2)+'\n')
        issues += [f'Slide {i}: {issue}' for issue in canvas.issues]
        canvases.append(canvas)
    link_count=0
    for canvas in canvases:
        for shape,target_id in canvas.pending_links:
            if target_id not in navigation['pages']:
                issues.append('Unknown navigation target: '+target_id)
                continue
            shape.click_action.target_slide=prs.slides[navigation['pages'][target_id]-1]
            link_count+=1
    removed_attributes=clean_template_attributes(prs)
    if not preview_only:prs.save(OUTPUT)
    tw,th=667,375;cols=3;rows=math.ceil(len(slides)/cols)
    montage=Image.new('RGB',(tw*cols,(th+26)*rows),C['white']);draw=ImageDraw.Draw(montage)
    for i,canvas in enumerate(canvases):
        x,y=i%cols*tw,i//cols*(th+26)
        montage.paste(canvas.image.resize((tw,th),Image.Resampling.LANCZOS),(x,y))
        draw.text((x+8,y+th+2),f'{i+1:02d}',font=face(8),fill=C['muted'])
    montage.save(RUN/'montage.png')
    bounds=[]
    for i,slide in enumerate(prs.slides,1):
        for shape in slide.shapes:
            if min(shape.left,shape.top)<0 or shape.left+shape.width>prs.slide_width+100 or shape.top+shape.height>prs.slide_height+100:
                bounds.append({'slide':i,'shape':shape.name})
    manifest={'presentation':str(OUTPUT) if not preview_only else None,'slide_count':len(slides),
              'native_shapes':sum(len(s.shapes) for s in prs.slides),'preview_directory':str(previews),
              'navigation_links':link_count,
              'montage':str(RUN/'montage.png'),'layout_warnings':issues,'out_of_bounds':bounds,
              'removed_nonstandard_template_attributes':removed_attributes,
              'font_sizes':'Title 23–24 pt; body 14–14.5 pt; tables 12.5–13 pt; sources 9 pt',
              'preview_note':'Separate Pillow previews; native PowerPoint rendering still requires application verification.'}
    (RUN/'build_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(manifest,ensure_ascii=False,indent=2))
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--content',type=Path,default=RUN/'content.json')
    parser.add_argument('--preview-only',action='store_true',help='Render PNGs only; do not write any presentation.')
    args=parser.parse_args()
    build(json.loads(args.content.read_text()),args.preview_only)
