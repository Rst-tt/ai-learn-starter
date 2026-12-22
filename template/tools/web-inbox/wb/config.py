"""Paths and small shared helpers for the web-question inbox."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


try:
    TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # Windows Python may not ship the IANA tzdata package.
    # Shanghai has no DST since 1991; a fixed +08:00 zone is exact here.
    TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")
TOOL_DIR = Path(__file__).resolve().parents[1]
WORKSPACE = Path(os.environ.get("WEB_INBOX_WORKSPACE", str(TOOL_DIR.parents[1]))).resolve()
DATA_DIR = Path(os.environ.get("WEB_INBOX_HOME", str(WORKSPACE / ".web-inbox"))).resolve()
RAW_DIR = DATA_DIR / "raw"
STAGING_DIR = DATA_DIR / "staging"
PLAN_DIR = DATA_DIR / "plans"
LOG_DIR = DATA_DIR / "logs"
DB_PATH = DATA_DIR / "inbox.sqlite3"
COURSES_PATH = Path(os.environ.get("WEB_INBOX_COURSES", str(TOOL_DIR / "courses.json")))
JS_DIR = TOOL_DIR / "js"
SKILL_SOURCE = TOOL_DIR / "SKILL.md"

RETENTION_DAYS = 7
INITIAL_BACKFILL_HOURS = 72
DEFAULT_MAX_CANDIDATES = 20


def now() -> datetime:
    return datetime.now(TZ)


def iso(dt: datetime | None = None) -> str:
    return (dt or now()).astimezone(TZ).isoformat(timespec="seconds")


def epoch_ms(dt: datetime | None = None) -> int:
    return int((dt or now()).timestamp() * 1000)


def from_epoch_ms(value: int | float | None) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(float(value) / 1000, tz=TZ)
    except (ValueError, OSError, OverflowError):
        return None


def ensure_dirs() -> None:
    for path in (DATA_DIR, RAW_DIR, STAGING_DIR, PLAN_DIR, LOG_DIR):
        path.mkdir(parents=True, exist_ok=True)


def _auto_courses() -> dict[str, dict]:
    """从 笔记库/<科目>/ 自动生成课程表（courses.json 为空或不存在时用）。"""
    out: dict[str, dict] = {}
    vault_root = WORKSPACE / "笔记库"
    if not vault_root.is_dir():
        return out
    for p in sorted(vault_root.iterdir(), key=lambda x: x.name):
        if p.is_dir() and not p.name.startswith(".") and (p / "00 首页.md").exists():
            out[p.name] = {
                "vault": str(p.resolve()),
                "aliases": [p.name],
                "kind": "main",
                "notes": "详细：定义、结论、推导、例子、易错点",
            }
    return out


def load_courses() -> dict[str, dict]:
    """课程表：优先 tools/web-inbox/courses.json；空对象或不存在时用 笔记库/ 自动发现。

    courses.json 字段（可选，覆盖时用）::

        {"微积分": {"vault": "笔记库/微积分", "aliases": ["高数"], "kind": "main"}}
    """
    if COURSES_PATH.exists():
        try:
            data = json.loads(COURSES_PATH.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ValueError(f"courses.json 读不了：{exc}") from exc
        if data:
            return data
    return _auto_courses()


def resolve_course(name: str) -> tuple[str, dict] | None:
    """Return the canonical course and its config using a name or alias."""
    wanted = name.strip()
    for course, cfg in load_courses().items():
        if wanted == course or wanted in cfg.get("aliases", []):
            return course, cfg
    return None


def vault_for(course: str) -> Path:
    courses = load_courses()
    if course not in courses:
        raise ValueError(f"unknown or unsupported course: {course}")
    return Path(courses[course]["vault"])


def slugify_title(title: str, max_len: int = 54) -> str:
    """Filesystem-safe Chinese-friendly file title."""
    bad = '<>:"/\\|?*'
    out = ''.join(' ' if ch in bad or ord(ch) < 32 else ch for ch in title).strip()
    out = ' '.join(out.split()).rstrip('. ')
    if not out:
        out = '未命名'
    return out[:max_len].rstrip('. ')
