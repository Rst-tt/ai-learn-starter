# ai-learn-starter

**把 AI 变成你的私教：丢一本教材 PDF 进去，它按一套固定教法讲、出题、验收，把笔记和进度写进 Obsidian。**

> 当前版本：**v0.2**（核心闭环 + 每晚整理网页提问 + 每周复盘）
> 作者：[Rst-tt](https://github.com/Rst-tt) · MIT License · 中文

这不是「AI 帮你总结教材」。它是一套**会坚持教到底**的家教规矩：书上的内容一点不少地搬，一碰到抽象处就当场讲人话；先做题再给答案；学没学完由验收说了算；每节课的笔记和进度都留在你自己的电脑里。

---

## v0.2 能做什么

- ✅ 一条命令建好一个同款**自学工作区**（Windows / macOS 的 Python 3.9+）
- ✅ 装到 **DSH、Claude Code、Codex**（也可以只靠工作区里的 `AGENTS.md` / `CLAUDE.md`，不装技能）
- ✅ **加书**：把 PDF 登记成教材，AI 读目录 → 写这本书的「书卡」（章节 ↔ PDF 页）→ 填科目首页
- ✅ **讲课**：节前地图 → 边搬边译 → 大白话四步 + 举例四件套 → 裁书上的图 → 先做题再给答案
- ✅ **验收**：一次出 3–5 题（默认），或按科目约定用教材课后原题验收
- ✅ **写盘**：`进度.md`、`主干台账.md`、该节笔记、`00 首页.md` 一起更新
- ✅ **章末串联**：800–1200 字因果链 + 知识点导图三件套 + 学生复述
- ✅ **每晚整理网页提问**（v0.2，可选模块）：把 DeepSeek / 千问里问过的课程问题，整理成各科 `网页提问/` 的知识点与题目笔记
- ✅ **每周复盘**（v0.2）：读进度和台账，出「本周复习单 + 3–5 道自测题」，答完批改并记录
- ✅ **定时提醒模板**（v0.2）：给 DSH 用的每天 22:00 / 每周日 20:00 提示词（**不会自动创建**，见 `automations/`）
- ✅ 自带一本 12 页的**演示讲义**《微积分小讲义》，用来试「加书 → 讲课」

## 还没做（路线图）

- ⏳ 口播视频教程（等全部功能跑顺再录）
- ⏳ macOS 实机验证（代码按跨平台写，本轮只在 Windows 上验收）
- ⏳ 网页提问的手动投递入口 / DeepSeek、千问之外的站点
- ⏳ 英文 README

---

## 快速开始（约 5 分钟）

需要：Python 3.9+、一个 AI 客户端（DSH / Claude Code / Codex 任一）、可选 Obsidian（看笔记）。
**pypdf 和 Pillow 已随模板附带**（在 `template/tools/libs/`），通常不用先 `pip install`。

```powershell
# 1. 下载（或直接点 GitHub 的 Download ZIP 解压）
git clone https://github.com/Rst-tt/ai-learn-starter
cd ai-learn-starter

# 2. 建工作区（路径换成你想放的）
python bootstrap.py --root "E:\study"
# macOS：python3 bootstrap.py --root ~/study
```

> 想在系统 Python 里自己装依赖（可选）：`pip install -r requirements.txt`。
> 想导出节前地图/导图的 PNG（可选）：`pip install playwright && playwright install chromium`。

`bootstrap.py` 会：

1. 把 `template/` 复制成你的工作区（已有的文件不会覆盖）；
2. 自动检测 DSH / Claude Code / Codex 并安装 `study-tutor`、`add-book`、`web-question-inbox`、`weekly-review` 四个技能；
3. 打印下一步。

然后：

1. **用 AI 客户端打开工作区**：DSH 里把工作区切到 `E:\study`；Claude Code / Codex 就在 `E:\study` 目录里启动。
2. **加书**：把教材 PDF 放进工作区（或任意位置），对 AI 说：

   ```
   加书：E:\study\books\我的教材.pdf  科目：微积分
   ```

   或者先用仓库里的演示讲义试：

   ```
   加书：E:\ai-learn-starter\examples\demo-book\微积分小讲义.pdf  科目：微积分
   ```

   （这个路径以你 clone 的位置为准。AI 会按 `加书指南.md` 读目录、写书卡。）
3. 等 AI 说「登记好了，可以开始讲第 1 章了」，然后：

   ```
   开始讲第 1 章
   ```

4. 装 Obsidian 后，用「打开文件夹作为库」打开 `E:\study\笔记库\微积分` 看笔记。

> **不加 skill 也能用**：工作区里的 `AGENTS.md` / `CLAUDE.md` 会告诉 AI 先读 `授课协议.md` 和 `进度.md`。技能只是让它更容易被触发。

### v0.2 新功能怎么用（可选）

**每晚整理网页提问**

前提：Windows + Edge（登录着 DeepSeek / 千问）+ 已安装 [`web-access`](https://github.com/eze-is/web-access) 技能 + Node.js 22+。`web-access` 负责把本机 Edge 的登录态通过 CDP 交给采集器；不读 / 不存 cookie，不自动登录、不过验证码。

然后对 AI 说：

```
整理提问
```

AI 会先 `doctor` 检查连接 → 扫描新会话 → 归类 → 起草 → 写进各科 `笔记库/<科目>/网页提问/`。
细节与命令见 `tools/web-inbox/README.md`。它**只写网页提问笔记**，不改 `进度.md`、台账、正式笔记。
课程表默认来自 `笔记库/<科目>/`；要别名或「简版科普」类型，改 `tools/web-inbox/courses.json`。

**每周复盘**

```
周复盘
```

AI 读 `进度.md`、`主干台账.md`，给你「本周学完的节 / 到期复习（第 2 天、第 7 天）/ 🔥 主干 / 3–5 道自测题（先不给答案）」；你答完它只批改、只讲错的那一步，记录写 `复习/周复盘-YYYY-MM-DD.md`。它不改 `进度.md`。

**定时提醒（只有 DSH 能自动）**

`automations/` 里有两个提示词模板：`daily-web-inbox.md`（每天 22:00 提醒整理）和 `weekly-review.md`（每周日 20:00 提醒复习）。它们**不会自动创建**——想建就在工作区对 DSH 说（具体话术见 `automations/README.md`）。Claude Code / Codex 没有内建定时任务，请到点自己说「整理提问」/「周复盘」。

### 我只有普通 AI 聊天窗口，没有这些客户端？

这是围绕「能读你工作区文件的 AI 代理」设计的（DSH / Claude Code / Codex）。普通聊天窗口不能自己切页、写进度文件，体验会差很多——不是支持范围。

---

## 它是怎么运作的

```text
你：加书 → 开始讲 1.1 → 这块没懂 → 学完了，抽我
AI（按 AGENTS.md + 授课协议.md）：读目录 → 节前地图 → 边搬边译 → 出题 → 批改 → 写盘
产物：笔记库/<科目>/...  +  进度.md  +  主干台账.md  +  书籍/<科目>/<书-id>.md（书卡）
```

仓库由四层组成：

| 层 | 文件 | 干什么 |
|---|---|---|
| **安装器** | `bootstrap.py` | 建工作区、装 4 个 skills、检查环境 |
| **工作区模板** | `template/` | 你每天用的东西：`AGENTS.md`、`授课协议.md`、`加书指南.md`、`进度.md`、`tools/`、`assets/`、`automations/`、`复习/`、`笔记库/` 骨架 |
| **技能** | `skills/`：`study-tutor`、`add-book`、`web-question-inbox`、`weekly-review` | 给 DSH / Claude Code / Codex 自动触发的入口 |
| **文档 / 示例 / 测试** | `README.md`、`examples/demo-book/`、`tests/smoke_test.py` | 看得懂、试得了、可验证 |

完整的目录结构：

```text
ai-learn-starter/
├─ README.md              ← 你正在看的
├─ LICENSE                MIT
├─ requirements.txt       可选：想在系统 Python 里装 pypdf + pillow 时用
├─ bootstrap.py           一条命令建工作区 + 装 skills
├─ docs/
│  ├─ 计划书-v0.1.md       v0.1 的范围与验收
│  ├─ 计划书-v0.2.md       v0.2 的范围与验收
│  └─ ROADMAP.md           接下来要做的
├─ skills/
│  ├─ study-tutor/SKILL.md
│  ├─ add-book/SKILL.md
│  ├─ web-question-inbox/SKILL.md
│  └─ weekly-review/SKILL.md
├─ automations/            DSH 定时提醒模板（定义 / 说明 / 安装话术）
├─ template/              → 被复制进你的工作区
│  ├─ AGENTS.md  CLAUDE.md  授课协议.md  加书指南.md  工作流.md
│  ├─ 进度.md  主干台账.md  问题清单.md
│  ├─ tools/  books.py  pdfpages.py  pdfcrop.py  make_section_map.py  make_chapter_map.py
│  │  ├─ libs/  随模板附带的 pypdf 7.2 + Pillow 13（不用 pip 也能跑）
│  │  └─ web-inbox/  每晚整理网页提问的脚本 + 说明
│  ├─ automations/        提醒模板（复制进工作区）
│  ├─ 复习/              周复盘记录放这里
│  ├─ assets/ 节笔记模板.md  导图卡片模板.md  科目模板/
│  ├─ books/  ← 教材 PDF 放这里
│  └─ .gitignore
├─ examples/demo-book/    自写演示讲义《微积分小讲义》+ 书卡样例 + 节前地图 JSON
└─ tests/smoke_test.py    端到端冒烟测试
```

---

## 加书：AI 会做什么

1. `python tools/books.py add "<PDF>" --subject "<科目>" --title "<书名>"`
   → 复制到 `books/<科目>/<书-id>.pdf`、写 `books.json`、建 `笔记库/<科目>/`、生成书卡占位
2. `python tools/pdfpages.py --book <书-id> --info`
   → 看页数、有没有文字层、是扫描图还是文字 PDF
3. 读目录：`--range 1-12 --out pages/toc`（扫描图）或 `--text --range 1-12`（文字层）
4. 写书卡 `书籍/<科目>/<书-id>.md`：**PDF 页 = 印刷页 + N**，每章每节的 PDF 页码
5. 填 `笔记库/<科目>/00 首页.md` 的目录
6. 切第 1 章开头那页核对（`--scale 2` 看糊图）→ `books.py ready <id>` → 告诉你可以开讲了

细节见工作区里的 `加书指南.md`。

## 常用命令

```bash
python tools/books.py list
python tools/books.py pending
python tools/pdfpages.py --book <id> --range 3-8 --out pages/1.1
python tools/pdfpages.py --book <id> --text --range 1-12 --out pages/toc.txt
python tools/pdfcrop.py --book <id> --page 12 --box 10,20,90,60 --out 图/图1.1.png --scale 2 --trim
python tools/make_section_map.py --json 图/节前地图-1.1.json --out 图/节前地图-1.1.html --scale 2

# 网页提问
python tools/web-inbox/cli.py courses
python tools/web-inbox/cli.py doctor
```

多数时候**不用你敲命令**——直接跟 AI 说就行。

## 环境与已知限制（v0.2）

- **Python 3.9+**。核心依赖 `pypdf`（7.2.0）和 `Pillow`（13.0.0）已随模板附带在 `template/tools/libs/`，复制到工作区后脚本会自动找到它们。想用系统环境也可以 `pip install -r requirements.txt`。
- **扫描书靠视觉模型看页图**：你的 AI 客户端选的模型要能看图。纯文字 PDF 走 `--text`，不需要看图。
- **节前地图 / 章末导图的 PNG** 需要可选的 `playwright`（`pip install playwright && playwright install chromium`）。没装时脚本会输出 HTML；AI 会先用文字版/HTML 讲，并说明待补。
- **每晚整理网页提问**：目前只支持 Windows + Edge；需要 [`web-access`](https://github.com/eze-is/web-access) 技能和 Node.js 22+；只适配 DeepSeek / 千问，网站改版可能失效。登录失效 / 验证码会停下来让你处理。
- **每周复盘**是读工作区里已有的记录；记录少它就说得少；不改 `进度.md`。定时提醒只有 DSH 能做，而且要你手动创建。
- **照片自动转正**（`orient-setup`）是可选的，需要 Python 3.12 + 联网装 RapidOCR；不装也能用，只是横 / 倒的题目图保持原样。
- **Windows 已实测**（Python 3.13），**macOS 按跨平台写，未实机验证**——遇到问题请开 issue。
- 还没做：口播视频、网页提问的手动投递 / 更多站点。
- 请只使用你有权使用的教材：仓库不含任何教材扫描件；你的 `books/` 与 `pages/` 不会进 git（`.gitignore` 已忽略）。
- 规则是从真实自学里长出来的：不合你的习惯就改 `授课协议.md`，那是你的家教。

## 自测

```bash
python tests/smoke_test.py
```

会在临时目录里真的跑一遍：bootstrap → 加示例书 → 填书卡 → ready → 切页 → 裁图 → 节前地图 → 幂等重跑 → web-inbox 单元测试。

## 参与 / 反馈

- 发现 bug 或想加功能：开 [Issue](https://github.com/Rst-tt/ai-learn-starter/issues)。
- 想改规则/加课程方案：欢迎 PR。
- 这个仓库的 `study-tutor` 前身是一套给自家人用的 skill；v0.1 把它重构成了任何人都能装的起始包。

## License

[MIT](LICENSE) © 2026 Rst-tt
