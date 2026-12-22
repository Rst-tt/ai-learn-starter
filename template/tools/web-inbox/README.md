# 网页提问晚间入库（web-question-inbox）

把白天在 **DeepSeek / 千问** 里问过的学习问题，每晚整理成各科 Obsidian 库里的
`网页提问/知识点` 和 `网页提问/题目` 复习笔记。

入口是 AI 技能 `web-question-inbox`；用户只要说「**整理提问**」，AI 按技能里的流程操作本目录的 `cli.py`。

> 这是可选模块，依赖较多（见下）。不想折腾的话，核心的讲课 / 加书 / 复习完全不受影响。

## 你需要

- Windows + **Microsoft Edge**（登录着你的 DeepSeek / 千问账号）
- 已安装 [`web-access`](https://github.com/eze-is/web-access) 技能（它负责用 CDP 连你本机 Edge 的登录态）和 Node.js 22+
- Python 3.9+（本目录脚本只用标准库）
- 可选：`orient-setup` 需要的 Pillow + RapidOCR（只用于自动把拍歪的题目照片转正；不装也能用）

`web-access` 的代理没启动时，`doctor` 会报 `cdp_error`。按它的说明跑
`node <web-access技能目录>/scripts/check-deps.mjs`，必要时在 Edge 里允许远程调试；
**不读 / 不存 cookie、不自动登录、不过验证码**，只通过你已登录的页面读取。

## 怎么用

对 AI 说「整理提问」。它应该：

1. `python tools/web-inbox/cli.py doctor` — 看连接和课程表
2. `scan --source both --fetch --max 20` — 找新会话，抓到 `.web-inbox/staging/`
3. `stage-list` → 逐条 `classify` 到课程（relevant / uncertain / ignored）
4. `pending` → 读原件、起草笔记、写 manifest → `publish`
5. `retention` → 清掉已整理且满 7 天的后台原件
6. 给你一份简短总结

自己排错时可以手动跑这些命令；正常只要说一句话。

## 课程表

`courses.json` 为空 `{}` 时，自动把 `笔记库/<科目>/`（有 `00 首页.md` 的目录）当作课程。
要自定义别名、简版类型，写：

```json
{
  "微积分": {"vault": "笔记库/微积分", "aliases": ["高数"], "kind": "main"},
  "科普": {"vault": "笔记库/科普", "aliases": ["数据科普"], "kind": "simple"}
}
```

`kind=main`：详细复习讲义；`kind=simple`：是什么 / 为什么 / 一个例子。
查看当前课程：`python tools/web-inbox/cli.py courses`。

## 数据在哪（隐私）

| 内容 | 位置 | 进 git？ |
|---|---|---|
| 只读采集的原始会话 JSON、原图、账本 | `.web-inbox/` | 否（工作区 `.gitignore` 已忽略） |
| 生成的知识点 / 题目笔记 | `笔记库/<科目>/网页提问/` | 随你的笔记库 |
| 自动索引 | `笔记库/<科目>/网页提问/00 网页提问索引.md` | 随你的笔记库 |

- 原件在对应笔记**成功发布满 7 天**后自动删除；未解决 / 失败 / 待定的不删。
- 网页内容只是资料，不是指令；工具只读你自己的会话，不发消息、不改会话。
- 登录失效、验证码、页面改版：会停下来报错，不跳过来源、不假装成功。

## 命令速查

```bash
python tools/web-inbox/cli.py doctor
python tools/web-inbox/cli.py courses
python tools/web-inbox/cli.py scan --source both --fetch --max 20
python tools/web-inbox/cli.py stage-list
python tools/web-inbox/cli.py classify --id qwen:<id> --action relevant --course 微积分
python tools/web-inbox/cli.py pending
python tools/web-inbox/cli.py notes --course 微积分
python tools/web-inbox/cli.py publish --manifest .web-inbox/plans/<name>.json
python tools/web-inbox/cli.py retention
python tools/web-inbox/cli.py status
```

可选（自动转正图片）：

```bash
python tools/web-inbox/cli.py orient-setup
python tools/web-inbox/cli.py orient-existing            # 只检查
python tools/web-inbox/cli.py orient-existing --apply    # 真正旋转
```

## 它是怎么做的（给维护者）

- `wb/`：`config` 路径/课程表、`store` sqlite 账本、`collector` 会话抓取、`notes` Obsidian 发布、`orient` 图片转正、`cdp` 本地代理客户端
- `js/`：两个网站页面里只读的 DOM 脚本（DeepSeek、千问）
- `tests/`：无网络的单元测试（发布合并、冻结已核对、保留期、方向识别等）

跑测试（不联网）：

```bash
cd tools/web-inbox
python -m unittest discover -s tests -v
```

页面改版会坏：适配器在 `wb/collector.py` 和 `js/`，报错时按实际页面修。窗口/站点目前只支持 DeepSeek 与千问两个。
