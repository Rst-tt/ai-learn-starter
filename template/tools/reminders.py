#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""没有 DSH automation 时用的「会话内提醒」（Claude Code / Codex / 桌面版都能用）。

思路：每次新会话开始，AI 先跑 `python tools/reminders.py check`；到点了就用一句话提醒。
它不是推送，也不会自己开工——学生回「整理提问」/「周复盘」才做。

    python tools/reminders.py check          # 看现在是否到点
    python tools/reminders.py check --json   # 机器可读
    python tools/reminders.py mark daily     # 今天已经整理/提醒过了
    python tools/reminders.py mark weekly    # 这周已经复盘过了
    python tools/reminders.py mark both
    python tools/reminders.py status

默认：每天 22:00 提醒「整理提问」；每周日 20:00 提醒「周复盘」。
状态存在工作区根的 .reminders.json（已放进 .gitignore）。
要改时间就改下面 DEFAULT（hours 用本地时间）。
"""

import argparse
import json
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / ".reminders.json"

DEFAULT = {
    "daily_time": "22:00",
    "weekly_time": "20:00",
    "weekly_weekday": 6,   # 0=Mon … 6=Sun
    "last_daily": None,    # YYYY-MM-DD
    "last_weekly": None,   # YYYY-MM-DD
}

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def load_state():
    existed = STATE.exists()
    state = dict(DEFAULT)
    if existed:
        try:
            state.update(json.loads(STATE.read_text(encoding="utf-8")))
        except Exception as exc:
            sys.exit(f"{STATE} 读不了：{exc}")
    return state, existed


def save_state(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def parse_hhmm(s):
    h, m = s.split(":")
    return time(int(h), int(m))


def last_scheduled(now, hhmm, weekday=None):
    """最近一次应该提醒的本地时刻（如果还没到今天的点，就算上一次的）。"""
    t = parse_hhmm(hhmm)
    if weekday is None:
        cand = datetime.combine(now.date(), t)
        if cand > now:
            cand -= timedelta(days=1)
        return cand
    days_back = (now.weekday() - weekday) % 7
    cand = datetime.combine(now.date() - timedelta(days=days_back), t)
    if cand > now:
        cand -= timedelta(days=7)
    return cand


def date_of(s):
    return date.fromisoformat(s) if s else None


def evaluate(now, state):
    d_sched = last_scheduled(now, state["daily_time"])
    w_sched = last_scheduled(now, state["weekly_time"], int(state["weekly_weekday"]))
    last_d = date_of(state.get("last_daily"))
    last_w = date_of(state.get("last_weekly"))
    return {
        "now": now.isoformat(timespec="minutes"),
        "daily": {
            "due": last_d is None or last_d < d_sched.date(),
            "last_done": state.get("last_daily"),
            "last_scheduled": d_sched.isoformat(timespec="minutes"),
            "hint": "该整理网页提问了。回复「整理提问」开始。",
        },
        "weekly": {
            "due": last_w is None or last_w < w_sched.date(),
            "last_done": state.get("last_weekly"),
            "last_scheduled": w_sched.isoformat(timespec="minutes"),
            "hint": "该做本周复习了。回复「周复盘」开始。",
        },
    }


def cmd_check(args):
    state, existed = load_state()
    now = datetime.now()
    if not existed:
        # 第一次用：以今天为基线，不立刻催（避免刚建好工作区就被提醒）
        state["last_daily"] = now.date().isoformat()
        state["last_weekly"] = now.date().isoformat()
        save_state(state)
    res = evaluate(now, state)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    any_due = False
    if res["daily"]["due"]:
        any_due = True
        print("⏰ " + res["daily"]["hint"])
    if res["weekly"]["due"]:
        any_due = True
        print("⏰ " + res["weekly"]["hint"])
    if not any_due:
        print("没有到期的提醒。")


def cmd_mark(args):
    state, _ = load_state()
    today = datetime.now().date().isoformat()
    if args.which in ("daily", "both"):
        state["last_daily"] = today
    if args.which in ("weekly", "both"):
        state["last_weekly"] = today
    save_state(state)
    print(f"已记录：{args.which} = {today}")


def cmd_status(_args):
    state, _ = load_state()
    print(json.dumps({k: state.get(k) for k in ("last_daily", "last_weekly", "daily_time", "weekly_time", "weekly_weekday")}, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(description="会话内提醒（不用定时任务）：check / mark / status")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="现在有没有到点的提醒")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("mark", help="记录今天已经做过（daily / weekly / both）")
    p.add_argument("which", choices=["daily", "weekly", "both"])
    p.set_defaults(func=cmd_mark)
    p = sub.add_parser("status", help="看上次做的时间")
    p.set_defaults(func=cmd_status)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
