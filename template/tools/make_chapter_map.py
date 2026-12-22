#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识点树 → 章末导图（单文件 HTML，可选 2 倍 PNG）。

输入是一份 JSON（格式见 examples/ch26_map.json）：

    {
      "title": "第 26 章 波粒二象性",
      "subtitle": "四节 29 个知识点",
      "slug": "ch26-map",
      "sections": [
        {"name": "26.1 黑体辐射与能量子", "pdf": "PDF 213-217",
         "leaves": ["基尔霍夫定律 e/a=c(λ,T)：黑体吸收最强，同温辐射也最强", "..."]},
        {"name": "26.2 光电效应", "pdf": "PDF 218-224",
         "groups": [
           {"name": "实验现象", "leaves": ["截止频率", "饱和光电流", "..."]},
           {"name": "为什么用波动说解释不了",
            "groups": [{"name": "能量连续", "leaves": ["..."]}]}
         ]}
      ]
    }

质量线（脚本不管，你自己守；详见 授课协议.md 第十节）：
  · 导图必须是**层级树**：根 → 节 → 类别 → 子类 → 叶子，该分层就继续分；
  · 同一父节点下不许把「类别」和「该类别的例子」并列压在同一层；
  · 叶子 = 一个可单独默写 / 考查的点；语言类做中英对照（中文在前），数学 / 物理等用教材译名；一条只写一个点；
  · 禁止只写到节名，禁止"本节主要内容"这种空话；不许用省略号省内容。

`sections[].leaves` 是平铺叶子；想分层就改用 `groups`：
  {"groups": [{"name": "类别名", "leaves": ["...", "..."]},
              {"name": "类别名", "groups": [{"name": "子类", "leaves": ["..."]}]}]}

用法：
    python make_chapter_map.py --json ch26.json --out "…/第26章 思维导图.html" --scale 2

