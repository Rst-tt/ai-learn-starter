#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""书目管理：把一份 PDF 登记成「能讲的书」。

    python tools/books.py add "<PDF>" --subject 微积分 --title "微积分小讲义" [--id demo]
    python tools/books.py list
    python tools/books.py info <id>
    python tools/books.py path <id>
    python tools/books.py pending        # 找工作区里还没登记的 PDF
    python tools/books.py ready <id>     # 书卡写完后标记就绪

add 会：复制 PDF 到 books/<科目>/<id>.pdf、写 books.json、建科目笔记库骨架、生成书卡占位。
真正读目录、写章节页码，是加书流程里 AI 要做的事（见 加书指南.md）。
"""

import argparse
import datetime
import json
import os
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REGISTRY = ROOT / "books.json"
LIBS = HERE / "libs"
if LIBS.is_dir() and str(LIBS) not in sys.path:
    sys.path.insert(0, str(LIBS))  # 模板自带 pypdf / Pillow，装了系统包也兼容

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ------------------------------------------------------------------ registry
def load_registry():
    if REGISTRY.exists():
        try:
            return json.loads(REGISTRY.read_text(encoding="utf-8"))
        except Exception as exc:
            sys.exit(f"books.json 读不了：{exc}\n请先修好这个文件（或从备份恢复）。")
    return {"version": 1, "books": []}


def save_registry(reg):
    REGISTRY.write_text(
        json.dumps(reg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        newline="\n",
    )


def find_book(reg, book_id):
    for b in reg["books"]:
        if b["id"] == book_id:
            return b
    sys.exit(f"没有这本书：{book_id}（用 `python tools/books.py list` 看有哪些）")


def slugify(text, maxlen=40):
    s = (text or "").strip().lower()
    s = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", s, flags=re.UNICODE)
    s = re.sub(r"-+", "-", s).strip("-_")
    return s[:maxlen] or "book"


def unique_id(reg, base):
    ids = {b["id"] for b in reg["books"]}
    if base not in ids:
        return base
    n = 2
    while f"{base}-{n}" in ids:
        n += 1
    return f"{base}-{n}"


# ------------------------------------------------------------------ pdf info
def pdf_info(path):
    """返回 {pages, mode, text_pages, text_chars, jpeg_pages}; 缺依赖时 sys.exit。"""
    try:
        from pypdf import PdfReader
    except ImportError:
        sys.exit(
            "缺少依赖 pypdf / pillow。在仓库目录里跑一次：\n"
            "    pip install -r requirements.txt\n"
            "（本命令在装好后再跑一次。）"
        )
    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        sys.exit(f"这份 PDF 打不开：{exc}")
    pages = len(reader.pages)
    # 采样看有没有文字层（不逐页抽整本，省时间）
    if pages <= 6:
        idx = list(range(pages))
    else:
        idx = sorted(set([0, 1, 2, pages // 2, pages - 2, pages - 1]))
    text_pages = 0
    text_chars = 0
    for i in idx:
        if 0 <= i < pages:
            try:
                t = (reader.pages[i].extract_text() or "").strip()
            except Exception:
                t = ""
            text_chars += len(t)
            if len(t) >= 80:
                text_pages += 1
    ratio = text_pages / len(idx) if idx else 0.0

    jpeg_pages = 0
    try:
        sys.path.insert(0, str(HERE))
        import pdfpages  # noqa: E402
        jpeg_pages = len(pdfpages.scan_jpegs(str(path)))
    except Exception:
        pass

    if ratio >= 0.5:
        mode = "text"
    elif jpeg_pages >= pages and pages > 0:
        mode = "scan-jpeg"
    elif jpeg_pages > 0:
        mode = "mixed"
    else:
        mode = "scan-bitmap"
    return {
        "pages": pages,
        "mode": mode,
        "text_pages_sampled": text_pages,
        "text_chars_sampled": text_chars,
        "jpeg_pages": jpeg_pages,
    }


# ------------------------------------------------------------------ subject / card
def ensure_subject(subject):
    """建 笔记库/<科目>/ 骨架（已存在的不动）。返回 (vault_dir, created)。"""
    vault = ROOT / "笔记库" / subject
    created = not vault.exists()
    tpl_dir = ROOT / "assets" / "科目模板"
    home_tpl = (tpl_dir / "00 首页.md").read_text(encoding="utf-8")
    q_tpl = (tpl_dir / "99 问题清单.md").read_text(encoding="utf-8")
    for name, text in (("00 首页.md", home_tpl), ("99 问题清单.md", q_tpl)):
        p = vault / name
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text.replace("{{SUBJECT}}", subject), encoding="utf-8", newline="\n")
    # 模板文件也带一份进库
    for name in ("节笔记模板.md", "导图卡片模板.md"):
        src = ROOT / "assets" / name
        dst = vault / "模板" / name
        if src.exists() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    return vault, created


CARD_TEMPLATE = """---
type: 书卡
book_id: {book_id}
subject: {subject}
title: {title}
pages: {pages}
mode: {mode}
status: toc_pending
---

