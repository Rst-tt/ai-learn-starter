#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成《微积分小讲义》演示 PDF（扫描感、无文字层）。

需要 pillow。字体优先用系统里的微软雅黑 / 苹方 / 文泉驿。
这是 examples 的辅助脚本，正常用户用不到它。

    python examples/demo-book/generate_demo_book.py
"""

import os
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
W, H = 1240, 1754  # A4 @ 150 dpi
MARGIN_X, MARGIN_TOP = 118, 110
PAPER = (249, 247, 241)
INK = (34, 34, 36)
MUTED = (110, 108, 102)
ACCENT = (150, 60, 30)

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]
BOLD_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]


def pick_font(cands):
    for p in cands:
        if os.path.exists(p):
            return p
    return None


REGULAR = pick_font(FONT_CANDIDATES)
BOLD = pick_font(BOLD_CANDIDATES) or REGULAR
if not REGULAR:
    print("找不到中文字体；装一个 Noto Sans CJK 再跑。")
    sys.exit(1)


def font(size, bold=False):
    return ImageFont.truetype(BOLD if bold else REGULAR, size)


def wrap(draw, text, fnt, max_width):
    lines = []
    for para in text.split("\n"):
        if not para.strip():
            lines.append("")
            continue
        cur = ""
        for ch in para:
            if draw.textlength(cur + ch, font=fnt) <= max_width:
                cur += ch
            else:
                if cur:
                    lines.append(cur)
                cur = ch
        if cur:
            lines.append(cur)
    return lines


def paper_page(seed=0):
    """带一点点纸张噪点的底（不影响阅读）。"""
    random.seed(seed)
    base = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(base)
    for _ in range(2600):
        x, y = random.randrange(W), random.randrange(H)
        c = random.randrange(238, 251)
        d.point((x, y), fill=(c, c - 1, c - 3))
    return base


def draw_lines(d, lines, x, y, fnt, line_h, fill=INK):
    for line in lines:
        if line:
            d.text((x, y), line, font=fnt, fill=fill)
        y += line_h
    return y


def content_page(blocks, printed_no, header="微积分小讲义 · 第 1 章 函数与极限"):
    img = paper_page(printed_no + 7)
    d = ImageDraw.Draw(img)
    # 页眉
    f_small = font(21)
    d.text((MARGIN_X, 62), header, font=f_small, fill=MUTED)
    # 正文
    y = MARGIN_TOP + 28
    max_w = W - 2 * MARGIN_X
    for kind, text in blocks:
        if kind == "title":
            f = font(48, True)
            lines = wrap(d, text, f, max_w)
            y = draw_lines(d, lines, MARGIN_X, y, f, 66)
            y += 16
        elif kind == "h":
            f = font(38, True)
            lines = wrap(d, text, f, max_w)
            y = draw_lines(d, lines, MARGIN_X, y, f, 54)
            y += 12
        elif kind == "body":
            f = font(29)
            lines = wrap(d, text, f, max_w)
            y = draw_lines(d, lines, MARGIN_X, y, f, 46)
            y += 14
        elif kind == "formula":
            f = font(31)
            lines = wrap(d, text, f, max_w - 40)
            y = draw_lines(d, lines, MARGIN_X + 40, y, f, 48, fill=INK)
            y += 8
        elif kind == "note":
            f = font(26)
            lines = wrap(d, text, f, max_w - 36)
            y = draw_lines(d, lines, MARGIN_X + 20, y, f, 40, fill=ACCENT)
            y += 12
        elif kind == "gap":
            y += int(text)
        else:
            f = font(29)
            lines = wrap(d, text, f, max_w)
            y = draw_lines(d, lines, MARGIN_X, y, f, 46)
            y += 12
        if y > H - 170:
            raise SystemExit(f"第 {printed_no} 页内容溢出（y={y}），删一点或分页。")
    # 页脚
    f_no = font(24)
    label = f"· {printed_no} ·"
    tw = d.textlength(label, font=f_no)
    d.text(((W - tw) / 2, H - 92), label, font=f_no, fill=MUTED)
    return img


def cover():
    img = paper_page(1)
    d = ImageDraw.Draw(img)
    d.rectangle([70, 70, W - 70, H - 70], outline=(160, 150, 130), width=2)
    f_title = font(92, True)
    t = "微积分小讲义"
    tw = d.textlength(t, font=f_title)
    d.text(((W - tw) / 2, 430), t, font=f_title, fill=INK)
    f_sub = font(36)
    s = "—— 示例讲义 ——"
    sw = d.textlength(s, font=f_sub)
    d.text(((W - sw) / 2, 580), s, font=f_sub, fill=MUTED)
    f_ch = font(48, True)
    c = "第 1 章　函数与极限"
    cw = d.textlength(c, font=f_ch)
    d.text(((W - cw) / 2, 830), c, font=f_ch, fill=ACCENT)
    f_note = font(25)
    n = "AI 生成的演示用书 · 仅用于 ai-learn-starter"
    nw = d.textlength(n, font=f_note)
    d.text(((W - nw) / 2, 1490), n, font=f_note, fill=MUTED)
    f_date = font(24)
    dt = "2026 年 12 月"
    dw = d.textlength(dt, font=f_date)
    d.text(((W - dw) / 2, 1545), dt, font=f_date, fill=MUTED)
    return img


def toc_page(entries):
    img = paper_page(2)
    d = ImageDraw.Draw(img)
    d.text((MARGIN_X, MARGIN_TOP), "目　录", font=font(46, True), fill=INK)
    y = MARGIN_TOP + 150
    f = font(29)
    for level, label, page in entries:
        indent = 0 if level == 0 else 46
        d.text((MARGIN_X + indent, y), label, font=f, fill=INK)
        # 点线
        x0 = MARGIN_X + indent + d.textlength(label, font=f) + 16
        x1 = W - MARGIN_X - 70
        dots = "·" * max(0, int((x1 - x0) // 11))
        d.text((x0, y + 4), dots, font=font(26), fill=(150, 145, 135))
        num = str(page)
        nw = d.textlength(num, font=f)
        d.text((W - MARGIN_X - nw, y), num, font=f, fill=INK)
        y += 56 if level == 0 else 50
    f_note = font(23)
    d.text((MARGIN_X, y + 50), "说明：本讲义为演示用的原创样例，内容由 AI 撰写，不对应任何正式课程。", font=f_note, fill=MUTED)
    return img


PAGES = [
    [
        ("h", "1.1　函数的概念"),
        ("body", "在自然界里，一个量的变化常常伴随着另一个量的变化。正方形的边长 x 决定它的面积 y = x²；物体下落的时间 t 决定下落的距离。描述这种“一个输入对应一个输出”的关系，就是函数的任务。"),
        ("body", "定义 1.1（函数）　设 A、B 是两个非空数集。如果对 A 中每一个数 x，按照某个对应法则 f，B 中都有唯一确定的数 y 与它对应，那么称 f 是从 A 到 B 的一个函数，记作 y = f(x)，x ∈ A。x 叫自变量，y 叫因变量，A 叫定义域。"),
        ("body", "例 1.1　判断下列对应是不是函数："),
        ("formula", "(1) x 为任意实数，y = x²；"),
        ("formula", "(2) x 为任意实数，y² = x。"),
        ("body", "解　(1) 每个 x 只有一个平方，所以是函数。(2) 当 x > 0 时，y 有两个值，不满足“唯一确定”，所以不是函数。"),
    ],
    [
        ("h", "1.1　函数的概念（续）"),
        ("body", "定义 1.2（单调性）　设函数 f 的定义域是 D。如果对 D 中任意两个数 x₁ < x₂，都有 f(x₁) < f(x₂)，就称 f 在 D 上单调递增；如果都有 f(x₁) > f(x₂)，就称 f 在 D 上单调递减。"),
        ("body", "例 1.2　f(x) = x² 在 [0, +∞) 上单调递增，在 (−∞, 0] 上单调递减。"),
        ("body", "解　在 [0, +∞) 上任取 0 ≤ x₁ < x₂。则"),
        ("formula", "f(x₂) − f(x₁) = x₂² − x₁² = (x₂ − x₁)(x₂ + x₁)。"),
        ("body", "因为 x₂ − x₁ > 0 且 x₂ + x₁ > 0，所以 f(x₂) > f(x₁)。因此 f 在 [0, +∞) 上单调递增。"),
        ("note", "练习 1.1　判断 f(x) = 2x + 1 在实数集上的单调性，并写出理由。"),
    ],
    [
        ("h", "1.2　数列极限的直观意义"),
        ("body", "考察数列 1，1/2，1/3，…，1/n，… 随着 n 越来越大，这些项越来越接近 0，但永远不等于 0。我们称 0 是这个数列的极限，记作 lim(n→∞) 1/n = 0。"),
        ("body", "定义 1.3（数列极限）　对任意给定的正数 ε，如果总存在正整数 N，使得当 n > N 时，都有 |aₙ − L| < ε，就称数列 {aₙ} 收敛于 L，记作 lim(n→∞) aₙ = L。"),
        ("note", "读法：ε 是任意小的正数，N 依赖于 ε。顺序是“先给 ε，再找 N”，不能反过来。"),
        ("body", "例 1.3　证明 lim(n→∞) 1/n = 0。"),
        ("body", "分析　要使 |1/n − 0| < ε，只要 1/n < ε，也就是 n > 1/ε。于是取 N 为 1/ε 的整数部分；当 n > N 时就有 1/n < ε。"),
    ],
    [
        ("h", "1.2　数列极限的直观意义（续）"),
        ("body", "证明　对任意 ε > 0，取 N = [1/ε]，其中 [·] 表示取整数部分。当 n > N 时，n > 1/ε；两边取倒数得 1/n < ε。因此 |1/n − 0| < ε。按定义，lim(n→∞) 1/n = 0。"),
        ("body", "注意　上面的 N 依赖于 ε：ε 越小，N 越大。这是 ε-N 证明的常态。"),
        ("note", "练习 1.2　用定义证明 lim(n→∞) 2/n = 0。"),
    ],
    [
        ("h", "1.3　导数的定义"),
        ("body", "匀速运动中，速度 v = s/t。变速运动中，一段很短时间内的平均速度 Δs/Δt，在 Δt → 0 时趋于瞬时速度。把这个想法写成极限，就得到导数。"),
        ("body", "定义 1.4（导数）　设 y = f(x) 在点 x₀ 的某个邻域内有定义。如果极限"),
        ("formula", "lim(Δx→0) [f(x₀ + Δx) − f(x₀)] / Δx"),
        ("body", "存在，就称 f 在 x₀ 处可导，这个极限叫作 f 在 x₀ 处的导数，记作 f′(x₀)。"),
        ("body", "导数的几何意义：曲线 y = f(x) 在点 (x₀, f(x₀)) 处切线的斜率。"),
    ],
    [
        ("h", "1.3　导数的定义（续）"),
        ("body", "例 1.4　求 f(x) = x² 在 x = 2 处的导数。"),
        ("body", "解　f′(2) = lim(Δx→0) [f(2 + Δx) − f(2)] / Δx"),
        ("formula", "= lim(Δx→0) [(2 + Δx)² − 2²] / Δx"),
        ("formula", "= lim(Δx→0) [4Δx + (Δx)²] / Δx"),
        ("formula", "= lim(Δx→0) (4 + Δx) = 4。"),
        ("note", "练习 1.3　求 f(x) = 3x 的导数。"),
    ],
    [
        ("h", "本章小结"),
        ("body", "1. 函数：对定义域中的每个 x，都有唯一确定的 y 与它对应。判断时先看“唯一性”。"),
        ("body", "2. 数列极限：n 无限增大时，aₙ 无限接近 L。定义用 ε 和 N 来说清楚什么叫“无限接近”。"),
        ("body", "3. 导数：函数在一点的瞬时变化率，f′(x₀) = lim(Δx→0) Δy/Δx。"),
        ("body", "易错一：把“无限接近”说成“等于”。aₙ 可以永远不等于 L。"),
        ("body", "易错二：求导时把 Δx 当成 0 直接代入。应当先化简，再令 Δx → 0。"),
    ],
    [
        ("h", "习题 1"),
        ("body", "1. 判断下列对应是不是函数："),
        ("formula", "(1) x ↦ 2x + 1，x 为任意实数；"),
        ("formula", "(2) y² = x，x ∈ [0, +∞)。"),
        ("body", "2. 判断 f(x) = −x 在实数集上的单调性，并用定义说明理由。"),
        ("body", "3. 用定义证明 lim(n→∞) 3/n = 0。"),
        ("body", "4. 求 f(x) = x² + 1 在 x = 1 处的导数。"),
        ("body", "5. 说明 f(x) = |x| 在 x = 0 处是否可导。"),
    ],
    [
        ("h", "参考答案"),
        ("body", "1. (1) 是函数；(2) 不是函数。因为 x > 0 时 y 有两个值。"),
        ("body", "2. f 在实数集上单调递减。任取 x₁ < x₂，则 f(x₁) = −x₁ > −x₂ = f(x₂)。"),
        ("body", "3. 对任意 ε > 0，取 N = [3/ε]。当 n > N 时，n > 3/ε，所以 3/n < ε，即 |3/n − 0| < ε。"),
        ("body", "4. f′(1) = lim(Δx→0) [(1 + Δx)² + 1 − 2] / Δx = lim(2Δx + (Δx)²) / Δx = lim(2 + Δx) = 2。"),
        ("body", "5. 不可导。左极限 lim(Δx→0⁻) |Δx|/Δx = −1，右极限 lim(Δx→0⁺) |Δx|/Δx = 1，两个极限不相等。"),
    ],
    [
        ("h", "关于这本讲义"),
        ("body", "这是 ai-learn-starter 的演示用书，由 AI 撰写的原创内容，不对应任何正式课程。"),
        ("body", "全书 10 个印刷页，加上封面和目录，共 12 个 PDF 页。换算关系：PDF 页 = 印刷页 + 2。"),
        ("body", "你可以自由复制、修改本讲义（与仓库同为 MIT 许可）。"),
        ("note", "拿它试一遍：加书 → 填书卡 → 开始讲 1.1。"),
    ],
]

TOC = [
    (0, "第 1 章　函数与极限", 1),
    (1, "1.1　函数的概念", 1),
    (1, "1.2　数列极限的直观意义", 3),
    (1, "1.3　导数的定义", 5),
    (1, "本章小结", 7),
    (1, "习题 1", 8),
    (0, "参考答案", 9),
    (0, "关于这本讲义", 10),
]


def main():
    images = [cover(), toc_page(TOC)]
    for i, blocks in enumerate(PAGES, start=1):
        images.append(content_page(blocks, printed_no=i))
    out = HERE / "微积分小讲义.pdf"
    images[0].save(
        out,
        "PDF",
        resolution=150.0,
        save_all=True,
        append_images=images[1:],
        quality=85,
    )
    print(f"写出 {out}（{len(images)} 页，{out.stat().st_size/1024/1024:.1f} MB）")


if __name__ == "__main__":
    main()
