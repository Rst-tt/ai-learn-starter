# Roadmap

## v0.1（已发布）· 核心闭环

- `bootstrap.py`：建工作区 + 装 skills
- 加书：`books.py` + add-book 指南（目录 → 书卡 → 科目首页 → 核对）
- 讲课：授课协议通用版
- 验收：默认抽问；可切换教材原题验收
- 写盘：进度、主干台账、笔记、首页
- 示例书 + smoke test

## v0.2（已发布）· 每天整理 + 每周复盘

- **每晚整理网页提问**：`tools/web-inbox/` + `web-question-inbox` 技能
  - DeepSeek / 千问，Edge 登录态（需要另装 `web-access` + Node.js 22+）
  - 课程表默认从 `笔记库/` 自动发现；`courses.json` 可自定义别名 / 简单型
  - 只写各科 `网页提问/`；原件本机 `.web-inbox/`，7 天后清理
- **每周复盘**：`weekly-review` 技能
  - 读 `进度.md`、`主干台账.md` → 复习单 + 3–5 道自测题（答案先留着）
  - 记录写 `复习/周复盘-YYYY-MM-DD.md`；不改 `进度.md`
- **定时提醒模板**：`automations/daily-web-inbox.md`、`weekly-review.md`（DSH 用；**不自动建任务**）
- `bootstrap.py` 一次装 4 个技能：study-tutor / add-book / web-question-inbox / weekly-review

## v0.3（已发布）· 导图硬标准 + 分科方案

- **导图硬标准**回到通用版：层级树、类别不跟例子同层、宁多勿合并、每条一个可考点；语言类叶子中英对照（中文在前）
- `make_chapter_map.py` 支持 `groups` 嵌套分组（兼容旧 `leaves`）→ 真正能画根 → 节 → 类别 → 子类 → 叶子
- **分科方案（可选）**：`课程方案/` 6 个方案 + `tools/course_profile.py`
  - `习题验收` / `冲刺提炼` / `语言产出` / `课件为主` / `题单驱动` / `只复习`
  - 按科目 apply；可叠加；写到 `笔记库/<科目>/课程方案/`；开课时 AI 先读它，冲突时以方案为准
  - 用户也能写自己的方案
- `README` 新增「依赖一览」：哪些自带、哪些必须、哪些可选另装、不装会怎样

## v0.4（已发布）· 把「缺的东西」再补一层

- `diagram-design` 技能随仓库附带（MIT，v2.6）；bootstrap 装 5 个技能
- 授课协议加「零·B 老师的口气」：态度、不喂鸡汤、不搪塞、固定开场（可自定义）
- 导图「中英对照」只用于语言类；其他科目用教材译名
- `make_section_map.py` / `make_chapter_map.py` 同时写 `.svg`：**不装 Playwright，Obsidian 也能看导图**
- `tools/reminders.py`：没有定时任务的客户端（Claude Code / Codex）每次新会话检查；做完 mark。不是系统级推送
- README 依赖一览：diagram-design 自带；web-access 不限于 Edge；Playwright 不装也有 SVG；网页整理「要另装 web-access」

## 下一步（v0.5，可选）

- **口播视频**：5–8 分钟 B 站教程（是什么 → 怎么装 → 加书 → 第一节课 → 复习）
- macOS 实机验证与跨平台修整
- 网页提问的手动投递（导出文件 / 粘贴），兼容更多网站
- 更多分科方案 / 示例（已有 6 个，欢迎 PR）；把 diagram-design 接入节前地图模板
- 英文 README
- 贡献指南 CONTRIBUTING.md
- 升级 `bootstrap.py`：`--force` 之外的安全升级路径（保留用户改过的协议）

## 不做

- 网站 / App / 登录系统 / 数据库
- 替学生写作业、写代码
- 打包或分发教材、课件、老师的 PPT
- 自动登录 / 绕过验证码
- 把别人的私人会话上传
