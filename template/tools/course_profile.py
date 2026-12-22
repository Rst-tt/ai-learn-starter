#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分科方案：从 课程方案/ 里给某门课启用（或移除）可选方案。

    python tools/course_profile.py list
    python tools/course_profile.py apply 微积分 习题验收
    python tools/course_profile.py apply 微积分 课件为主 习题验收
    python tools/course_profile.py status 微积分
    python tools/course_profile.py remove 微积分 习题验收
    python tools/course_profile.py remove 微积分 --all

启用的方案写到 笔记库/<科目>/课程方案/<方案名>.md。
没有启用任何方案 = 按 授课协议.md 的标准流程。
"""

import argparse
import datetime
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PRESET_DIR = ROOT / "课程方案"
VAULT_ROOT = ROOT / "笔记库"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def presets():
    """返回 {方案名: 路径}；跳过 00- 开头的说明文件。"""
    out = {}
    if PRESET_DIR.is_dir():
        for p in sorted(PRESET_DIR.glob("*.md")):
            if not p.name.startswith("00-"):
                out[p.stem] = p
    return out


def subject_dir(subject):
    return VAULT_ROOT / subject


def require_subject(subject):
    d = subject_dir(subject)
    if not (d / "00 首页.md").exists():
        sys.exit(f"找不到科目库：{d}\n先用 books.py add 建科目（或检查科目名）。")
    return d


def summary_line(path):
    """取方案文件里第一行 > 适合：... 做简介。"""
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith(">") and "适合：" in s:
            return s.lstrip("> ").replace("适合：", "").strip()
    return ""


def cmd_list(_args):
    ps = presets()
    if not ps:
        print("没有找到 课程方案/*.md")
        return
    print("可选的课程方案（用 apply <科目> <方案> 启用）：")
    for name, path in ps.items():
        desc = summary_line(path)
        print(f"  {name:<10} {desc}")


def cmd_apply(args):
    ps = presets()
    d = require_subject(args.subject)
    target_dir = d / "课程方案"
    missing = [s for s in args.schemes if s not in ps]
    if missing:
        sys.exit("没有这个方案：" + "、".join(missing) + "（用 list 看有哪些）")
    target_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.date.today().isoformat()
    for name in args.schemes:
        dest = target_dir / f"{name}.md"
        src_text = ps[name].read_text(encoding="utf-8")
        header = f"<!-- 由 tools/course_profile.py 启用：{name} · {today} · 来源 课程方案/{name}.md -->\n\n"
        dest.write_text(header + src_text, encoding="utf-8", newline="\n")
        print(f"已启用：{args.subject} ← {name}  ->  {dest.relative_to(ROOT)}")
    print("下次开课，AI 会先读 00 首页.md，再读这个目录里的方案；它和 授课协议.md 冲突时以方案为准。")


def cmd_status(args):
    d = require_subject(args.subject)
    target_dir = d / "课程方案"
    names = sorted(p.stem for p in target_dir.glob("*.md")) if target_dir.is_dir() else []
    if not names:
        print(f"{args.subject}：未启用任何方案（按 授课协议.md 标准流程）")
    else:
        print(f"{args.subject} 已启用：{'、'.join(names)}")


def cmd_remove(args):
    d = require_subject(args.subject)
    target_dir = d / "课程方案"
    if args.all:
        if target_dir.is_dir():
            shutil.rmtree(target_dir)
        print(f"{args.subject}：已移除全部课程方案")
        return
    for name in args.schemes:
        dest = target_dir / f"{name}.md"
        if dest.exists():
            dest.unlink()
            print(f"已移除：{args.subject} ← {name}")
        else:
            print(f"没启用过：{args.subject} ← {name}")
    print(f"{args.subject} 剩余：{'、'.join(sorted(p.stem for p in target_dir.glob('*.md'))) or '无（标准流程）'}")


def main():
    ap = argparse.ArgumentParser(description="分科方案：给某门课启用/移除可选方案")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("list", help="列出 课程方案/ 里的可选方案")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("apply", help="给一门课启用一个或多个方案")
    p.add_argument("subject")
    p.add_argument("schemes", nargs="+")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("status", help="看这门课当前启用了哪些方案")
    p.add_argument("subject")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("remove", help="移除这门课的一个 / 多个 / 全部方案")
    p.add_argument("subject")
    p.add_argument("schemes", nargs="*")
    p.add_argument("--all", action="store_true", help="移除全部方案")
    p.set_defaults(func=cmd_remove)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
