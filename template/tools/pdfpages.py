#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用教材页导出器：把 PDF 的指定页范围导成图片，或抽文字层。

两条路自动选：
  · 内嵌 JPEG 的扫描件（多数学校教材）——纯字节切，**零依赖**，原图取出不重编码；
  · CCITT 传真位图 / TIFF（很多中文旧书的扫描）——需要 `pip install pypdf pillow`，转成灰度 PNG。

用法
----
    python pdfpages.py --info --pdf 书.pdf
    python pdfpages.py --pdf 书.pdf --range 227-231 --out pages/7.1
    python pdfpages.py --pdf 书.pdf --range 227-231 --out pages/7.1 --scale 2
    python pdfpages.py --book <书-id> --range 3-8 --out pages/1.1
    python pdfpages.py --book <书-id> --text --range 1-12 --out pages/1.1.txt

`--book <书-id>` 从工作区根的 books.json 查 PDF 路径（不用每次写长路径）。
`--text` 抽文字层（带文字层的 PDF 用这个，比切图快）。

页码一律用 **PDF 页号（从 1 开始）**，不是书上印的页码。
    · 书上页码与 PDF 页码通常差 7–14 页，先在 --info 里确认；
    · 页号在页眉左右交替出现，只看一侧会误判；
    · **多分册拼接的 PDF，偏移可能在拼接处断掉**，分界两侧各抽一页核对。
