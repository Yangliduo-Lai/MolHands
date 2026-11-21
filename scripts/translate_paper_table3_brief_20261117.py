#!/usr/bin/env python3
"""Embed the original paper's complete Table 3 with translated header cells."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re

from lxml import html, etree

ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'runs/brief-table3-chinese-20261117'
PAGE=ROOT/'MolHands省流版.html'
PAPER=RUN/'paper-v1.html'
TRANSLATIONS={
    'Model':'模型名称',
    'Pocket':'蛋白质口袋适配',
    'Phar.':'药效团空间条件',
    'Structure':'分子结构质量',
    'UniDock':'UniDock对接匹配评分↓（千卡／摩尔）',
    'PB Inter.':'蛋白质–配体空间检查通过率↑（%）',
    'SR':'药效团位置条件满足率↑（%）',
    'Parsed':'化学结构解析与清理成功率↑（%）',
    'RO5':'利平斯基类药性五规则通过率↑（%）',
    'N Hvy':'平均非氢原子数（个）',
    'PB Intra.':'分子内部几何检查通过率↑（%）',
    'CD':'CrossDocked2020数据集',
    'PL':'PLINDER数据集',
    'R':'原始提交结构',
    'O':'统一局部优化后',
}
doc=html.fromstring(PAPER.read_bytes())
source=doc.xpath('//*[@id="S5.T3"]//table')[0]
rows=source.xpath('./tbody/tr')
assert len(rows)==17 and all(len(row)==23 for row in rows[4:])
table=etree.Element('table',{'class':'paper-results','aria-label':'3D-Fit原论文表3，全部模型和数值，中文完整表头'})
cols=etree.SubElement(table,'colgroup')
etree.SubElement(cols,'col',{'style':'width:142px'})
etree.SubElement(cols,'col',{'span':'22','style':'width:60px'})
head=etree.SubElement(table,'thead')
for row in rows[:4]:
    new=deepcopy(row)
    for cell in new:
        value=' '.join(cell.text_content().split())
        assert value in TRANSLATIONS,value
        for child in list(cell):cell.remove(child)
        cell.tag='th';cell.text=TRANSLATIONS[value]
        cell.attrib.pop('style',None)
        cell.set('scope','colgroup' if int(cell.get('colspan','1'))>1 else 'col')
    head.append(new)
body=etree.SubElement(table,'tbody')
for row in rows[4:]:body.append(deepcopy(row))
assert [etree.tostring(r) for r in body]==[etree.tostring(r) for r in rows[4:]]
markup=html.tostring(table,encoding='unicode',pretty_print=True)
figure='''    <figure class="paper-table" aria-labelledby="paper-table3-caption">
      <figcaption id="paper-table3-caption"><a href="https://arxiv.org/html/2607.18144v1#S5.T3" target="_blank" rel="noopener noreferrer">原论文表3</a>：蛋白质口袋＋药效团位置条件下的生成结果。表头中文译写，模型与数值保留原文；横向滚动查看完整表格。</figcaption>
      <div class="paper-table-scroll" role="region" aria-label="原论文表3完整结果，可横向滚动" tabindex="0">
'''+markup+'''      </div>
    </figure>'''

original=PAGE.read_text()
(RUN/'before-original-table.html').write_text(original)
current=html.fromstring(original)
assert len(current.xpath('//table[@class="benchmark-table"]'))==1
updated=re.sub(r'    <table class="benchmark-table".*?</table>',lambda _:figure,original,count=1,flags=re.S)
assert updated!=original
spatial='''    <p><strong>空间限制：</strong>原子锚点指定元素与位置；药效团指定化学功能及位置；残基相互作用指定接触类型与蛋白质局部单元。条件可以分别加入，也可以要求在同一个分子上联合满足。</p>
'''
updated=updated.replace('    <figure class="paper-table"',spatial+'    <figure class="paper-table"',1)
scale='''    <h3 class="subheading">数据规模</h3>
    <p><strong>原论文v1：</strong>CrossDocked2020为<strong>948个</strong>复合物，PLINDER为<strong>505个</strong>，上表为该版本的公开结果。</p>
    <p class="data"><a href="https://github.com/insilicomedicine/bench-3d-fit/tree/7df1d57d75586519a5c219395b38c716d85f2c3e" target="_blank" rel="noopener noreferrer">官方代码v0.2.0</a>：CrossDocked2020为<strong>204个</strong>，PLINDER为<strong>280个</strong>，合计<strong>484个蛋白质–配体复合物</strong>；五类任务配置可派生<strong>2,420个任务实例</strong>。</p>'''
updated=re.sub(r'    <h3 class="subheading">数据规模</h3>.*?(?=\n  </section>)',lambda _:scale,updated,count=1,flags=re.S)
style='''
    .paper-table{margin:18px 0 22px}
    .paper-table figcaption{font-size:12px;line-height:1.8;margin-bottom:9px;color:var(--muted)}
    .paper-table-scroll{max-width:100%;overflow-x:auto;border:1px solid var(--line);overscroll-behavior-x:contain}
    .paper-table-scroll:focus-visible{outline:2px solid var(--teal);outline-offset:3px}
    .paper-results{width:1462px;min-width:1462px;table-layout:fixed;font-size:12px;line-height:1.5;color:#17212b;font-variant-numeric:tabular-nums}
    .paper-results th,.paper-results td{text-align:center;vertical-align:middle;border:1px solid #dce3e9;padding:7px 5px!important}
    .paper-results thead th{font-size:11px;white-space:normal;color:var(--ink);background:#eef3f6;font-weight:700;line-height:1.6}
    .paper-results tbody td{white-space:nowrap;font-size:12px}
    .paper-results tbody td:first-child{font-weight:400}
    .paper-results tr>:first-child[rowspan="4"],.paper-results tbody tr>td:first-child{position:sticky;left:0;background:#fff;z-index:1;text-align:left;padding-left:10px!important}
    .paper-results tr>:first-child[rowspan="4"]{background:#eef3f6}
    .paper-results .ltx_text{color:var(--ltx-fg-color,inherit)}
    .paper-results .ltx_font_bold{font-weight:800}
    .paper-results .ltx_underline{text-decoration:underline;text-underline-offset:2px}
    .paper-results .ltx_border_t{border-top:1.5px solid #8798a6}
    .paper-results .ltx_border_bb{border-bottom:2px solid #8798a6}
'''
updated=updated.replace('  </style>',style+'  </style>',1)
check=html.fromstring(updated)
result=check.xpath('//table[@class="paper-results"]')[0]
def canonical_content(element):
    clone=deepcopy(element)
    for node in clone.iter():
        if node.text is not None and not node.text.strip():node.text=None
        if node.tail is not None and not node.tail.strip():node.tail=None
    return etree.tostring(clone,method='c14n')
assert [canonical_content(r) for r in result.xpath('./tbody/tr')]==[canonical_content(r) for r in rows[4:]]
assert len(result.xpath('./tbody/tr'))==13
assert check.xpath('//h2/text()')==current.xpath('//h2/text()')
for label in ['gap-title','recent-work-title','approach-title']:
    a=current.xpath(f'//section[@aria-labelledby="{label}"]')[0]
    b=check.xpath(f'//section[@aria-labelledby="{label}"]')[0]
    assert etree.tostring(a)==etree.tostring(b),label
PAGE.write_text(updated)
report={'source_url':'https://arxiv.org/html/2607.18144v1#S5.T3',
        'table':'原论文Table3完整结果','header_translations':TRANSLATIONS,
        'model_rows':13,'columns_including_model':23,'all_original_body_cells_preserved':True,
        'other_sections_preserved':True,'page_sha256':sha256(updated.encode()).hexdigest()}
(RUN/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='header_translations'},ensure_ascii=False))
