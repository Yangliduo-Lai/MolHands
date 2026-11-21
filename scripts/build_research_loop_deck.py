#!/usr/bin/env python3
"""Build an editable local research presentation and matching raster previews.

Content is supplied by deck_content.json. All text, tables, plots and process
diagrams are native PowerPoint elements. PNGs are separate previews rendered
from the same layout commands; they are not pasted into slides.
"""
import argparse
import json
import math
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/research-loop-20261113'
DEFAULT_OUTPUT = ROOT / 'MolHands.pptx'
SCALE = 120
W, H = 13.333333, 7.5
FONT = 'Heiti SC'
FONT_PATH = '/System/Library/Fonts/STHeiti Light.ttc'
C = dict(ink='#17324D', blue='#195F99', teal='#127B80', muted='#65778B',
         line='#DCE5EE', pale='#F1F6FA', white='#FFFFFF', amber='#AC691D',
         amber_pale='#FBF4E9', red='#AA4A52', rose='#F8EEF1')
SERIES = ['#156FAD', '#0E8381', '#BA4F72', '#8C69AC', '#C88D36', '#7C8792']


def color(value):
    return RGBColor.from_string(value.lstrip('#'))


def font(size):
    return ImageFont.truetype(FONT_PATH, max(1, round(size / 72 * SCALE)))


def wrap(text, size, width):
    """Character-aware CJK wrapping, shared by the PPT and PNG renderers."""
    face = font(size)
    measure = ImageDraw.Draw(Image.new('RGB', (1, 1)))
    limit = width * SCALE
    lines = []
    for paragraph in str(text).split('\n'):
        current = ''
        # Keep method and benchmark names intact when they fit on one line.
        # CJK characters remain individually breakable; overlong identifiers
        # fall back to character wrapping instead of extending off the slide.
        tokens=re.findall(r'[A-Za-z0-9][A-Za-z0-9_./:+−-]*|\s+|.',paragraph)
        pieces=[]
        for token in tokens:
            pieces.extend(list(token) if measure.textlength(token,font=face)>limit else [token])
        for char in pieces:
            if current and measure.textlength(current + char, font=face) > limit:
                lines.append(current.rstrip())
                current = char.lstrip()
            else:
                current += char
        lines.append(current.rstrip())
    return lines or ['']


