#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按比例框从扫描页里裁出一张图（书上的插图、曲线、装置图、谱线、表格）。

为什么要有它：讲到"图 26.1.3"时，学生不该再翻书——直接把那张图贴进对话。
--box 用**百分比**（左,上,右,下），先切整页看一眼、估个框，裁完再看一眼，不对就调。

    python pdfcrop.py --pdf 书.pdf --page 215 --box 54,66,97,87 --out 图/图26.1.3.png --scale 2 --trim
    python pdfcrop.py --book <书-id> --page 215 --box 54,66,97,87 --out x.png --scale 3

内嵌 JPEG 的扫描件零依赖；CCITT 传真位图需要 `pip install pypdf pillow`。
"""

import argparse
import io
import json
import mmap
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import pdfpages as lite  # 同目录的页导出器：复用它的两条取图路线


def _need():
    sys.exit("这本 PDF 的页图不是 JPEG，需要两个包：\n    pip install pypdf pillow\n装好再跑一次。")


def load_page(pdf, page):
    from PIL import Image

    jpegs = lite.scan_jpegs(pdf)
    total = lite.pdf_page_count(pdf)
    if jpegs and (total is None or len(jpegs) == total):
        if not (1 <= page <= len(jpegs)):
            sys.exit(f"页码超范围：全书 {len(jpegs)} 页")
        with open(pdf, "rb") as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                w, h, start, length = jpegs[page - 1]
                if length is None:
                    end = mm.find(b"\xff\xd9", start)
                    data = mm[start:end + 2] if end != -1 else mm[start:]
                else:
                    data = mm[start:start + length]
        return Image.open(io.BytesIO(data)).convert("L")

    try:
        from pypdf import PdfReader
        from pypdf.generic import IndirectObject
    except ImportError:
        _need()
    reader = PdfReader(pdf)
    if not (1 <= page <= len(reader.pages)):
        sys.exit(f"页码超范围：全书 {len(reader.pages)} 页")
    xo = (reader.pages[page - 1].get("/Resources") or {}).get("/XObject") or {}
    best = None
    for ref in xo.values():
        o = ref.get_object() if isinstance(ref, IndirectObject) else ref
        if o.get("/Subtype") != "/Image":
            continue
        if best is None or int(o["/Width"]) * int(o["/Height"]) > int(best["/Width"]) * int(best["/Height"]):
            best = o
    if best is None:
        sys.exit(f"第 {page} 页没有页图，可能不是扫描件")
    return Image.open(io.BytesIO(best.get_data())).convert("L")


def parse_box(s):
    v = [float(x) for x in s.replace("，", ",").replace("；", ",").split(",")]
    if len(v) != 4:
        sys.exit(f"--box 要四个数（左,上,右,下），收到 {len(v)} 个")
    l, t, r, b = v
    if not (0 <= l < r <= 100 and 0 <= t < b <= 100):
        sys.exit(f"--box 不合法（0≤左<右≤100、0≤上<下≤100）：{v}")
    return l, t, r, b


def trim_white(img, pad=8):
    from PIL import Image, ImageChops
    bg = Image.new("L", img.size, 255)
    box = ImageChops.difference(img, bg).getbbox()
    if not box:
        return img
    l, t, r, b = box
    return img.crop((max(0, l - pad), max(0, t - pad), min(img.width, r + pad), min(img.height, b + pad)))


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="按百分比框从扫描页裁图")
    ap.add_argument("--pdf", help="PDF 文件路径")
    ap.add_argument("--book", help="books.json 里的书 id（代替 --pdf）")
    ap.add_argument("--page", type=int, required=True, help="PDF 页号（从 1 开始，不是书上印的页码）")
    ap.add_argument("--box", required=True, help="左,上,右,下（页面百分比 0–100）")
    ap.add_argument("--out", required=True, help="输出 PNG 路径")
    ap.add_argument("--scale", type=float, default=2.0, help="放大倍数（默认 2）")
    ap.add_argument("--trim", action="store_true", help="削掉四周白边")
    args = ap.parse_args()

    try:
        from PIL import Image  # noqa: F401
    except ImportError:
        _need()

    pdf = lite.resolve_pdf(args)
    if not os.path.exists(pdf):
        sys.exit(f"找不到文件：{pdf}")
    img = load_page(pdf, args.page)
    W, H = img.size
    l, t, r, b = parse_box(args.box)
    px = (round(W * l / 100), round(H * t / 100), round(W * r / 100), round(H * b / 100))
    crop = img.crop(px)
    if args.trim:
        crop = trim_white(crop)
    if args.scale and args.scale != 1:
        from PIL import Image as I
        crop = crop.resize((round(crop.width * args.scale), round(crop.height * args.scale)), I.LANCZOS)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    crop.save(args.out)
    print(f"整页 {W}x{H}；--box {args.box} → 像素 {px}；输出 {crop.width}x{crop.height} -> {args.out}")
    print("**打开这张图确认一下**：框偏了（切到正文/漏坐标轴）就调 --box 重裁。")


if __name__ == "__main__":
    main()
