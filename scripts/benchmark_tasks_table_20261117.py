#!/usr/bin/env python3
"""Put five task descriptions beside an unmodified original 3D-Fit table.

Read the latest saved deck. Patch only the benchmark page, its notes and the
image relationship/package metadata required for the original table image.
"""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import argparse
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.util import Pt

from refresh_related_methods_20261115 import Painter, C, serialize

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'MolHands.pptx'
RUN = ROOT / 'runs/benchmark-tasks-table-20261117'
ASSET = ROOT / 'runs/research-deck-20261114/assets/3dfit_table3.png'
TASKS = [
    ('01', 'Pocket-only｜仅给口袋', '自主设计分子与三维摆放，检查几何与口袋适配。'),
    ('02', '+ Anchor｜原子锚点', '指定元素、坐标与容差，要求原子落在目标区域。'),
    ('03', '+ Pharmacophore｜药效团', '指定化学功能及位置〔如某处需有氢键受体〕。'),
    ('04', '+ Interaction｜残基接触', '指定接触类型与蛋白残基，要求形成对应相互作用。'),
    ('05', 'All conditions｜组合条件', '在同一候选上，同时满足以上三类附加条件。'),
]
NOTES = '''

2026-11-17：按用户请求将本页改为“左侧五类任务＋右侧论文实际结果表”。

右侧为3D-Fit arXiv v1的Table 3原表图片：Pocket+Pharmacophore Point Conditioned Generation。嵌入原图片完整内容，仅按比例缩放，未删行、改数、重排、裁剪或以自制表替代。本表只展示“口袋＋药效团”任务，不代表左侧五类任务都使用同一批输出或都有同一套专用模型结果。

左侧任务沿用固定代码v0.2.0的五种配置：pocket、pocket_fragment、pocket_pharmacophore、pocket_pli、pocket_all。所有任务均给蛋白口袋，输出新的分子图和三维坐标。Anchor在该评测中检查指定元素原子的空间位置，不等于保留完整片段的键图；药效团是化学功能及位置约束，不代表真实药效；Interaction是接触类型和目标残基条件；All组合后三类条件。论文v1主表为四组，未单列pocket_pli主表，因此未声称有五张原论文任务主表。

数据版本分开：固定代码commit 7df1d57d75586519a5c219395b38c716d85f2c3e（v0.2.0）中CrossDocked204例、PLINDER280例，总计484复合物。若每例执行五类配置可派生2420个任务实例，不是2420个独立复合物，也不表示已运行2420次。每例固定一组锚点、一个药效团点、一个残基接触条件。论文v1报告CrossDocked948例和PLINDER505例；右图原论文数值不能改标为左侧当前数据的重跑结果。

读表：CD=CrossDocked，PL=PLINDER。R=原始提交结构，O=统一UniDock局部优化后（分子图不变，不是全局重新对接）。UniDock为可评分样本的中位数，单位kcal/mol，越低越有利。PB Intra=分子内部几何检查通过率；PB Inter=蛋白-配体检查通过率；SR=药效团位置条件满足率；Parsed=可解析输出率；RO5=满足类药性规则的比例；N Hvy=非氢原子数。通过率列是百分比，原子数不带百分号。各分项不可相乘当联合成功率。表中红字表示原作者定义的低于阈值结果，颜色不是我们另加的标记。

本页特色总结为：可组合空间条件；在提交结构与局部优化后分别评价几何、口袋适配及条件遵循。图和评分均为计算评估，不是活性/药效实验。

来源：
3D-Fit论文v1，Table3及Sections4–5：https://arxiv.org/html/2607.18144v1
固定代码：https://github.com/insilicomedicine/bench-3d-fit/tree/7df1d57d75586519a5c219395b38c716d85f2c3e
原表本地图片：runs/research-deck-20261114/assets/3dfit_table3.png
数据核验：runs/research-deck-20261114/benchmark_evidence.json
'''


