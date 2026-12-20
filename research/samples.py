# /// script
# dependencies = ["reportlab>=4,<5", "pillow>=10"]
# ///
"""Generate synthetic PDFs only. Run with uv run research/samples.py."""
from pathlib import Path
from math import hypot, sin, cos

from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

OUT = Path(__file__).resolve().parents[1] / 'output/pdf'
W, H = A4
M = 20 * mm


def page(name):
    c = Canvas(str(OUT / (name + '.pdf')), pagesize=A4, invariant=True)
    c.setTitle('LJ2405D / ' + name)
    return c


def label(c, x, y, text, size=11, face='CN'):
    c.setFont(face, size)
    c.drawString(x, y, text)


def heading(c, title, code):
    label(c, M, H-74, 'LJ2405D     /     A4     /     600 DPI', 10, 'Helvetica-Bold')
    label(c, W-M-68, H-74, code, 10, 'Helvetica-Bold')
    c.setLineWidth(0.6)
    c.line(M, H-85, W-M, H-85)
    label(c, M, H-130, title, 24, 'Bold')


def calibration():
    c = page('calibration')
    heading(c, '纸面定位与缩放', 'POSITION')
    label(c, M, H-158, '按实际大小打印（100%）。四角长线交点距相邻纸边均为 10 mm，短刻度间隔 1 mm。', 10)
    for x, dx in [(0, 1), (W, -1)]:
        for y, dy in [(0, 1), (H, -1)]:
            c.saveState()
            c.translate(x, y)
            c.scale(dx*mm, dy*mm)
            c.setLineWidth(0.15)
            for i in range(3, 16):
                end = 16 if i == 10 else 12 if i % 5 == 0 else 11
                c.line(i, 10, i, end)
                c.line(10, i, end, i)
            c.restoreState()
    c.line(W/2-25, H/2, W/2+25, H/2)
    c.line(W/2, H/2-25, W/2, H/2+25)
    c.circle(W/2, H/2, 10)
    label(c, W/2+32, H/2-3, '105  /  148.5 mm', 9, 'Helvetica')
    start, y = W/2-50*mm, 100*mm
    c.line(start, y, start+100*mm, y)
    for i in range(101):
        x = start + i*mm
        c.line(x, y, x, y+(6 if i%10 == 0 else 4 if i%5 == 0 else 2)*mm)
        if i%10 == 0:
            c.setFont('Helvetica', 9)
            c.drawCentredString(x, y-15, str(i))
    label(c, start+105*mm, y-15, 'mm', 9, 'Helvetica')
    label(c, M, 175, '驱动  ____________       标尺实测  __________ mm       裁切  ______________')
    label(c, M, 135, '交点至纸边（mm）      左 ________     右 ________     上 ________     下 ________')
    c.save()


def quality():
    c = page('quality')
    heading(c, '中文与细线', 'TEST   1 / 2')
    for i, size in enumerate([18, 14, 12, 10, 8, 6]):
        y = 640 - i*42
        label(c, M, y, f'{size} pt', 10, 'Helvetica')
        label(c, M+60, y, '晨雾散尽，远山与湖畔的树影渐渐清晰。0123456789', size)
    label(c, M, 350, '检查笔画、横竖细线与斜线是否连贯。', 13, 'Bold')
    for i, width in enumerate([0.12, 0.25, 0.5, 0.75, 1]):
        y = 300 - 45*i
        label(c, M, y, f'{width} pt', 10, 'Helvetica')
        c.setLineWidth(width)
        c.line(M+60, y, W-M-100, y)
        for j in range(10):
            x = W-M-80 + j*8
            c.line(x, y-10, x, y+10)
            c.line(x, y-10, x+7, y+10)
    c.showPage()
    heading(c, '灰阶与位图', 'TEST   2 / 2')
    label(c, M, 655, '从白到黑共 11 级，检查相邻色块是否可辨。')
    for i in range(11):
        x = M + i*44
        c.setFillGray(1-i/10)
        c.rect(x, 565, 38, 60, stroke=1, fill=1)
        c.setFillGray(0)
        label(c, x+5, 545, f'{10*i}%', 9, 'Helvetica')
    label(c, M, 460, '合成灰度图', 15, 'Bold')
    label(c, M, 432, '左侧为平滑渐变，右侧为逐渐变密的同心圆。检查断带、白线与缺块。')
    img = Image.new('L', (1200, 480))
    img.putdata([round(x*255/599) if x < 600 else
                 round(128+110*sin(hypot(x-900, y-240)**2/900)*cos(y/240))
                 for y in range(480) for x in range(1200)])
    c.drawInlineImage(img, M, 210, W-2*M, (W-2*M)*0.4)
    c.save()


def sequence():
    for name, labels in [('duplex', ['第一张正面', '第一张背面', '第二张正面']),
                         ('job-a', ['任务 A']), ('job-b', ['任务 B'])]:
        c = page(name)
        for n, text in enumerate(labels, 1):
            heading(c, text, f'PAGE   {n} / {len(labels)}')
            c.setLineWidth(3)
            c.line(W/2, 578, W/2, 665)
            for dx in (-25, 25):
                c.line(W/2+dx, 634, W/2, 665)
            c.setFont('Helvetica-Bold', 78)
            c.drawCentredString(W/2, 455, str(n) if name == 'duplex' else name[-1].upper())
            label(c, M, 100, '翻页后箭头应朝上。第三页的背面应留白。' if name == 'duplex'
                  else '核对任务顺序与份数。')
            c.showPage()
        c.save()


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    for name, weight in [('CN', 'Light'), ('Bold', 'Medium')]:
        pdfmetrics.registerFont(TTFont(name, f'/System/Library/Fonts/STHeiti {weight}.ttc',
                                       subfontIndex=1))
    calibration()
    quality()
    sequence()
    print(f'Saved PDFs to {OUT}. No jobs sent.')
