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

## 下一步（v0.3，可选）

- **口播视频**：5–8 分钟 B 站教程（是什么 → 怎么装 → 加书 → 第一节课 → 复习）
- macOS 实机验证与跨平台修整
- 网页提问的手动投递（导出文件 / 粘贴），兼容更多网站
- 更多科目的示例和验收方式
- 英文 README
- 贡献指南 CONTRIBUTING.md
- 升级 `bootstrap.py`：`--force` 之外的安全升级路径（保留用户改过的协议）

## 不做

- 网站 / App / 登录系统 / 数据库
- 替学生写作业、写代码
- 打包或分发教材、课件、老师的 PPT
- 自动登录 / 绕过验证码
- 把别人的私人会话上传