class Canvas:
    def __init__(self, presentation, index, count):
        self.slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        self.image = Image.new('RGB', (1600, 900), C['white'])
        self.draw = ImageDraw.Draw(self.image)
        self.index, self.count = index, count
        self.issues = []
        self.layout = []
        self.extra_notes = []

    def rect(self, x, y, w, h, fill, outline=None, radius=0, transparency=0):
        shape = self.slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                                             Inches(x), Inches(y), Inches(w), Inches(h))
        if radius:
            shape.adjustments[0] = min(.15, radius / min(w, h))
        shape.fill.solid(); shape.fill.fore_color.rgb = color(fill)
        if outline:
            shape.line.color.rgb = color(outline); shape.line.width = Pt(.7)
        else:
            shape.line.fill.background()
        box = tuple(round(v*SCALE) for v in [x,y,x+w,y+h])
        if radius:
            self.draw.rounded_rectangle(box, radius=round(radius*SCALE), fill=fill, outline=outline, width=1)
        else:
            self.draw.rectangle(box, fill=fill, outline=outline, width=1)
        self.layout.append({'type':'rect','x':x,'y':y,'w':w,'h':h})
        return shape

    def line(self, x1, y1, x2, y2, fill=C['line'], width=1.0):
        shape = self.slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,
            Inches(x1), Inches(y1), Inches(x2), Inches(y2))
        shape.line.color.rgb=color(fill); shape.line.width=Pt(width)
        self.draw.line([x1*SCALE,y1*SCALE,x2*SCALE,y2*SCALE],fill=fill,width=max(1,round(width/72*SCALE)))

    def circle(self,x,y,r,fill):
        shape=self.slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x-r),Inches(y-r),Inches(2*r),Inches(2*r))
        shape.fill.solid();shape.fill.fore_color.rgb=color(fill);shape.line.fill.background()
        self.draw.ellipse([(x-r)*SCALE,(y-r)*SCALE,(x+r)*SCALE,(y+r)*SCALE],fill=fill)

    def text(self, text, x, y, w, h, size=22, fill=C['ink'], bold=False,
             align='left', min_size=None, hyperlink=None):
        if min_size is None:
            min_size=size
        lines=wrap(text,size,w)
        while len(lines)*size/72*1.28 > h and size>min_size:
            size=max(min_size,size-.5);lines=wrap(text,size,w)
        height=len(lines)*size/72*1.28
        if height>h+.025:
            self.issues.append(f'text overflow at ({x:.2f},{y:.2f}) {height:.2f}>{h:.2f}: {str(text)[:80]}')
        box=self.slide.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h))
        tf=box.text_frame;tf.clear();tf.word_wrap=False
        tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
        tf.vertical_anchor=MSO_ANCHOR.TOP
        for i,line in enumerate(lines):
            p=tf.paragraphs[0] if i==0 else tf.add_paragraph()
            p.alignment={'left':PP_ALIGN.LEFT,'center':PP_ALIGN.CENTER,'right':PP_ALIGN.RIGHT}[align]
            p.space_before=Pt(0);p.space_after=Pt(0);p.line_spacing=Pt(size*1.28)
            run=p.add_run();run.text=line
            run.font.name=FONT;run.font.size=Pt(size);run.font.bold=bold;run.font.color.rgb=color(fill)
            rpr=run._r.get_or_add_rPr()
            for tag in ['a:ea','a:cs']:
                elem=OxmlElement(tag);elem.set('typeface',FONT);rpr.append(elem)
            if hyperlink:run.hyperlink.address=hyperlink
            face=font(size);tw=self.draw.textlength(line,font=face)
            px=x*SCALE if align=='left' else (x+w/2)*SCALE-tw/2 if align=='center' else (x+w)*SCALE-tw
            py=(y+i*size/72*1.28)*SCALE
            self.draw.text((px,py),line,font=face,fill=fill,anchor='lt',stroke_width=0)
        self.layout.append({'type':'text','text':str(text),'x':x,'y':y,'w':w,'h':h,'font_pt':size,'lines':len(lines)})
        return box

    def arrow(self,x,y,w=.3,h=.22,fill=C['teal'],direction='right'):
        shape=self.slide.shapes.add_shape({'right':MSO_SHAPE.RIGHT_ARROW,'left':MSO_SHAPE.LEFT_ARROW,'down':MSO_SHAPE.DOWN_ARROW}[direction],
            Inches(x),Inches(y),Inches(w),Inches(h))
        shape.fill.solid();shape.fill.fore_color.rgb=color(fill);shape.line.fill.background()
        if direction in {'right','left'}:
            pts=[(x,y+h*.33),(x+w*.60,y+h*.33),(x+w*.60,y),(x+w,y+h*.5),(x+w*.60,y+h),(x+w*.60,y+h*.67),(x,y+h*.67)]
            if direction=='left':pts=[(2*x+w-a,b) for a,b in pts]
        else:
            pts=[(x+w*.33,y),(x+w*.67,y),(x+w*.67,y+h*.6),(x+w,y+h*.6),(x+w*.5,y+h),(x,y+h*.6),(x+w*.33,y+h*.6)]
        self.draw.polygon([(a*SCALE,b*SCALE) for a,b in pts],fill=fill)

    def footer(self, slide, date):
        self.line(.58,7.03,12.75,7.03)
        labels=' · '.join(source.get('label','来源') for source in slide.get('sources',[]))
        if len(wrap(labels,9,10.3))>1:
            labels=' · '.join(dict.fromkeys(source.get('label','来源').split('·')[0].strip() for source in slide.get('sources',[])))+'（完整链接见备注）'
        self.text(labels or 'MolHands · research plan',.6,7.12,10.3,.18,size=9,fill=C['muted'])
        self.text(f'{date}   {self.index:02d} / {self.count:02d}',10.7,7.12,2.05,.18,size=9,fill=C['muted'],align='right')
        notes=slide.get('speaker_notes','')
        if self.extra_notes:notes+='\n\n'+'\n\n'.join(self.extra_notes)
        if slide.get('note'):notes+='\n\n页面说明：'+slide['note']
        if slide.get('sources'):
            notes+='\n\nSources:\n'+'\n'.join(f"{s.get('label','Source')}: {s.get('url','')}" for s in slide['sources'])
        self.slide.notes_slide.notes_text_frame.text=notes.strip()