"""

import argparse
import io
import json
import mmap
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
_LIBS = os.path.join(HERE, "libs")
if os.path.isdir(_LIBS) and _LIBS not in sys.path:
    sys.path.insert(0, _LIBS)  # 模板自带 pypdf / Pillow；系统里 pip 装过也能用

IMG_TAG = re.compile(rb"/Subtype\s*/Image")
NUM = re.compile(rb"/(Width|Height)\s+(\d+)")
LEN_TOK = re.compile(rb"/Length\s+(\d+)(?:\s+(\d+)\s+R)?")


# ---------------------------------------------------------------- 依赖探测
def _try_pypdf():
    try:
        from pypdf import PdfReader  # noqa
        return True
    except ImportError:
        return False


def pdf_page_count(path):
    """PDF 总页数；没装 pypdf 就返回 None（此时只能靠启发式判断）。"""
    if not _try_pypdf():
        return None
    from pypdf import PdfReader
    try:
        return len(PdfReader(path).pages)
    except Exception:
        return None


def text_layer_stats(path):
    """采样看这份 PDF 有没有文字层。返回 (有文字的采样页数, 采样页数) 或 None。"""
    if not _try_pypdf():
        return None
    from pypdf import PdfReader
    try:
        reader = PdfReader(path)
        total = len(reader.pages)
        if total <= 6:
            idx = list(range(total))
        else:
            idx = sorted(set([0, 1, 2, total // 2, total - 2, total - 1]))
        hits = 0
        for i in idx:
            try:
                t = (reader.pages[i].extract_text() or "").strip()
            except Exception:
                t = ""
            if len(t) >= 80:
                hits += 1
        return hits, len(idx)
    except Exception:
        return None


def _need_libs():
    sys.exit(
        "这本 PDF 的页图不是 JPEG（多半是 CCITT 传真位图），需要两个包：\n"
        "    pip install pypdf pillow\n"
        "装好再跑一次。若只想看页数，可以先用 --info。"
    )


# ---------------------------------------------------------------- JPEG 路线
def _object_table(mm):
    """/Length N 0 R 的间接值：单次扫描建表，避免 O(n²)。"""
    table = {}
    for m in re.finditer(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\s*(\d+)", mm):
        table[(int(m.group(1)), int(m.group(2)))] = int(m.group(3))
    return table


def scan_jpegs(path, min_width=1000):
    """返回 [(w, h, start, length)]，按文件内出现顺序 = 页序。"""
    found = []
    with open(path, "rb") as f:
        size = os.fstat(f.fileno()).st_size
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            raw, pending = [], set()
            for m in IMG_TAG.finditer(mm):
                ls = mm.rfind(b"<<", max(0, m.start() - 600), m.start())
                if ls < 0:
                    continue
                rs = mm.find(b">>", m.end(), m.end() + 900)
                if rs < 0:
                    continue
                d = mm[ls:rs]
                nums = {k.decode(): int(v) for k, v in NUM.findall(d)}
                if not {"Width", "Height"} <= nums.keys():
                    continue
                if nums["Width"] < min_width:
                    continue
                sp = mm.find(b"stream", rs, rs + 20)
                if sp < 0:
                    continue
                start = sp + len(b"stream")
                if mm[start:start + 2] == b"\r\n":
                    start += 2
                elif mm[start:start + 1] in (b"\n", b"\r"):
                    start += 1
                if mm[start:start + 2] != b"\xff\xd8":      # 不是 JPEG 就跳过
                    continue
                lt = LEN_TOK.search(d)
                length, ref = None, None
                if lt and lt.group(2) is None:
                    length = int(lt.group(1))
                elif lt:
                    ref = (int(lt.group(1)), int(lt.group(2)))
                    pending.add(ref)
                raw.append((nums["Width"], nums["Height"], start, length, ref))

            table = _object_table(mm) if pending else {}
            for w, h, start, length, ref in raw:
                if length is None and ref is not None:
                    length = table.get(ref)
                if length is not None:
                    end = start + length
                    if end > size or mm[end - 2:end] != b"\xff\xd9":
                        length = None
                found.append((w, h, start, length))
    return found


def extract_jpegs(path, pages, out_dir, prefix="p", imgs=None):
    imgs = imgs if imgs is not None else scan_jpegs(path)
    if not imgs:
        return None
    os.makedirs(out_dir, exist_ok=True)
    written = []
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        for p in pages:
            if p < 1 or p > len(imgs):
                print(f"  ! 跳过 {p}（全书 {len(imgs)} 页）")
                continue
            w, h, start, length = imgs[p - 1]
            if length is None:
                end = mm.find(b"\xff\xd9", start)
                data = mm[start:end + 2] if end != -1 else mm[start:]
            else:
                data = mm[start:start + length]
            dst = os.path.join(out_dir, f"{prefix}{p:04d}.jpg")
            with open(dst, "wb") as o:
                o.write(data)
            written.append(dst)
            print(f"  第 {p:>4} 页 -> {dst}  ({w}x{h}, {len(data)//1024}KB)")
    return written


# ------------------------------------------------- CCITT / 其它位图路线
def extract_bitmap(path, pages, out_dir, prefix="p", scale=1.0):
    if not _try_pypdf():
        _need_libs()
    try:
        from pypdf import PdfReader
        from pypdf.generic import IndirectObject
        from PIL import Image
    except ImportError:
        _need_libs()

    reader = PdfReader(path)
    total = len(reader.pages)
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for p in pages:
        if p < 1 or p > total:
            print(f"  ! 跳过 {p}（全书 {total} 页）")
            continue
        page = reader.pages[p - 1]
        xo = (page.get("/Resources") or {}).get("/XObject") or {}
        best = None
        for ref in xo.values():
            o = ref.get_object() if isinstance(ref, IndirectObject) else ref
            if o.get("/Subtype") != "/Image":
                continue
            w, h = int(o["/Width"]), int(o["/Height"])
            if best is None or w * h > int(best["/Width"]) * int(best["/Height"]):
                best = o
        if best is None:
            print(f"  ! 第 {p} 页没有页图，跳过")
            continue
        img = Image.open(io.BytesIO(best.get_data())).convert("L")
        if scale and scale != 1:
            img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
        dst = os.path.join(out_dir, f"{prefix}{p:04d}.png")
        img.save(dst)
        written.append(dst)
        print(f"  第 {p:>4} 页 -> {dst}  ({img.width}x{img.height}, {os.path.getsize(dst)//1024}KB)")
    return written


# ---------------------------------------------------------------- info
def show_info(path, min_width):
    total = pdf_page_count(path)
    print(f"文件：{path}")
    print(f"大小：{os.path.getsize(path)/1024/1024:.1f} MB")
    if total is not None:
        print(f"页数：{total}")
    tstats = text_layer_stats(path)
    if tstats is not None:
        print(f"文字层：抽样 {tstats[0]}/{tstats[1]} 页有文字" + ("（可用 --text 抽取）" if tstats[0] else "（扫描件，走切图）"))
    imgs = scan_jpegs(path, min_width)
    if imgs and (total is None or len(imgs) == total):
        print(f"内嵌页图：{len(imgs)} 张 JPEG（零依赖即可切）")
        sizes = {}
        for w, h, _, _ in imgs:
            sizes[(w, h)] = sizes.get((w, h), 0) + 1
        print(f"尺寸分布：{dict(sorted(sizes.items(), key=lambda kv: -kv[1])[:3])}")
        if _try_pypdf():
            try:
                from pypdf import PdfReader
                box = PdfReader(path).pages[0].mediabox
                dpi = imgs[0][0] / (float(box.width) / 72.0)
                print(f"≈{dpi:.0f} dpi（<150 偏糊，切图加 --scale 2）")
            except Exception:
                pass
        return
    if not _try_pypdf():
        _need_libs()
    from pypdf import PdfReader
    from pypdf.generic import IndirectObject
    reader = PdfReader(path)
    page = reader.pages[0]
    xo = (page.get("/Resources") or {}).get("/XObject") or {}
    filters, dims = set(), []
    for ref in xo.values():
        o = ref.get_object() if isinstance(ref, IndirectObject) else ref
        if o.get("/Subtype") == "/Image":
            filters.add(str(o.get("/Filter")))
            dims.append((int(o["/Width"]), int(o["/Height"])))
    if imgs:
        print(f"注意：只扫到 {len(imgs)} 张 JPEG，但全书 {len(reader.pages)} 页——不是纯 JPEG 扫描")
    print(f"第 1 页图像编码：{filters or '无'}   尺寸：{dims[:3]}")
    print("→ 走位图路线（需要 pypdf + pillow；CCITT 会自动转 PNG）")


def parse_range(s, total=None):
    out = []
    for piece in s.split(","):
        piece = piece.strip()
        if not piece:
            continue
        if "-" in piece:
            a, b = piece.split("-", 1)
            a = int(a)
            b = int(b) if b.strip() else (total or a)
            out.extend(range(a, b + 1))
        else:
            out.append(int(piece))
    return out


def load_books():
    p = os.path.join(ROOT, "books.json")
    if not os.path.exists(p):
        return []
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f).get("books", [])
    except Exception:
        return []


def resolve_pdf(args):
    if getattr(args, "pdf", None):
        return args.pdf
    if getattr(args, "book", None):
        for b in load_books():
            if b.get("id") == args.book:
                return os.path.join(ROOT, b["file"])
        sys.exit(f"books.json 里没有 id = {args.book} 的书。先 `python tools/books.py list` 看看。")
    sys.exit("要给 --pdf <PDF 路径>，或用 --book <书-id>（books.json 里登记过的）。")


def extract_text_pages(path, pages, out_file=None):
    """抽文字层。输出的每个块前面带「## PDF 第 N 页」。"""
    if not _try_pypdf():
        sys.exit("抽文字层需要 pypdf。先在仓库目录里：pip install -r requirements.txt")
    from pypdf import PdfReader
    reader = PdfReader(path)
    total = len(reader.pages)
    chunks = []
    empty = 0
    for p in pages:
        if p < 1 or p > total:
            print(f"  ! 跳过 {p}（全书 {total} 页）")
            continue
        try:
            t = (reader.pages[p - 1].extract_text() or "").strip()
        except Exception:
            t = ""
        if t:
            chunks.append(f"## PDF 第 {p} 页\n\n{t}")
        else:
            empty += 1
    text = "\n\n".join(chunks) + "\n"
    if out_file:
        if not out_file.lower().endswith(".txt"):
            out_file += ".txt"
        os.makedirs(os.path.dirname(os.path.abspath(out_file)), exist_ok=True)
        with open(out_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"写出 {len(chunks)} 页文字（{empty} 页没有文字层）-> {out_file}")
    else:
        print(text)
    if empty and not chunks:
        print("这些页没有抽到文字：多半是扫描件，请去掉 --text 走切图路线。")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="教材 PDF 按页导出：切图（JPEG 零依赖 / CCITT 需 pypdf+pillow）或 --text 抽文字层")
    ap.add_argument("--pdf", help="PDF 文件路径")
    ap.add_argument("--book", help="books.json 里的书 id（代替 --pdf）")
    ap.add_argument("--range", dest="rng", help="PDF 页号，例 227-231 或 227,230")
    ap.add_argument("--out", default=None, help="切图：输出目录（默认 pages）；--text：.txt 文件路径（不写就打印到屏幕）")
    ap.add_argument("--text", action="store_true", help="抽文字层而不是切图（带文字层的 PDF 用）")
    ap.add_argument("--scale", type=float, default=1.0, help="位图路线放大倍数（糊的扫描件用 2）")
    ap.add_argument("--min-width", type=int, default=1000, help="小于此宽度的图忽略（滤缩略图）")
    ap.add_argument("--prefix", default="p", help="文件名前缀")
    ap.add_argument("--info", action="store_true", help="只报告，不切图")
    args = ap.parse_args()

    pdf = resolve_pdf(args)
    if not os.path.exists(pdf):
        sys.exit(f"找不到文件：{pdf}")

    if args.info or not args.rng:
        show_info(pdf, args.min_width)
        if not args.rng:
            return

    pages = parse_range(args.rng)
    if args.text:
        extract_text_pages(pdf, pages, args.out)
        return

    out = args.out or "pages"
    total = pdf_page_count(pdf)
    jpegs = scan_jpegs(pdf, args.min_width)
    use_jpeg = bool(jpegs) and (total is None or len(jpegs) == total)
    if total is None and jpegs:
        print("  ! 没装 pypdf，无法核对页数：先按【页图数=页数】假设走 JPEG 路线；页数对不上就 pip install pypdf pillow")
    print(f"要切 {len(pages)} 页 -> {out}")
    if use_jpeg:
        written = extract_jpegs(pdf, pages, out, args.prefix, jpegs)
    else:
        if total is None:
            _need_libs()
        if jpegs:
            print(f"  页图 {len(jpegs)} 张 ≠ 全书 {total} 页：不是纯 JPEG 扫描，走位图路线")
        written = extract_bitmap(pdf, pages, out, args.prefix, args.scale)
    print(f"\n共写出 {len(written)} 页。**先打开第一页确认是不是你以为的那一页**，再拿去讲课。")


if __name__ == "__main__":
    main()