`--scale 2` 时若装了 Playwright（pip install playwright && playwright install chromium）
会顺手导出同名 .png；没装会提示跳过，HTML 照样能用（浏览器打开 → 自己截图）。
"""

import argparse
import html
import json
import os
import re
import sys
import unicodedata

ROOT_W, ROOT_H = 200, 84
SEC_W, SEC_H = 204, 46
BUS1, BUS2 = 268, 520
BULLET_X, TEXT_X, TEXT_MAX = 548, 560, 356
LEAF_H, LEAF_GAP, BAND_GAP = 32, 8, 26
TOP, PAD_BOTTOM = 56, 40
VIEW_W = 972


def text_width(text, size):
    """粗估渲染宽度：全角 1em、半角 0.6em。"""
    total = 0.0
    for ch in text:
        wide = unicodedata.east_asian_width(ch) in ("W", "F", "A") and ord(ch) > 0x2000
        total += 1.0 if wide else 0.6
    return total * size


def esc(s):
    return html.escape(str(s), quote=False)


def count_leaves(node):
    if node.get("groups") is not None:
        return sum(count_leaves(g) for g in node["groups"])
    return len(node.get("leaves", []))


def section_rows(sec):
    """把一节摊成显示行 [('group'|'leaf', 文本, 深度)]；支持 groups 递归，兼容旧 leaves。"""
    out = []

    def walk(items, depth):
        for item in items or []:
            if isinstance(item, str):
                out.append(("leaf", item, depth))
            elif isinstance(item, dict):
                out.append(("group", str(item.get("name", "分组")), depth))
                if item.get("groups") is not None:
                    walk(item["groups"], depth + 1)
                elif item.get("leaves") is not None:
                    walk(item["leaves"], depth + 1)

    if sec.get("groups") is not None:
        walk(sec["groups"], 0)
    else:
        walk(sec.get("leaves", []), 0)
    return out


def build(data):
    sections = data["sections"]
    rows, sec_pos = [], []
    y = TOP
    for sec in sections:
        first = y
        for kind, text, depth in section_rows(sec):
            limit = TEXT_MAX - depth * 14
            if text_width(text, 12) > limit:
                print(f"  ! 文字可能溢出（{text_width(text, 12):.0f}px > {limit}）: {text}")
            rows.append({"kind": kind, "text": text, "depth": depth, "y": y + LEAF_H // 2})
            y += LEAF_H + LEAF_GAP
        last = y - LEAF_GAP
        sec_pos.append((sec, (first + last) // 2, first, last))
        y += BAND_GAP

    total_h = y + PAD_BOTTOM
    n_leaves = sum(1 for r in rows if r["kind"] == "leaf")
    root_cy = (sec_pos[0][1] + sec_pos[-1][1]) // 2

    title = data.get("title", "章末导图")
    subtitle = data.get("subtitle") or f"{len(sections)} 节 {n_leaves} 个知识点"
    slug = data.get("slug", "chapter-map")

    out = []
    a = out.append
    a("<!DOCTYPE html>")
    a('<html lang="zh-CN">')
    a("<head>")
    a('  <meta charset="UTF-8">')
    a('  <meta name="viewport" content="width=device-width, initial-scale=1.0">')
    a(f"  <title>{esc(title)} · 章末导图</title>")
    a('  <link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500;600&family=Noto+Serif&display=swap" rel="stylesheet">')
    a("  <style>")
    a("    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }")
    a("    :root { --paper:#f5f5f5; --ink:#2d3142; --muted:#4f5d75; --soft:#5a6580; --accent:#bf4520;")
    a("      --sans:'Geist','Noto Sans SC','PingFang SC','Microsoft YaHei',system-ui,sans-serif;")
    a("      --mono:'Geist Mono',ui-monospace,monospace; }")
    a("    body { font-family:var(--sans); background:var(--paper); color:var(--ink);")
    a("      min-height:100vh; display:flex; align-items:flex-start; justify-content:center; padding:3rem 2rem; }")
    a("    .frame { max-width:1200px; width:100%; }")
    a("    .diagram-container { width:100%; overflow-x:auto; }")
    a("    .eyebrow { font-family:var(--mono); font-size:0.66rem; font-weight:500; letter-spacing:0.18em;")
    a("      text-transform:uppercase; color:var(--muted); margin-bottom:0.5rem; }")
    a("    h1 { font-family:'Instrument Serif','Noto Serif SC',serif; font-size:clamp(1.5rem,2.4vw + 0.75rem,2rem);")
    a("      font-weight:400; letter-spacing:-0.02em; color:var(--ink); margin-bottom:0.4rem; }")
    a("    .sub { font-size:0.8rem; color:var(--muted); margin-bottom:1.5rem; }")
    a(f"    svg {{ width:100%; min-width:{VIEW_W}px; display:block; }}")
    a("    @media print { .diagram-container { overflow-x:visible; } svg { min-width:0; } }")
    a("  </style>")
    a("</head>")
    a("<body>")
    a('  <div class="frame">')
    a('    <p class="eyebrow">CHAPTER MAP</p>')
    a(f"    <h1>{esc(title)}</h1>")
    a(f'    <p class="sub">{esc(subtitle)}；讲的时候讲箭头（谁逼出了谁），不许念节点。</p>')
    a('    <div class="diagram-container">')
    a(f'      <svg viewBox="0 0 {VIEW_W} {total_h}" xmlns="http://www.w3.org/2000/svg" role="img"')
    a(f'           aria-labelledby="{slug}-title {slug}-desc">')
    a(f'        <title id="{slug}-title">{esc(title)} 章末导图</title>')
    a(f'        <desc id="{slug}-desc">根节点为{esc(title)}，{len(sections)} 个节展开到共 {n_leaves} 个知识点。</desc>')
    a('        <defs><marker id="arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">')
    a('          <polygon points="0 0, 8 3, 0 6" fill="#4f5d75"/></marker></defs>')
    a('        <rect width="100%" height="100%" fill="#f5f5f5"/>')

    # 连线（先画线，后画节点）
    a(f'        <line x1="{ROOT_W + 40}" y1="{root_cy}" x2="{BUS1}" y2="{root_cy}" stroke="#4f5d75" stroke-width="1"/>')
    a(f'        <line x1="{BUS1}" y1="{sec_pos[0][1]}" x2="{BUS1}" y2="{sec_pos[-1][1]}" stroke="#4f5d75" stroke-width="1"/>')
    for sec, cy, first, last in sec_pos:
        a(f'        <line x1="{BUS1}" y1="{cy}" x2="292" y2="{cy}" stroke="#4f5d75" stroke-width="1" marker-end="url(#arrow)"/>')
        a(f'        <line x1="{292 + SEC_W}" y1="{cy}" x2="{BUS2}" y2="{cy}" stroke="#4f5d75" stroke-width="1"/>')
        a(f'        <line x1="{BUS2}" y1="{first}" x2="{BUS2}" y2="{last}" stroke="#4f5d75" stroke-width="1"/>')
        for r in rows:
            if first <= r["y"] <= last and r["kind"] == "leaf":
                bx = BULLET_X + r["depth"] * 14
                a(f'        <line x1="{BUS2}" y1="{r["y"]}" x2="{bx}" y2="{r["y"]}" stroke="#4f5d75" stroke-width="1"/>')

    # 叶子与分组标题
    for r in rows:
        if r["kind"] == "leaf":
            bx = BULLET_X + r["depth"] * 14
            tx = TEXT_X + r["depth"] * 14
            a(f'        <circle cx="{bx}" cy="{r["y"]}" r="2" fill="#4f5d75"/>')
            a(f'        <text x="{tx}" y="{r["y"] + 4}" font-family="\'Geist\', \'Noto Sans SC\', sans-serif"')
            a(f'              font-size="12" font-weight="400" fill="#2d3142">{esc(r["text"])}</text>')
        else:
            gx = BULLET_X + r["depth"] * 14
            a(f'        <text x="{gx}" y="{r["y"] + 4}" font-family="\'Geist\', \'Noto Sans SC\', sans-serif"')
            a(f'              font-size="12" font-weight="600" fill="#4f5d75">{esc(r["text"])}</text>')

    # 节
    for sec, cy, first, last in sec_pos:
        a(f'        <rect x="292" y="{cy - SEC_H // 2}" width="{SEC_W}" height="{SEC_H}" rx="6" fill="#ffffff" stroke="#2d3142" stroke-width="1"/>')
        a(f'        <text x="304" y="{cy - 1}" font-family="\'Geist\', \'Noto Sans SC\', sans-serif" font-size="12" font-weight="600" fill="#2d3142">{esc(sec["name"])}</text>')
        a(f'        <text x="304" y="{cy + 15}" font-family="\'Geist Mono\', monospace" font-size="9" fill="#5a6580">{esc(sec.get("pdf", ""))}</text>')

    # 根（唯一强调色）
    a(f'        <rect x="40" y="{root_cy - ROOT_H // 2}" width="{ROOT_W}" height="{ROOT_H}" rx="6" fill="rgba(191,69,32,0.08)" stroke="#bf4520" stroke-width="1.2"/>')
    a(f'        <text x="56" y="{root_cy + 2}" font-family="\'Geist\', \'Noto Sans SC\', sans-serif" font-size="13" font-weight="600" fill="#2d3142">{esc(title)}</text>')
    a(f'        <text x="56" y="{root_cy + 24}" font-family="\'Geist\', \'Noto Sans SC\', sans-serif" font-size="12" font-weight="500" fill="#5a6580">{n_leaves} 个知识点</text>')

    a("      </svg>")
    a("    </div>")
    a("  </div>")
    a("</body>")
    a("</html>")
    return "\n".join(out) + "\n", total_h


def export_png(html_path, png_path, scale):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  （没装 Playwright，跳过 PNG。要 2 倍 PNG：pip install playwright && playwright install chromium）")
        return False
    url = "file:///" + os.path.abspath(html_path).replace("\\", "/")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(device_scale_factor=scale, viewport={"width": 1100, "height": 900})
            page.goto(url)
            page.wait_for_timeout(600)
            page.locator("svg").first.screenshot(path=png_path)
            browser.close()
        print(f"  写了 {png_path}（{scale} 倍）")
        return True
    except Exception as e:  # 浏览器没装等情况
        print(f"  （PNG 导出失败：{e}；HTML 照样可用）")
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


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="知识点 JSON → 章末导图 HTML(+PNG)")
    ap.add_argument("--json", required=True, help="知识点树 JSON")
    ap.add_argument("--out", required=True, help="输出 HTML 路径")
    ap.add_argument("--scale", type=float, default=2.0, help="PNG 倍数（默认 2，Obsidian 嵌图用）")
    ap.add_argument("--no-png", action="store_true", help="只出 HTML")
    args = ap.parse_args()

    with open(args.json, encoding="utf-8") as f:
        data = json.load(f)

    html, height = build(data)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"写了 {args.out}（高 {height}px，{sum(count_leaves(s) for s in data['sections'])} 个知识点）")
    write_svg(html, args.out)

    if not args.no_png:
        png = os.path.splitext(args.out)[0] + ".png"
        export_png(args.out, png, args.scale)


if __name__ == "__main__":
    main()