def heading(canvas, data):
    canvas.rect(0,0,.13,H,C['teal'])
    canvas.text(data.get('kicker','MOLHANDS / RESEARCH LOOP').upper(),.6,.32,12,.2,size=10.5,fill=C['teal'],bold=True)
    canvas.text(data.get('title',''),.6,.78,12.1,.9,size=32,bold=True,min_size=29)
    if data.get('subtitle'):
        canvas.text(data['subtitle'],.62,1.75,12.0,.55,size=18,fill=C['muted'],min_size=17)


def body_top(data):
    return 2.45 if data.get('subtitle') else 2.05


def bullets(canvas, data):
    points=data.get('bullets',[]);y=body_top(data)
    usable=6.6-y;gap=.22
    size=23 if len(points)<=4 else 21
    heights=[len(wrap(p,size,11.15))*size/72*1.28+.08 for p in points]
    if sum(heights)+gap*max(0,len(points)-1)>usable:
        size=20;heights=[len(wrap(p,size,11.15))*size/72*1.28+.06 for p in points]
    for i,(text,h) in enumerate(zip(points,heights)):
        canvas.circle(.86,y+.16,.17,C['teal'])
        canvas.text(str(i+1),.72,y+.045,.28,.25,size=11,fill=C['white'],bold=True,align='center')
        canvas.text(text,1.2,y,11.15,h,size=size)
        y+=h+gap
    if data.get('note'):
        canvas.text(data['note'],.65,6.6,12.0,.29,size=12.5,fill=C['muted'],min_size=11)


def columns(canvas,data):
    cols=data.get('columns',[]);n=len(cols);gap=.22;x=.6;y=body_top(data)
    width=(12.1-gap*(n-1))/max(n,1);height=6.65-y
    for i,col in enumerate(cols):
        accent=SERIES[i%len(SERIES)]
        canvas.rect(x,y,width,height,C['pale'],outline=C['line'],radius=.14)
        canvas.rect(x,y,.055,height,accent)
        canvas.text(col.get('title',''),x+.25,y+.25,width-.5,.72,size=23,bold=True,fill=accent,min_size=20)
        yy=y+1.15
        points=col.get('body',[])
        if isinstance(points,str):points=[points]
        available=height-1.4
        size=21 if n<=2 else 20
        total=sum(len(wrap(p,size,width-.55))*size/72*1.28 for p in points)+.19*max(0,len(points)-1)
        if total>available:size=18.5
        for point in points:
            lineheight=len(wrap(point,size,width-.55))*size/72*1.28
            canvas.text(point,x+.27,yy,width-.55,lineheight+.03,size=size)
            yy+=lineheight+.19
        if yy>y+height+.05:canvas.issues.append(f'column {i} exceeds card')
        x+=width+gap


