#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""节前地图：把"这一节要干什么"画成一张图（不是四行字）。

输入一份 JSON（字段见下），输出单文件 HTML；装了 Playwright 时顺手导出 2 倍 PNG。

    python make_section_map.py --json 27-1.json --out "图/节前地图-27.1.html" --scale 2

JSON 格式：

    {
      "section": "27.1 不确定性关系式",
      "page": "PDF 232–235 / 书上 220–223",
      "problem": "为什么牛顿力学描述微观粒子会失效？",
      "steps": [
        {"title": "单缝衍射给角度", "detail": "d sinθ = λ"},
        ...
      ],
      "trunks": [
        {"id": "T1", "text": "Δx·Δp_x ≥ ħ/2（三维各分量同式）", "at": 3},
        ...
      ],
      "skip": ["§29.3 的严格证明（书上自己说"更严格的证明在 §29.3"）", "..."],
      "errors": ["把 h 和 ħ 混用：27.1.5 是 h，27.1.6 才是 ħ/2", "..."],
      "slug": "sec27-1-map"
    }

`at` 表示这条主干挂第几步（从 1 数）。
"""

import argparse
import json
import os
import re
import sys
import unicodedata

W = 1024
M = 56                      # 页边距
HEAD_H = 108
ROW_H = 104
ROW_GAP = 16
BAND_GAP = 26
BAND_MIN = 150


def tw(text, size):
    """粗估宽度：全角 1em、半角 0.55em。"""
    total = 0.0
    for ch in text:
        wide = unicodedata.east_asian_width(ch) in ("W", "F", "A") and ord(ch) > 0x2000
        total += 1.0 if wide else 0.55
    return total * size


def wrap(text, size, max_w):
    lines, cur = [], ""
    for ch in text:
        if tw(cur + ch, size) > max_w and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def esc(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def build(d):
    steps = d["steps"]
    trunks = d.get("trunks", [])
    col_w = (W - 2 * M - 20) // 2

    def band_h(items):
        h = 68
        for it in items:
            h += 15 * min(3, len(wrap("· " + it, 11, col_w - 32))) + 6
        return h

    BAND_H = max(BAND_MIN, band_h(d.get("skip", [])), band_h(d.get("errors", [])))
    body_h = len(steps) * (ROW_H + ROW_GAP) - ROW_GAP
    total_h = HEAD_H + body_h + BAND_GAP + BAND_H + M

    o = []
    a = o.append
    title = d["section"]
    slug = d.get("slug", "section-map")

    a('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">')
    a(f"<title>{esc(title)} · 节前地图</title>")
    a('<link href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif&family=Noto+Serif&display=swap" rel="stylesheet">')
    a("<style>")
    a("*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}")
    a(":root{--paper:#f5f5f5;--ink:#2d3142;--muted:#4f5d75;--soft:#5a6580;--accent:#bf4520;")
    a("--sans:'Geist','Noto Sans SC','PingFang SC','Microsoft YaHei',system-ui,sans-serif;")
    a("--mono:'Geist Mono',ui-monospace,monospace}")
    a("body{font-family:var(--sans);background:var(--paper);color:var(--ink);display:flex;justify-content:center;padding:32px}")
    a(".frame{width:100%;max-width:1200px;overflow-x:auto}")
    a(f"svg{{width:100%;min-width:{W}px;display:block}}")
    a("@media print{svg{min-width:0}}")
    a("</style></head><body><div class='frame'>")
    a(f'<svg viewBox="0 0 {W} {total_h}" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="{slug}-t {slug}-d">')
    a(f'<title id="{slug}-t">{esc(title)} 节前地图</title>')
    a(f'<desc id="{slug}-d">这一节要解决的问题、主线步骤、主干三条、可暂跳与常见错误。</desc>')
    a('<defs><marker id="ar" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><polygon points="0 0,8 3,0 6" fill="#4f5d75"/></marker></defs>')
    a(f'<rect width="100%" height="100%" fill="#f5f5f5"/>')

    # 页眉
    a(f'<text x="{M}" y="46" font-family="\'Geist\',\'Noto Sans SC\',sans-serif" font-size="20" font-weight="600" fill="#2d3142">{esc(title)}</text>')
    if d.get("page"):
        a(f'<text x="{M}" y="70" font-family="\'Geist Mono\',monospace" font-size="10" fill="#5a6580">{esc(d["page"])}</text>')
    a(f'<text x="{M}" y="96" font-family="\'Geist\',\'Noto Sans SC\',sans-serif" font-size="12" font-weight="500" fill="#4f5d75">这一节要解决：{esc(d["problem"])}</text>')
    a(f'<line x1="{M}" y1="{HEAD_H-14}" x2="{W-M}" y2="{HEAD_H-14}" stroke="rgba(45,49,66,0.12)" stroke-width="1"/>')

    # 步骤行
    y = HEAD_H
    for i, st in enumerate(steps, 1):
        cy = y + ROW_H // 2
        a(f'<rect x="{M}" y="{y}" width="{W-2*M}" height="{ROW_H}" rx="6" fill="#ffffff" stroke="rgba(45,49,66,0.18)" stroke-width="1"/>')
        a(f'<circle cx="{M+34}" cy="{cy}" r="15" fill="none" stroke="#4f5d75" stroke-width="1"/>')
        a(f'<text x="{M+34}" y="{cy+5}" text-anchor="middle" font-family="\'Geist Mono\',monospace" font-size="13" font-weight="500" fill="#4f5d75">{i}</text>')
        a(f'<text x="{M+64}" y="{cy-8}" font-family="\'Geist\',\'Noto Sans SC\',sans-serif" font-size="14" font-weight="600" fill="#2d3142">{esc(st["title"])}</text>')
        detail_max = 520
        for j, ln in enumerate(wrap(st.get("detail", ""), 12, detail_max)[:2]):
            a(f'<text x="{M+64}" y="{cy+14+j*18}" font-family="\'Geist\',\'Noto Sans SC\',sans-serif" font-size="12" fill="#5a6580">{esc(ln)}</text>')
        if i < len(steps):
            a(f'<line x1="{M+34}" y1="{y+ROW_H}" x2="{M+34}" y2="{y+ROW_H+ROW_GAP}" stroke="#4f5d75" stroke-width="1" marker-end="url(#ar)"/>')
        y += ROW_H + ROW_GAP

    # 主干（贴在对应步骤右侧）
    for t in trunks:
        idx = max(1, min(len(steps), int(t.get("at", 1))))
        cy = HEAD_H + (idx - 1) * (ROW_H + ROW_GAP) + ROW_H // 2
        bw, bh = 320, 62
        bx = W - M - bw
        a(f'<line x1="{M+64+detail_max}" y1="{cy}" x2="{bx}" y2="{cy}" stroke="#bf4520" stroke-width="1" stroke-dasharray="4,3"/>')
        a(f'<rect x="{bx}" y="{cy-bh//2}" width="{bw}" height="{bh}" rx="4" fill="rgba(191,69,32,0.07)" stroke="#bf4520" stroke-width="1"/>')
        a(f'<text x="{bx+10}" y="{cy-4}" font-family="\'Geist Mono\',monospace" font-size="10" font-weight="500" fill="#bf4520">{esc(t["id"])}</text>')
        for j, ln in enumerate(wrap(t["text"], 11, bw - 20)[:2]):
            a(f'<text x="{bx+10}" y="{cy+4+j*15}" font-family="\'Geist\',\'Noto Sans SC\',sans-serif" font-size="11" fill="#2d3142">{esc(ln)}</text>')

    # 底部：可暂跳 / 常见错误
    by = HEAD_H + body_h + BAND_GAP
    for k, (label, items, note) in enumerate([
        ("可以暂时跳过", d.get("skip", []), "第一遍不用死磕，后面会用到再回来"),
        ("最容易踩的坑", d.get("errors", []), "每条都写成：坑是什么 → 因为什么 → 正确做法"),
    ]):
        x = M + k * (col_w + 20)
        a(f'<rect x="{x}" y="{by}" width="{col_w}" height="{BAND_H}" rx="6" fill="#ffffff" stroke="rgba(45,49,66,0.14)" stroke-width="1"/>')
        a(f'<text x="{x+16}" y="{by+26}" font-family="\'Geist\',\'Noto Sans SC\',sans-serif" font-size="13" font-weight="600" fill="#2d3142">{label}</text>')
        a(f'<text x="{x+16}" y="{by+44}" font-family="\'Geist\',\'Noto Sans SC\',sans-serif" font-size="10" fill="#5a6580">{note}</text>')
        ly = by + 68
        for it in items:
            for j, ln in enumerate(wrap("· " + it, 11, col_w - 32)[:3]):
                a(f'<text x="{x+16}" y="{ly+j*15}" font-family="\'Geist\',\'Noto Sans SC\',sans-serif" font-size="11" fill="#2d3142">{esc(ln)}</text>')
            ly += 15 * min(3, len(wrap("· " + it, 11, col_w - 32))) + 6

    a("</svg></div></body></html>")
    return "\n".join(o), total_h


def export_png(html, png, scale):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  （没装 Playwright，跳过 PNG：pip install playwright && playwright install chromium）")
        return False
    url = "file:///" + os.path.abspath(html).replace("\\", "/")
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(device_scale_factor=scale, viewport={"width": 1120, "height": 900})
            pg.goto(url)
            pg.wait_for_timeout(500)
            pg.locator("svg").first.screenshot(path=png)
            b.close()
        print(f"  写了 {png}（{scale} 倍）")
        return True
    except Exception as e:
        print(f"  （PNG 导出失败：{e}；HTML 仍可用）")
        return False


def write_svg(html, html_path):
    """把内联 SVG 抽成独立 .svg；Obsidian 能直接嵌 SVG（没 Playwright 时的退路）。"""
    m = re.search(r"<svg\b.*?</svg>", html, re.S)
    if not m:
        print("  （没找到 <svg>，跳过 .svg）")
        return None
    p = os.path.splitext(html_path)[0] + ".svg"
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(m.group(0) + "\n")
    print(f"  写了 {p}（Obsidian 能嵌；没 Playwright 也能看导图）")
    return p


PLAIN_BAD = set("=≥≤Δħλθνψ∂∫∝≈±√²³^_")


def check_plain(d):
    """预习地图：不许出现公式/符号/没解释的术语。有就警告，提示重画。"""
    texts = [d.get("problem", "")]
    for s in d.get("steps", []):
        texts += [s.get("title", ""), s.get("detail", "")]
    texts += [t.get("text", "") for t in d.get("trunks", [])]
    texts += d.get("skip", []) + d.get("errors", [])
    bad = []
    for s in texts:
        hit = [c for c in s if c in PLAIN_BAD]
        if hit:
            bad.append((s[:40], "".join(sorted(set(hit)))))
    if bad:
        print("  ! 节前地图是给没学过的人看的：下面这些出现了公式/符号，请改成白话（公式留到正文）")
        for s, h in bad:
            print(f"      [{h}] {s}…")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="节前地图 → 图")
    ap.add_argument("--json", required=True)
    ap.add_argument("--out", required=True, help="输出 HTML 路径")
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("--no-png", action="store_true")
    args = ap.parse_args()

    d = json.load(open(args.json, encoding="utf-8"))
    check_plain(d)
    html, h = build(d)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    open(args.out, "w", encoding="utf-8", newline="\n").write(html)
    print(f"写了 {args.out}（高 {h}px）")
    write_svg(html, args.out)
    if not args.no_png:
        export_png(args.out, os.path.splitext(args.out)[0] + ".png", args.scale)


if __name__ == "__main__":
    main()
