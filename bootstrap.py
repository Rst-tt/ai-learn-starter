#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ai-learn-starter · 一条命令建好自学工作区。

    python bootstrap.py                          # 建到 ~/ai-learn-workspace
    python bootstrap.py --root "E:\\study"       # 自己指定位置
    python bootstrap.py --check                  # 只检查环境，不写文件
    python bootstrap.py --root ... --skills-dir D:/my-skills   # 只装到指定 skills 目录

做的事：
  1) 把 template/ 复制成你的工作区（已存在的文件默认不覆盖）
  2) 把 skills/ 下的五个技能（study-tutor、add-book、web-question-inbox、weekly-review、diagram-design）装到检测到的客户端 skills 目录
     （DSH: $DSH_HOME/skills 或 ~/.dsh/skills；Claude Code: ~/.claude/skills；Codex: ~/.codex/skills）
  3) 打印下一步

不用 skill 也能跑：规矩都在工作区的 AGENTS.md / CLAUDE.md / 授课协议.md 里。
"""

import argparse
import importlib.util
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template"
SKILLS = HERE / "skills"
_LIBS = TEMPLATE / "tools" / "libs"
if _LIBS.is_dir() and str(_LIBS) not in sys.path:
    sys.path.insert(0, str(_LIBS))  # 模板自带 pypdf / Pillow，环境检查用得上

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def env_report():
    print("环境检查")
    print(f"  Python {sys.version.split()[0]}  ({sys.executable})")
    for mod, pipname in (("pypdf", "pypdf"), ("PIL", "pillow")):
        ok = importlib.util.find_spec(mod) is not None
        print(f"  {pipname:<8} {'OK' if ok else '缺'}  " + ("" if ok else "→ 在仓库目录里跑：pip install -r requirements.txt"))
    clients = detect_clients()
    if clients:
        for name, base, skills_dir in clients:
            print(f"  {name:<12} 找到：{base}")
    else:
        print("  没检测到 DSH / Claude Code / Codex。工作区仍可用，客户端里手动读 AGENTS.md 即可。")
    # 可选依赖：网页提问整理用的 web-access
    wa = _find_web_access()
    print("  web-access  " + (f"找到：{wa}" if wa else "没找到（每晚整理网页提问需要它；没有也不影响讲课）"))
    return clients


def _find_web_access():
    home = Path.home()
    bases = [Path(os.environ["DSH_HOME"]).expanduser() / "skills" if os.environ.get("DSH_HOME") else home / ".dsh" / "skills"]
    bases += [home / ".dsh" / "skills", home / ".claude" / "skills", home / ".codex" / "skills"]
    for base in bases:
        p = base / "web-access"
        if (p / "scripts" / "check-deps.mjs").is_file() or (p / "SKILL.md").is_file():
            return str(p)
    return None


def detect_clients():
    """返回 [(显示名, 客户端目录, skills 目录)]，只含已存在的客户端目录。"""
    home = Path.home()
    dsh_base = Path(os.environ["DSH_HOME"]).expanduser() if os.environ.get("DSH_HOME") else home / ".dsh"
    cand = [
        ("DSH", dsh_base, dsh_base / "skills"),
        ("Claude Code", home / ".claude", home / ".claude" / "skills"),
        ("Codex", home / ".codex", home / ".codex" / "skills"),
    ]
    out = []
    for name, base, skills in cand:
        try:
            if base.exists():
                out.append((name, base, skills))
        except OSError:
            pass
    return out


def copy_template(dst, force=False):
    if not TEMPLATE.is_dir():
        sys.exit(f"找不到模板目录：{TEMPLATE}")
    copied = skipped = 0
    for src in TEMPLATE.rglob("*"):
        if src.is_dir() or "__pycache__" in src.parts:
            continue
        rel = src.relative_to(TEMPLATE)
        target = dst / rel
        if target.exists() and not force:
            skipped += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        copied += 1
    (dst / "笔记库").mkdir(exist_ok=True)
    return copied, skipped


def install_skills(targets, force=False):
    """targets: [(显示名, skills_dir)]；复制 study-tutor 与 add-book。"""
    if not SKILLS.is_dir():
        print("  ! 找不到 skills/ 目录，跳过技能安装")
        return []
    installed = []
    for name, skills_dir in targets:
        try:
            skills_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            print(f"  ! {name}: 建不了 {skills_dir}：{exc}")
            continue
        for skill in ("study-tutor", "add-book", "web-question-inbox", "weekly-review", "diagram-design"):
            src = SKILLS / skill
            if not src.is_dir():
                print(f"  ! 缺 skill：{src}")
                continue
            dst = skills_dir / skill
            if dst.exists() and not force:
                print(f"  {name:<12} {skill} 已存在，跳过（要覆盖加 --force）  {dst}")
                continue
            if dst.exists() and force:
                shutil.rmtree(dst)
            shutil.copytree(src, dst)
            print(f"  {name:<12} 装了 {skill} -> {dst}")
            installed.append(str(dst))
    return installed


def main():
    ap = argparse.ArgumentParser(description="ai-learn-starter 安装器：建同款自学工作区 + 装 skills")
    ap.add_argument("--root", default=str(Path.home() / "ai-learn-workspace"), help="工作区放哪（默认 ~/ai-learn-workspace）")
    ap.add_argument("--skills-dir", help="只装到这一个 skills 目录（不自动检测客户端）")
    ap.add_argument("--no-skills", action="store_true", help="只建工作区，不装 skills")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的工作区模板文件与 skills")
    ap.add_argument("--check", action="store_true", help="只检查环境，不写文件")
    args = ap.parse_args()

    print("=" * 56)
    print(" ai-learn-starter · 自学工作区安装器")
    print("=" * 56)
    clients = env_report()
    if args.check:
        return

    root = Path(args.root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    copied, skipped = copy_template(root, force=args.force)

    print(f"\n工作区：{root}")
    print(f"  复制 {copied} 个模板文件，跳过 {skipped} 个已存在的文件" + ("（--force 覆盖了已有文件）" if args.force else "（已有文件没动）"))

    if not args.no_skills:
        print("\n装 skills")
        if args.skills_dir:
            targets = [("指定目录", Path(args.skills_dir).expanduser().resolve())]
        else:
            targets = [(name, skills) for name, _base, skills in clients]
            if not targets:
                print("  没有检测到客户端，跳过。用 --skills-dir 指定，或直接靠工作区里的 AGENTS.md / 授课协议.md。")
        installed = install_skills(targets, force=args.force)
        if installed:
            print("  （装完请重开客户端，让 skills 重新加载）")

    print("\n下一步")
    print("  1) 依赖已随模板附带（tools/libs 里的 pypdf + Pillow），一般可直接用")
    print(f"  2) 用 AI 客户端打开这个工作区：{root}")
    print(f"       DSH：把工作区切到这个目录     Claude Code / Codex：cd 进去再启动 claude / codex")
    print("  3) 把一本教材 PDF 放进 books/，对 AI 说：加书：books/xxx.pdf")
    demo = HERE / "examples" / "demo-book" / "微积分小讲义.pdf"
    if demo.exists():
        print(f"     没有 PDF 的话，先用仓库里的示例书：加书：{demo}  科目：微积分")
    print("  4) 等 AI 说「登记好了」后，说：开始讲第 1 章")
    print("  5) 装好 Obsidian 后，打开 笔记库/<科目> 这个文件夹（加书时会自动建）")
    print("\n看完整用法：README.md 和 工作区里的 工作流.md")
    print("（本安装器不会创建任何定时任务；每晚整理 / 每周复盘的提醒模板在 automations/，想建再让 DSH 建。）")


if __name__ == "__main__":
    main()