def benchmark_overview(canvas,data):
    """One editable slide: benchmark concept, five tasks, and evaluation."""
    y=2.05
    left_x,left_w=.6,4.55
    for i,card in enumerate(data.get('left_cards',[])[:3]):
        yy=y+i*1.18
        canvas.rect(left_x,yy,left_w,1.06,C['pale'],outline=C['line'],radius=.12)
        canvas.text(card.get('title',''),left_x+.2,yy+.10,left_w-.4,.32,
                    size=18,fill=C['teal'],bold=True,min_size=17.5)
        body=card.get('body','')
        if isinstance(body,list):body='\n'.join(body)
        canvas.text(body,left_x+.2,yy+.43,left_w-.4,.61,
                    size=18,min_size=17)
    right_x,right_w=5.42,7.28
    canvas.text(data.get('tasks_title','五种评测任务'),right_x+.02,y+.03,right_w,.42,
                size=22,bold=True,fill=C['blue'])
    tasks=data.get('tasks',[])
    for i,task in enumerate(tasks[:5]):
        yy=y+.62+i*.56
        canvas.rect(right_x,yy,right_w,.52,C['pale'] if i%2==0 else C['white'],radius=.07)
        canvas.text(task.get('name',''),right_x+.15,yy+.10,1.95,.33,
                    size=18,bold=True,fill=C['blue'],min_size=17)
        canvas.text(task.get('body',''),right_x+2.24,yy+.09,right_w-2.39,.35,
                    size=18.5,min_size=16.5)
    evaluation=data.get('evaluation',{})
    canvas.rect(.6,5.79,12.1,1.05,C['pale'],outline=C['line'],radius=.12)
    canvas.text(evaluation.get('title','怎样判断设计成功？'),.82,5.93,3.1,.37,
                size=20,bold=True,fill=C['teal'],min_size=18)
    checks=evaluation.get('checks',[])
    if isinstance(checks,list):checks='  ·  '.join(checks)
    canvas.text(checks,4.03,5.96,8.4,.34,size=18,min_size=16.5)
    canvas.text(evaluation.get('body',''),.82,6.39,11.64,.35,
                size=17,fill=C['muted'],min_size=15.5)


def table(canvas,data):
    headers=data.get('headers',[]);rows=data.get('rows',[]);n=len(headers)
    weights=data.get('widths',[1]*n);total=sum(weights)
    widths=[12.1*w/total for w in weights]
    y=data.get('body_y',body_top(data));size=data.get('font_size',18)
    row_padding=data.get('row_padding',.2)
    headerh=max(.58,max((len(wrap(str(v),17,w-.25))*17/72*1.28+.18 for v,w in zip(headers,widths)),default=.58))
    x=.6
    for label,w in zip(headers,widths):
        canvas.rect(x,y,w,headerh,C['ink'])
        canvas.text(label,x+.13,y+.1,w-.26,headerh-.15,size=17,fill=C['white'],bold=True)
        x+=w
    y+=headerh
    for i,row in enumerate(rows):
        h=max(.57,max((len(wrap(str(v),size,w-.26))*size/72*1.28+row_padding for v,w in zip(row,widths)),default=.57))
        x=.6
        for j,(value,w) in enumerate(zip(row,widths)):
            bg=C['pale'] if i%2==0 else C['white']
            canvas.rect(x,y,w,h,bg)
            canvas.text(str(value),x+.13,y+row_padding/2,w-.26,h-row_padding*.7,size=size,bold=j==0,fill=C['ink'])
            x+=w
        canvas.line(.6,y+h,12.7,y+h)
        y+=h
    if y>6.65:canvas.issues.append(f'table exceeds body: {y:.2f}')
    if data.get('note'):
        canvas.text(data['note'],.62,max(y+.2,6.45),12.05,.45,size=12.5,fill=C['muted'],min_size=10.5)


