#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ai-learn-starter 端到端冒烟测试。

在临时目录里真的跑一遍：
  bootstrap → 加示例书 → 书卡 ready → 切页 → 裁图 → 节前地图 HTML → 再 bootstrap 一次（幂等）

    python tests/smoke_test.py

需要 pypdf + pillow（先 pip install -r requirements.txt）。
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIBDIR = ROOT / "template" / "tools" / "libs"
if LIBDIR.is_dir() and str(LIBDIR) not in sys.path:
    sys.path.insert(0, str(LIBDIR))

PY = sys.executable
DEMO_PDF = ROOT / "examples" / "demo-book" / "微积分小讲义.pdf"
DEMO_CARD = ROOT / "examples" / "demo-book" / "示例书卡-demo.md"
SECTION_MAP_JSON = ROOT / "examples" / "demo-book" / "section-map.json"
CHAPTER_MAP_JSON = ROOT / "examples" / "demo-book" / "chapter-map.json"

ENV = os.environ.copy()
ENV["PYTHONIOENCODING"] = "utf-8"
ENV["PYTHONUTF8"] = "1"

failures = []
checks = 0


def check(cond, msg):
    global checks
    checks += 1
    if not cond:
        failures.append(msg)
        print("  [FAIL] " + msg)
    else:
        print("  [ok] " + msg)


