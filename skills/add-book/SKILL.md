---
name: add-book
description: 当用户要把一本教材 PDF 加进自学工作区（说「加书」「导入这本书」「开始学这本教材」「加一本教材」）时使用：登记书目、读目录、写书卡（章节 ↔ PDF 页）、建科目笔记库、填 00 首页，核对后告诉用户可以开讲。
---

# add-book · 把一份 PDF 变成能讲的教材

用户说「加书」「导入这本书」「开始学这本教材」时，按这份流程做。

## 先读工作区的 `加书指南.md`

当前工作区根目录有 `加书指南.md`。**先读它**，按里面的 6 步做；这份 SKILL 只是提醒。
没有 `加书指南.md` 说明打开错了目录或还没 bootstrap——直说，不要硬做。

## 流程骨架

1. **找到 PDF**：用户给了路径就用；只说「加书」→ `python tools/books.py pending` 找没登记的 PDF（多个就问是哪一个，没有就请用户放进 `books/`）。
2. **登记 + 建科目**：
   ```bash
   python tools/books.py add "<PDF 路径>" --subject "<科目>" --title "<书名>"
   ```
   `--subject` 不确定就按书名推断，再用一句话确认。脚本会打印 `<书-id>`。
3. **摸清这本书**：
   ```bash
   python tools/books.py info <书-id>
   python tools/pdfpages.py --book <书-id> --info
   ```
   - 有文字层：`python tools/pdfpages.py --book <书-id> --text --range 1-12 --out pages/<书-id>-toc`，读 `.txt`。
   - 扫描件：`python tools/pdfpages.py --book <书-id> --range 1-12 --out pages/<书-id>-toc`，逐页读图。
   - 目录也可能在书末；别只看前 12 页就断定没有。
4. **写书卡** `书籍/<科目>/<书-id>.md`：填总页数、换算（PDF 页 = 印刷页 + N）、已核实锚点、**目录表（PDF 起止页）**。占位符必须全部替换。页码一律用 PDF 页号；不确定就说不确定。
5. **填科目首页** `笔记库/<科目>/00 首页.md`：教材、章节目录表（章 / 标题 / 起始 PDF 页 / 节数 / 状态 `0 / n`）；在 `进度.md` 总览里加这个科目。
6. **核对**：切第 1 章开头那页，**自己看一眼**是否对。对 → `python tools/books.py ready <书-id>` → 告诉用户「《书名》登记好了：N 页、M 节，第 1 章从 PDF 第 n 页开始，可以开始讲第 1 章了」。

## 不许做

- 书卡没填完（还有 `<待填>` 或「待核对」）就说可以开讲 → 不行。`books.py ready` 会拦。
- 编目录、编页码。读不清就明说，再换更清楚的切法（`--scale 2`、`--range` 多切几页）。
- 直接把整本书切几百页——核对只切需要的页，讲到哪切到哪。
- 擅自把教材 PDF 提交进 git（`.gitignore` 已忽略 `*.pdf`）。