def flow(canvas,data):
    steps=data.get('steps',[]);n=len(steps);y=body_top(data)
    if n<=4:
        gap=.4;w=(12.1-gap*(n-1))/max(n,1);height=3.0
        for i,step in enumerate(steps):
            x=.6+i*(w+gap)
            canvas.rect(x,y,w,height,C['pale'],outline=C['line'],radius=.16)
            canvas.text(f'{i+1:02}',x+.2,y+.2,w-.4,.42,size=19,fill=C['teal'],bold=True)
            canvas.text(step['title'],x+.2,y+.9,w-.4,.9,size=23,bold=True,min_size=20)
            canvas.text(step.get('body',''),x+.2,y+1.9,w-.4,.95,size=18,min_size=17)
            if i<n-1:canvas.arrow(x+w+.07,y+1.3,.26,.25)
        if data.get('note'):canvas.text(data['note'],.65,y+3.3,12,.8,size=20,fill=C['teal'],min_size=18)
    else:
        gap=.37;w=(12.1-2*gap)/3;h=1.85
        for i,step in enumerate(steps):
            row=i//3;column=i%3
            if row%2:column=2-column
            x=.6+column*(w+gap);yy=y+row*(h+.35)
            canvas.rect(x,yy,w,h,C['pale'],outline=C['line'],radius=.14)
            canvas.text(f'{i+1:02}  {step["title"]}',x+.2,yy+.18,w-.4,.55,size=22,bold=True,fill=C['teal'],min_size=19)
            canvas.text(step.get('body',''),x+.2,yy+.9,w-.4,.73,size=18.5,min_size=16.5)
            if row==0 and column<2:canvas.arrow(x+w+.065,yy+.82,.25,.22)
            if row==1 and column>0 and i<n-1:canvas.arrow(x-.31,yy+.82,.25,.22,direction='left')
            if i==2 and n>3:canvas.arrow(x+w/2-.11,yy+h+.065,.22,.23,direction='down')
        if data.get('note'):canvas.text(data['note'],.65,6.6,12,.25,size=12.5,fill=C['muted'])


def chart(canvas,data):
    categories=data.get('categories',[]);series=data.get('series',[])
    x,y=1.25,body_top(data)+.25;w,h=8.25,3.55
    vals=[v for s in series for v in s['values'] if v is not None]
    lo=math.floor(min(vals)/2)*2;hi=max(0,math.ceil(max(vals)/2)*2)
    if hi==lo:hi+=2
    def py(v):return y+h-(v-lo)/(hi-lo)*h
    def px(i):return x+i*w/max(1,len(categories)-1)
    for tick in range(int(lo),int(hi)+1,2):
        yy=py(tick);canvas.line(x,yy,x+w,yy,C['line'],.6)
        canvas.text(str(tick),.65,yy-.1,.4,.22,size=12,fill=C['muted'],align='right')
    canvas.text(data.get('unit','kcal/mol · 越低越好'),.65,y-.45,8,.3,size=13,fill=C['muted'])
    for i,category in enumerate(categories):
        canvas.text(category,px(i)-.8,y+h+.18,1.6,.5,size=17,align='center')
    for j,s in enumerate(series):
        col=s.get('color',SERIES[j%len(SERIES)]);previous=None
        for i,value in enumerate(s['values']):
            if value is None:previous=None;continue
            point=(px(i),py(value))
            if previous:canvas.line(*previous,*point,col,2.1)
            canvas.circle(*point,.048,col);previous=point
        yy=y+j*.54
        canvas.line(10.05,yy+.12,10.35,yy+.12,col,2.2)
        canvas.text(s['name'],10.48,yy,2.15,.46,size=15.5,min_size=13)
    if data.get('note'):canvas.text(data['note'],.65,6.55,12,.38,size=12.5,fill=C['muted'],min_size=11)