def run(args, cwd, expect=0):
    r = subprocess.run(args, cwd=str(cwd), env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != expect:
        print("  [FAIL] 命令返回 %s（期望 %s）：%s" % (r.returncode, expect, " ".join(str(a) for a in args)))
        print("  stdout:", r.stdout[-800:])
        print("  stderr:", r.stderr[-800:])
        failures.append("命令失败: " + " ".join(str(a) for a in args[:4]))
    return r


def main():
    print("=" * 60)
    print("ai-learn-starter smoke test")
    print("=" * 60)
    for mod, pipname in (("pypdf", "pypdf"), ("PIL", "pillow")):
        if importlib.util.find_spec(mod) is None:
            print("缺 %s：先跑 pip install -r requirements.txt" % pipname)
            sys.exit(1)
    if not DEMO_PDF.exists():
        print("缺示例书：" + str(DEMO_PDF))
        sys.exit(1)

    tmp = Path(tempfile.mkdtemp(prefix="ai-learn-smoke-"))
    ws = tmp / "ws"
    skills = tmp / "skills"
    print("临时目录：" + str(tmp))

    # 1. bootstrap
    print("\n[1] bootstrap")
    r = run([PY, str(ROOT / "bootstrap.py"), "--root", str(ws), "--skills-dir", str(skills)], cwd=ROOT)
    expected = [
        "AGENTS.md", "CLAUDE.md", "授课协议.md", "加书指南.md", "工作流.md",
        "进度.md", "主干台账.md", "问题清单.md",
        "tools/books.py", "tools/pdfpages.py", "tools/pdfcrop.py",
        "tools/make_section_map.py", "tools/make_chapter_map.py",
        "tools/reminders.py",
        "tools/course_profile.py", "课程方案/00-使用说明.md", "课程方案/习题验收.md",
        "tools/web-inbox/cli.py", "tools/web-inbox/wb/config.py", "tools/web-inbox/SKILL.md",
        "automations/daily-web-inbox.md", "automations/weekly-review.md", "复习/README.md",
        "assets/节笔记模板.md", "assets/导图卡片模板.md",
        "assets/科目模板/00 首页.md", "books/README.md",
    ]
    for rel in expected:
        check((ws / rel).is_file(), "工作区有 " + rel)
    check((ws / "笔记库").is_dir(), "工作区有 笔记库/")
    check((skills / "study-tutor" / "SKILL.md").is_file(), "装了 study-tutor skill")
    check((skills / "add-book" / "SKILL.md").is_file(), "装了 add-book skill")
    check((skills / "web-question-inbox" / "SKILL.md").is_file(), "装了 web-question-inbox skill")
    check((skills / "weekly-review" / "SKILL.md").is_file(), "装了 weekly-review skill")
    check((skills / "diagram-design" / "SKILL.md").is_file(), "装了 diagram-design skill")
    check(".web-inbox/" in (ws / ".gitignore").read_text(encoding="utf-8"), ".gitignore 忽略 .web-inbox/")
    check("自学工作区规矩" in (ws / "AGENTS.md").read_text(encoding="utf-8"), "AGENTS.md 内容可读")

    # 2. add book
    print("\n[2] books.py add 示例书")
    r = run([PY, str(ws / "tools" / "books.py"), "add", str(DEMO_PDF), "--subject", "微积分", "--title", "微积分小讲义", "--id", "demo"], cwd=ws)
    check(r.returncode == 0 and "已登记" in r.stdout, "add 打印已登记")
    reg = json.loads((ws / "books.json").read_text(encoding="utf-8"))
    b = reg["books"][0]
    check(b["id"] == "demo" and b["pages"] == 12 and b["mode"] == "scan-jpeg", "books.json：12 页、scan-jpeg")
    check((ws / "books" / "微积分" / "demo.pdf").is_file(), "PDF 复制到 books/微积分/demo.pdf")
    check((ws / "笔记库" / "微积分" / "00 首页.md").is_file(), "建了 笔记库/微积分/00 首页.md")
    card = ws / "书籍" / "微积分" / "demo.md"
    check(card.is_file() and "<待填>" in card.read_text(encoding="utf-8"), "生成书卡占位（含待填）")
    r = run([PY, str(ws / "tools" / "web-inbox" / "cli.py"), "courses"], cwd=ws)
    courses = json.loads(r.stdout)["courses"]
    check(any(c["course"] == "微积分" and c["exists"] for c in courses), "web-inbox 自动发现科目 微积分")
    r = run([PY, str(ws / "tools" / "reminders.py"), "check", "--json"], cwd=ws)
    rem = json.loads(r.stdout)
    check("daily" in rem and "weekly" in rem, "reminders.py check 输出 JSON")
    r = run([PY, str(ws / "tools" / "course_profile.py"), "list"], cwd=ws)
    check("习题验收" in r.stdout and "课件为主" in r.stdout, "course_profile list 列出方案")
    r = run([PY, str(ws / "tools" / "course_profile.py"), "apply", "微积分", "习题验收", "课件为主"], cwd=ws)
    plan_dir = ws / "笔记库" / "微积分" / "课程方案"
    check((plan_dir / "习题验收.md").is_file() and (plan_dir / "课件为主.md").is_file(), "course_profile apply 写入两套方案")
    r = run([PY, str(ws / "tools" / "course_profile.py"), "status", "微积分"], cwd=ws)
    check("习题验收" in r.stdout and "课件为主" in r.stdout, "course_profile status 列出已启用方案")
    r = run([PY, str(ws / "tools" / "course_profile.py"), "remove", "微积分", "--all"], cwd=ws)
    check(not plan_dir.exists(), "course_profile remove --all 清掉方案")
    r = run([PY, str(ws / "tools" / "books.py"), "ready", "demo"], cwd=ws, expect=1)
    check("占位符" in (r.stdout + r.stderr), "书卡没填时 ready 被拦")

    # 3. fill card (simulate what AI does) and ready
    print("\n[3] 填书卡 → ready")
    shutil.copyfile(DEMO_CARD, card)
    r = run([PY, str(ws / "tools" / "books.py"), "ready", "demo"], cwd=ws)
    check(r.returncode == 0 and "已就绪" in r.stdout, "填完书卡后 ready 成功")
    reg = json.loads((ws / "books.json").read_text(encoding="utf-8"))
    check(reg["books"][0]["status"] == "ready", "books.json status = ready")

    # 4. slice pages
    print("\n[4] 切页/裁图")
    r = run([PY, str(ws / "tools" / "pdfpages.py"), "--book", "demo", "--range", "3-4", "--out", str(ws / "pages" / "1.1")], cwd=ws)
    p3 = ws / "pages" / "1.1" / "p0003.jpg"
    p4 = ws / "pages" / "1.1" / "p0004.jpg"
    check(p3.is_file() and p3.stat().st_size > 20000, "切出 p0003.jpg")
    check(p4.is_file() and p4.stat().st_size > 20000, "切出 p0004.jpg")
    r = run([PY, str(ws / "tools" / "pdfpages.py"), "--book", "demo", "--info"], cwd=ws)
    check("文字层" in r.stdout and "页数：12" in r.stdout, "--info 报告 12 页 + 文字层情况")
    crop = ws / "图" / "crop-test.png"
    r = run([PY, str(ws / "tools" / "pdfcrop.py"), "--book", "demo", "--page", "3", "--box", "8,10,92,50", "--out", str(crop), "--scale", "2", "--trim"], cwd=ws)
    check(crop.is_file() and crop.stat().st_size > 5000, "pdfcrop 裁出图片")

    # 5. section map HTML
    print("\n[5] 节前地图 HTML")
    map_out = ws / "图" / "节前地图-1.1.html"
    r = run([PY, str(ws / "tools" / "make_section_map.py"), "--json", str(SECTION_MAP_JSON), "--out", str(map_out), "--no-png"], cwd=ws)
    check(map_out.is_file() and "<svg" in map_out.read_text(encoding="utf-8"), "make_section_map 产出含 SVG 的 HTML")
    check(Path(str(map_out)[:-5] + ".svg").is_file(), "make_section_map 同时写出 .svg（Obsidian 可嵌）")
    chap_out = ws / "图" / "第1章 思维导图.html"
    r = run([PY, str(ws / "tools" / "make_chapter_map.py"), "--json", str(CHAPTER_MAP_JSON), "--out", str(chap_out), "--no-png"], cwd=ws)
    check(chap_out.is_file() and "<svg" in chap_out.read_text(encoding="utf-8"), "make_chapter_map 产出含 SVG 的 HTML")
    check("定义" in chap_out.read_text(encoding="utf-8") and "单调性" in chap_out.read_text(encoding="utf-8"), "make_chapter_map 支持嵌套分组（层级树）")
    check(Path(str(chap_out)[:-5] + ".svg").is_file(), "make_chapter_map 同时写出 .svg")

    # 6. idempotent bootstrap
    print("\n[6] 再 bootstrap 一次（不覆盖已有文件）")
    marker = "\n<!-- keep-me -->\n"
    with open(ws / "AGENTS.md", "a", encoding="utf-8") as f:
        f.write(marker)
    r = run([PY, str(ROOT / "bootstrap.py"), "--root", str(ws), "--skills-dir", str(skills)], cwd=ROOT)
    after = (ws / "AGENTS.md").read_text(encoding="utf-8")
    check("<!-- keep-me -->" in after, "默认不覆盖用户改过的 AGENTS.md")
    check("跳过" in r.stdout, "第二次 bootstrap 报告跳过")

    # 7. web-inbox unit tests
    print("\n[7] web-inbox 单元测试")
    r = run([PY, "-m", "unittest", "discover", "-s", "tests"], cwd=ws / "tools" / "web-inbox")
    check(r.returncode == 0 and "OK" in (r.stderr + r.stdout), "web-inbox 单元测试通过")

    print("\n" + "=" * 60)
    print("检查 %d 项，失败 %d 项" % (checks, len(failures)))
    print("=" * 60)
    if failures:
        for f in failures:
            print(" - " + f)
        print("临时目录保留：" + str(tmp))
        sys.exit(1)
    shutil.rmtree(tmp, ignore_errors=True)
    print("全部通过（临时目录已删）")


if __name__ == "__main__":
    main()