# 《{title}》书卡

- 文件：`{rel_pdf}`
- 总页数：{pages}；读法：{mode_zh}
- **页码口径：一律用 PDF 页号（第 1 页 = 1）。**
- 换算：PDF 页 = 印刷页 + <待核对的偏移>（切一页核对后再填）
- 已核实锚点：<待填：PDF 第 n 页 = 印刷第 m 页 = 第 1 章开头>

## 目录（PDF 页）

| 章 | 节 | 标题 | PDF 起 | PDF 止 |
|---|---|---|---|---|
| <待填> | | | | |

## 备注

- 由 `tools/books.py add` 生成的书卡占位；按 `加书指南.md` 填完后运行 `python tools/books.py ready {book_id}`。
"""

MODE_ZH = {
    "text": "文字层（用 `--text` 抽文字）",
    "scan-jpeg": "扫描图·内嵌 JPEG（切页零依赖，含 pypdf 校验）",
    "scan-bitmap": "扫描图·位图/CCITT（需 pypdf + pillow）",
    "mixed": "文字 + 扫描混合（按需要选 --text 或切图）",
}


def write_card_stub(subject, book_id, title, pages, mode, rel_pdf):
    card_dir = ROOT / "书籍" / subject
    card_dir.mkdir(parents=True, exist_ok=True)
    card = card_dir / f"{book_id}.md"
    if not card.exists():
        card.write_text(
            CARD_TEMPLATE.format(
                book_id=book_id, subject=subject, title=title, pages=pages,
                mode=mode, rel_pdf=rel_pdf, mode_zh=MODE_ZH.get(mode, mode),
            ),
            encoding="utf-8", newline="\n",
        )
    return card


# ------------------------------------------------------------------ commands
def cmd_add(args):
    src = Path(args.pdf).expanduser().resolve()
    if not src.is_file():
        sys.exit(f"找不到 PDF：{src}")
    if src.suffix.lower() != ".pdf":
        sys.exit(f"不是 PDF 文件：{src}")

    subject = args.subject.strip()
    if not subject:
        sys.exit("必须给 --subject（科目名），例如 --subject 微积分")
    title = (args.title or src.stem).strip()
    if any(ch in subject for ch in '\\/:*?"<>|'):
        sys.exit("科目名里不能有 \\ / : * ? \" < > | 这些字符。")
    reg = load_registry()
    same = [b for b in reg["books"] if (ROOT / b["file"]).resolve() == src]
    if same:
        sys.exit(f"这份 PDF 已经登记过了：id = {same[0]['id']}（用 `info {same[0]['id']}` 看详情）")

    info = pdf_info(src)
    base = slugify(args.id or title)
    book_id = unique_id(reg, base)
    subj_dir = ROOT / "books" / subject
    subj_dir.mkdir(parents=True, exist_ok=True)
    dst = subj_dir / f"{book_id}.pdf"
    if src != dst.resolve():
        shutil.copyfile(src, dst)
    rel_pdf = dst.relative_to(ROOT).as_posix()
    record = {
        "id": book_id,
        "title": title,
        "subject": subject,
        "file": rel_pdf,
        "pages": info["pages"],
        "mode": info["mode"],
        "jpeg_pages": info["jpeg_pages"],
        "status": "toc_pending",
        "added": datetime.date.today().isoformat(),
    }
    reg["books"].append(record)
    save_registry(reg)
    vault, created = ensure_subject(subject)
    card = write_card_stub(subject, book_id, title, info["pages"], info["mode"], rel_pdf)

    print(f"已登记：《{title}》  id = {book_id}")
    print(f"  PDF：{rel_pdf}（{info['pages']} 页，{os.path.getsize(dst)/1024/1024:.1f} MB）")
    print(f"  读法：{MODE_ZH.get(info['mode'], info['mode'])}")
    print(f"  科目库：{vault.relative_to(ROOT)}" + ("（新建）" if created else "（已有，未改）"))
    print(f"  书卡：{card.relative_to(ROOT)}（现在是占位，下一步要填）")
    print()
    print("下一步（按 加书指南.md）：")
    print(f"  1) 读目录：python tools/pdfpages.py --book {book_id} --info")
    print("     文字层 → --text；扫描件 → 切前 12 页看图")
    print(f"  2) 填书卡 {card.relative_to(ROOT)}")
    print(f"  3) 填 笔记库/{subject}/00 首页.md 的目录")
    print(f"  4) 核对后：python tools/books.py ready {book_id}")


def cmd_list(args):
    reg = load_registry()
    books = reg["books"]
    if not books:
        print("还没有书。先：python tools/books.py add \"<PDF>\" --subject <科目>")
        return
    print(f"{'id':<24} {'科目':<10} {'页数':>5}  {'读法':<10} {'状态':<12} 书名")
    for b in books:
        print(f"{b['id']:<24} {b['subject']:<10} {b.get('pages',''):>5}  {b.get('mode',''):<10} {b.get('status',''):<12} {b['title']}")


def cmd_info(args):
    reg = load_registry()
    b = find_book(reg, args.id)
    data = dict(b)
    data["pdf_abspath"] = str((ROOT / b["file"]).resolve())
    card = ROOT / "书籍" / b["subject"] / f"{b['id']}.md"
    data["book_card"] = str(card)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_path(args):
    reg = load_registry()
    b = find_book(reg, args.id)
    print(str((ROOT / b["file"]).resolve()))


def cmd_pending(args):
    reg = load_registry()
    known = {(ROOT / b["file"]).resolve() for b in reg["books"]}
    found = []
    skip_dirs = {".git", "pages", "__pycache__", "node_modules", ".venv", "笔记库"}
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs and not d.startswith(".")]
        for fn in filenames:
            if fn.lower().endswith(".pdf"):
                p = Path(dirpath) / fn
                if p.resolve() not in known:
                    found.append(str(p.relative_to(ROOT)))
    if not found:
        print("没有待登记的 PDF。把书放进 books/ 再说「加书」。")
        return
    print("还没登记的 PDF：")
    for p in found:
        print("  " + p)


def cmd_ready(args):
    reg = load_registry()
    b = find_book(reg, args.id)
    card = ROOT / "书籍" / b["subject"] / f"{b['id']}.md"
    if not card.exists():
        sys.exit(f"找不到书卡：{card}")
    text = card.read_text(encoding="utf-8")
    if "<待填>" in text or "待核对的偏移" in text:
        sys.exit("书卡里还有占位符没填完。先按 加书指南.md 填完再 ready。")
    b["status"] = "ready"
    save_registry(reg)
    print(f"《{b['title']}》已就绪。可以开始讲了。")


def main():
    ap = argparse.ArgumentParser(description="书目管理（books.json + 书卡 + 科目库骨架）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("add", help="登记一份 PDF 并建书卡占位")
    p.add_argument("pdf")
    p.add_argument("--subject", required=True, help="科目名，例 微积分")
    p.add_argument("--title", help="书名（不写用文件名）")
    p.add_argument("--id", help="书 id（不写按书名生成）")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("list", help="列出已登记的书")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("info", help="看某本书的记录")
    p.add_argument("id")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("path", help="打印某本书的 PDF 绝对路径")
    p.add_argument("id")
    p.set_defaults(func=cmd_path)

    p = sub.add_parser("pending", help="找还没登记的 PDF")
    p.set_defaults(func=cmd_pending)

    p = sub.add_parser("ready", help="书卡填完、核对完后标记就绪")
    p.add_argument("id")
    p.set_defaults(func=cmd_ready)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