def fresh_status(canvas,data):
    """Render machine-recorded fresh inference status without inventing results."""
    path=data.get('status_file','runs/sota-fresh-20261113/actual_fresh_results.json')
    path=Path(path)
    if not path.is_absolute():path=ROOT/path
    status=json.loads(path.read_text()) if path.exists() else {}
    records=status.get('records',[])
    def number(value):
        return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)
    complete=[r for r in records if all(number(r.get(k)) for k in ['score','min','dock'])]
    model=str(status.get('method','待确认'))
    state=str(status.get('status','尚无新推理记录'))
    friendly_state={
        'environment_setup_in_progress':'推理环境与检查点准备中',
        'checkpoint_download_blocked':'官方权重下载受阻',
        'blocked_checkpoint_download':'新采样未完成：权重下载受阻',
        'downloading_checkpoint_via_existing_system_proxy':'已恢复官方权重下载，尚未开始推理',
        'sampling_in_progress':'正在使用官方权重生成候选',
        'sampling_complete_pending_common_evaluation':'已完成采样，等待共同评价',
        'evaluation_in_progress':'候选已生成，正在统一评价',
        'completed':'本轮新采样与评价已完成',
        'completed_fresh_pilot':'本轮新采样与共同评价已完成',
        'completed_fresh_pilot_with_one_failed_submission':'新采样与共同评价已完成（含 1 次化学导出失败）',
    }.get(state,state)
    canvas.extra_notes.append('Fresh inference status file: '+str(path)+'\n'+json.dumps(status,ensure_ascii=False,indent=2))
    if not records:
        overview={**data,'headers':['模型','新推理记录','可报告的完整评分'],
                  'rows':[[model,'0','0']],'widths':[2,1,1],'note':''}
        table(canvas,overview)
        y=body_top(data)+1.7
        canvas.text('尚未获得可用于比较的新采样成绩',.65,y,12,.55,size=24,bold=True,fill=C['amber'])
        canvas.text('当前执行状态：'+friendly_state,.65,y+.75,12,.75,size=19,fill=C['muted'],min_size=17)
        if state=='blocked_checkpoint_download':
            canvas.text('CPU 环境与 5 个真实口袋输入预检已通过；尚未加载权重，未完成模型推理。',.65,y+1.6,12,.85,size=19,fill=C['muted'],min_size=17)
        for i,point in enumerate(data.get('bullets',[])[:2]):
            canvas.text(point,.65,y+1.7+i*.65,12,.6,size=19,min_size=17)
    else:
        attempts=max(len(records),status.get('sample_attempts',len(records)))
        slots=max(attempts,status.get('planned_sample_slots',attempts))
        cover={key:sum(number(r.get(key)) for r in records) for key in ['score','min','dock']}
        short_model=model.split('(')[0].strip()
        origin='官方权重新采样' if status.get('checkpoint_loaded') else '本轮推理尝试记录'
        completion=f'已记录 {attempts} 次尝试'
        if state=='completed_fresh_pilot_with_one_failed_submission':
            completion=f'已完成 {attempts} 次尝试（含 1 次导出失败）'
        elif state in {'completed','completed_fresh_pilot'}:
            completion=f'已完成 {attempts} 次尝试'
        canvas.text(f'{short_model} · {origin} · {completion}',.65,2.02,12,.45,size=21,bold=True,fill=C['teal'],min_size=19)
        state_labels={
            'sampling':'生成中',
            'sampling_failed':'生成失败',
            'molecule_construction_failed':'构建失败',
            'chemical_serialization_failed':'化学导出失败',
            'sampled_pending_common_evaluation':'待评价',
            'evaluated':'已评价',
            'completed':'已完成',
        }
        rows=[]
        for r in records[:5]:
            state_text=state_labels.get(str(r.get('status','—')),str(r.get('status','—')))
            pb='通过' if r.get('pb_pass') is True else '未过' if r.get('pb_pass') is False else '—'
            rows.append([r.get('case','—'),state_text,
                *(f'{r[k]:.2f}' if number(r.get(k)) else '—' for k in ['score','min','dock']),
                str(r['heavy_atoms']) if number(r.get('heavy_atoms')) else '—',pb])
        table(canvas,{**data,'headers':['口袋','状态','Score ↓','Min ↓','Dock ↓','重原子','PB 几何'],
            'rows':rows,'widths':[1.25,1,.9,.9,.9,.9,.9],'body_y':2.65,'font_size':17,'row_padding':.12,'note':''})
        coverage=' · '.join(f'{k.capitalize()} {cover[k]}/{slots}' for k in ['score','min','dock'])
        pb_checked=sum(isinstance(r.get('pb_pass'),bool) for r in records)
        pb_passed=sum(r.get('pb_pass') is True for r in records)
        chemical_valid=sum(r.get('chemical_pass') is True for r in records)
        steps=status.get('effective_sampling_steps')
        step_note=f'；实际 {steps} 步' if number(steps) else ''
        pb_summary=f'PB 通过 {pb_passed}/{pb_checked} 个已检查候选' if pb_checked else 'PB 尚未完成检查'
        canvas.text(f'评分覆盖率：{coverage}；完整三项：{len(complete)}/{slots}{step_note}。',.65,6.17,12,.35,size=15,fill=C['muted'],min_size=13)
        canvas.text(f'有效候选 {chemical_valid}/{slots}；{pb_summary}；— 表示缺失。本页为新采样，旧公开样本重评另列。',.65,6.61,12,.32,size=12.5,fill=C['muted'],min_size=11.5)