def draw(source):
    temp = Presentation()
    temp.slide_width, temp.slide_height = Pt(960), Pt(540)
    s = temp.slides.add_slide(temp.slide_layouts[6])
    p = Painter(s)
    # Retain the user's current header text, including current page label.
    for j, sh in enumerate(list(source.shapes)[:3]):
        assert sh.has_text_frame
        x, y, w, h = [getattr(sh, k) / 12700 for k in ['left', 'top', 'width', 'height']]
        p.text(sh.text, x, y, w, h, size=9.2, bold=j == 0,
               ink='087D82' if j == 0 else C['muted'],
               align='right' if j == 2 else 'left', name=f'preserved-header-{j}')
    p.rect(35, 36.7, 890, .5, 'CBD5DE')
    p.text('主 Benchmark：3D-Fit 的任务与实际结果', 35, 54, 890, 36,
           size=24, bold=True, ink=C['ink'], name='benchmark-title')
    p.text('输入蛋白口袋与可选空间条件，输出分子图〔原子、键〕及三维坐标；通用LLM基线读文本，生成时不调用工具。',
           36, 99, 888, 29, size=11.6, ink=C['text'], name='benchmark-definition')

    left_x, left_w, right_x, right_w = 35, 310, 365, 560
    p.text('五类任务｜均以蛋白口袋为输入', left_x, 136, left_w, 18,
           size=12.7, bold=True, ink=C['ink'], name='tasks-column-title')
    p.text('论文原表｜Table 3：口袋＋药效团条件', right_x, 136, right_w, 18,
           size=12.7, bold=True, ink=C['ink'], name='results-column-title')
    p.rect(left_x, 157, left_w, .7, '087D82')
    p.rect(right_x, 157, right_w, .7, '087D82')

    y, rh = 165, 54
    for i, (num, title, body) in enumerate(TASKS):
        p.rect(left_x, y, left_w, rh - 4, 'F1F6F7' if i % 2 == 0 else 'F7F9FB')
        p.text(num, left_x + 9, y + 8, 24, 15, size=10.5, bold=True,
               ink='087D82', name=f'task-number-{i}')
        p.text(title, left_x + 37, y + 7, left_w - 47, 17,
               size=11.7, bold=True, ink=C['ink'], name=f'task-title-{i}')
        p.text(body, left_x + 37, y + 27, left_w - 47, 25,
               size=10.3, ink=C['text'], name=f'task-detail-{i}')
        y += rh

    p.rect(left_x, 444, left_w, 59, 'EAF4F3')
    p.text('数据规模〔固定代码v0.2.0〕', left_x + 10, 451, left_w - 20, 15,
           size=10.7, bold=True, ink='087D82', name='benchmark-data-label')
    p.text('CrossDocked 204＋PLINDER 280＝484例\n五类任务可派生2,420个任务实例。',
           left_x + 10, 471, left_w - 20, 27, size=10.5,
           ink=C['text'], name='benchmark-data-scale')

    image_y = 165
    im = Image.open(ASSET).convert('RGB')
    image_h = right_w * im.height / im.width
    pic = s.shapes.add_picture(str(ASSET), Pt(right_x), Pt(image_y), width=Pt(right_w))
    pic.name = '3dfit-original-table3'
    # Only the preview is rasterized; the PPT embeds the exact source PNG bytes.
    p.image.paste(im.resize((round(right_w * 2), round(image_h * 2)), Image.Resampling.LANCZOS),
                  (round(right_x * 2), round(image_y * 2)))
    assert image_y + image_h < 479
    p.layout.append({'name': pic.name, 'x': right_x, 'y': image_y,
                     'w': right_w, 'h': image_h, 'asset': str(ASSET)})

    p.text('CD / PL：CrossDocked / PLINDER；R / O：提交结构 / UniDock局部优化后。',
           right_x, 480, right_w, 12, size=8.9, ink=C['muted'], name='table-data-state-legend')
    p.text('PB Intra / Inter：内部几何 / 蛋白–配体检查；SR：药效团满足率；UniDock越低越好。',
           right_x, 493, right_w, 12, size=8.9, ink=C['muted'], name='table-metric-legend')
    p.rect(35, 509, 890, .7, '087D82')
    p.text('特色：空间条件可组合；分别评价几何、口袋适配与条件遵循，并在局部优化后再次检查。',
           36, 515, 888, 14, size=10.6, bold=True, ink=C['ink'], name='benchmark-feature')
    # Version distinction stays visible; detailed definitions and links are in notes.
    p.text('原表：论文v1，CD 948 / PL 505例，与左侧代码版数据分开引用。其余表头释义、来源及协议见本页备注。',
           36, 531, 888, 9, size=7.2, ink=C['muted'], name='benchmark-version-source')
    for sh in s.shapes:
        if sh.has_text_frame:
            sh.text_frame.word_wrap = True
    return s, p, pic


def main(apply=False):
    RUN.mkdir(exist_ok=True)
    original = OUT.read_bytes()
    digest = sha256(original).hexdigest()
    prs = Presentation(BytesIO(original))
    targets = [(i, s) for i, s in enumerate(prs.slides)
               if any(sh.has_text_frame and sh.text.startswith('主 Benchmark：3D-Fit')
                      for sh in s.shapes)]
    assert len(targets) == 1
    ix, target = targets[0]
    new, painter, picture = draw(target)
    painter.image.save(RUN / 'benchmark-preview.png')
    (RUN / 'layout.json').write_text(json.dumps(painter.layout, ensure_ascii=False, indent=2) + '\n')
    assert not painter.issues, painter.issues
    backup = RUN / f'before_{digest[:12]}.zip'
    if not backup.exists():
        with ZipFile(backup, 'w', ZIP_DEFLATED) as z:
            z.writestr(OUT.name, original)

    image_part, image_rid = target.part.get_or_add_image_part(str(ASSET))
    picture._element.blipFill.blip.rEmbed = image_rid
    target._element.cSld.replace(target._element.cSld.spTree, deepcopy(new._element.cSld.spTree))
    target.__dict__.pop('shapes', None)
    notes = target.notes_slide
    if '2026-11-17：按用户请求将本页改为“左侧五类任务＋右侧论文实际结果表”。' not in notes.notes_text_frame.text:
        notes.notes_text_frame.text += NOTES
    slide_part = str(target.part.partname).lstrip('/')
    rel_part = str(target.part.partname.rels_uri).lstrip('/')
    media_part = str(image_part.partname).lstrip('/')
    patch = {slide_part: serialize(target._element),
             str(notes.part.partname).lstrip('/'): serialize(notes._element),
             rel_part: target.part.rels.xml,
             media_part: image_part.blob}
    with ZipFile(BytesIO(original)) as z:
        ct = etree.fromstring(z.read('[Content_Types].xml'))
    ns = '{http://schemas.openxmlformats.org/package/2006/content-types}'
    if not any(e.tag == ns+'Default' and e.get('Extension') == 'png' for e in ct):
        el = etree.Element(ns+'Default', Extension='png', ContentType='image/png')
        ct.insert(0, el)
        patch['[Content_Types].xml'] = serialize(ct)
    report = {'source_sha256': digest, 'slide_index': ix + 1,
              'slide_count': len(prs.slides), 'applied': apply,
              'modified_parts': list(patch), 'asset': str(ASSET),
              'image_sha256': sha256(ASSET.read_bytes()).hexdigest(),
              'tasks': TASKS, 'layout_issues': painter.issues}
    if apply:
        assert OUT.read_bytes() == original, 'User file changed during patch'
        buffer = BytesIO()
        with ZipFile(BytesIO(original)) as a, ZipFile(buffer, 'w') as b:
            for info in a.infolist():
                b.writestr(info, patch.get(info.filename, a.read(info.filename)))
            for key in set(patch) - set(a.namelist()):
                b.writestr(key, patch[key])
        updated = buffer.getvalue()
        with ZipFile(BytesIO(original)) as a, ZipFile(BytesIO(updated)) as b:
            changed = [n for n in a.namelist() if a.read(n) != b.read(n)]
            added = list(set(b.namelist()) - set(a.namelist()))
            assert set(changed + added) == set(patch)
            assert b.read(media_part) == ASSET.read_bytes()
        check = Presentation(BytesIO(updated))
        assert len(check.slides) == len(prs.slides)
        assert [s.slide_id for s in check.slides] == [s.slide_id for s in prs.slides]
        OUT.write_bytes(updated)
        report.update(sha256_after=sha256(updated).hexdigest(),
                      changed_parts=changed, added_parts=added)
    (RUN / 'validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ['tasks']}, ensure_ascii=False))


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('--apply', action='store_true')
    main(a.parse_args().apply)