def title(canvas,data):
    canvas.rect(0,0,W,H,C['white']);canvas.rect(0,0,.2,H,C['teal'])
    canvas.text(data.get('kicker','MOLHANDS / RESEARCH DIRECTION'),.8,.68,11.7,.35,size=12,fill=C['teal'],bold=True)
    canvas.text(data.get('title','MolHands'),.8,1.55,11.75,1.65,size=38,bold=True,min_size=34)
    canvas.text(data.get('subtitle',''),.82,3.35,11.5,1.2,size=25,fill=C['muted'],min_size=22)
    if data.get('bullets'):
        canvas.rect(.82,5.15,11.65,1.15,C['pale'],radius=.12)
        for i,point in enumerate(data['bullets'][:2]):
            canvas.text(point,1.05,5.33+i*.43,11.15,.42,size=19,fill=C['teal'],bold=True,min_size=17)


def build(content, output):
    if (ROOT/'runs/research-deck-20261114/editing_policy.json').exists():
        raise RuntimeError('MolHands.pptx contains user edits. This historical full-deck builder must not restore deleted content; edit the current PPT incrementally.')
    RUN.mkdir(parents=True,exist_ok=True)
    previews=RUN/'slide_previews';previews.mkdir(exist_ok=True)
    prs=Presentation();prs.slide_width=Inches(W);prs.slide_height=Inches(H)
    prs.core_properties.title=content.get('title','MolHands research loop')
    prs.core_properties.subject='Motivation, research gap, reproducible SOTA evaluation and decision criteria'
    prs.core_properties.author='MolHands'
    slides=content['slides'];all_issues=[];images=[]
    for i,data in enumerate(slides,1):
        canvas=Canvas(prs,i,len(slides))
        kind=data.get('kind','bullets')
        if kind=='title':title(canvas,data)
        else:
            heading(canvas,data)
            {'bullets':bullets,'columns':columns,'benchmark_overview':benchmark_overview,
             'table':table,'flow':flow,'chart':chart,'status':fresh_status}.get(kind,bullets)(canvas,data)
        canvas.footer(data,content.get('date','2026-11-13'))
        path=previews/f'slide-{i:02d}.png';canvas.image.save(path)
        images.append(canvas.image.copy())
        (previews/f'slide-{i:02d}.layout.json').write_text(json.dumps(canvas.layout,ensure_ascii=False,indent=2)+'\n')
        all_issues += [f'Slide {i}: {issue}' for issue in canvas.issues]
    prs.save(output)
    thumb_w,thumb_h=480,270;cols=3;rows=math.ceil(len(images)/cols)
    montage=Image.new('RGB',(cols*thumb_w,rows*(thumb_h+30)),C['pale']);draw=ImageDraw.Draw(montage)
    for i,image in enumerate(images):
        x=(i%cols)*thumb_w;y=(i//cols)*(thumb_h+30)
        image=image.resize((thumb_w,thumb_h),Image.Resampling.LANCZOS);montage.paste(image,(x,y))
        draw.text((x+10,y+thumb_h+5),f'{i+1:02}',font=font(10),fill=C['ink'])
    montage.save(RUN/'deck_montage.png')
    manifest={'pptx':str(output),'slides':len(slides),'preview_directory':str(previews),'montage':str(RUN/'deck_montage.png'),'layout_warnings':all_issues,'preview_note':'PNG previews share the same layout commands; PowerPoint may render font metrics slightly differently.'}
    (RUN/'deck_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(manifest,ensure_ascii=False,indent=2))
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--content',type=Path,default=RUN/'deck_content.json')
    parser.add_argument('--output',type=Path,default=DEFAULT_OUTPUT)
    args=parser.parse_args()
    build(json.loads(args.content.read_text()),args.output)
