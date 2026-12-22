#!/usr/bin/env python3
"""Command line entry point for the nightly web-question inbox."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wb import cdp, collector, config, notes, orient, store  # noqa: E402


def out(obj: Any) -> None:
    if isinstance(obj, str):
        print(obj)
    else:
        print(json.dumps(obj, ensure_ascii=False, indent=2))


def parse_sid(value: str) -> tuple[str, str]:
    if ":" in value:
        source, rid = value.split(":", 1)
    else:
        raise SystemExit("会话编号要写成 source:remote_id，例如 deepseek:<uuid> 或 qwen:<id>")
    if source not in collector.SITE_HOME:
        raise SystemExit(f"不支持的来源：{source}")
    return source, rid


def _session_brief(row: dict) -> dict:
    return {k: row.get(k) for k in (
        "source", "remote_id", "title", "url", "updated_at", "updated_hint", "status", "course", "reason", "last_error"
    )}


def cmd_doctor(_args) -> int:
    result: dict[str, Any] = {
        "data_dir": str(config.DATA_DIR), "ok": True, "courses": {},
        "orientation": {"available": orient.available()},
    }
    for course, cfg in config.load_courses().items():
        vault = Path(cfg["vault"])
        result["courses"][course] = {"vault": str(vault), "exists": vault.exists(), "kind": cfg.get("kind")}
    try:
        h = cdp.health()
        result["cdp"] = {"connected": bool(h.get("connected")), "browser": h.get("browser", {}).get("label") if isinstance(h.get("browser"), dict) else h.get("browser")}
        if not h.get("connected"):
            result["ok"] = False
    except Exception as exc:
        result["ok"] = False
        result["cdp_error"] = str(exc)
    out(result)
    return 0 if result["ok"] else 2


def cmd_courses(_args) -> int:
    """列出当前认可的科目（courses.json 或 笔记库/ 自动发现）。"""
    items = []
    for name, cfg in config.load_courses().items():
        vault = Path(cfg.get("vault", ""))
        items.append({
            "course": name,
            "vault": str(vault),
            "exists": vault.exists(),
            "kind": cfg.get("kind", "main"),
            "aliases": cfg.get("aliases", []),
        })
    out({"courses": items, "source": str(config.COURSES_PATH), "used_auto_discovery": not (
        config.COURSES_PATH.exists() and bool(json.loads(config.COURSES_PATH.read_text(encoding="utf-8") or "{}"))
    )})
    return 0


def cmd_scan(args) -> int:
    config.ensure_dirs()
    sources = ["deepseek", "qwen"] if args.source == "both" else [args.source]
    first = store.kv_get("initial_backfill_done") != "1"
    hours = args.hours if args.hours is not None else config.INITIAL_BACKFILL_HOURS
    cutoff_ms = config.epoch_ms(config.now() - timedelta(hours=hours))
    scanned: dict[str, Any] = {}
    for source in sources:
        try:
            items = collector.scan(source)
            scanned[source] = {"ok": True, "count": len(items)}
        except Exception as exc:
            scanned[source] = {"ok": False, "error": str(exc)}
    # On the very first full scan, older conversations outside the backfill
    # window are parked as skipped; otherwise they would be picked up as "new"
    # on the next run.
    if first and set(sources) == {"deepseek", "qwen"} and all(scanned[s]["ok"] for s in sources):
        with store.db() as con:
            rows = con.execute("SELECT source,remote_id,updated_at,status,updated_hint FROM sessions WHERE status IN ('new','changed')").fetchall()
            skipped = 0
            for r in rows:
                recent = r["updated_at"] is not None and int(r["updated_at"]) >= cutoff_ms
                if r["updated_at"] is None:
                    hint = r["updated_hint"] or ""
                    recent = any(k in hint for k in ("刚刚", "分钟前", "小时前", "今天", "昨天"))
                if not recent:
                    con.execute(
                        "UPDATE sessions SET status='skipped_old', reason=? WHERE source=? AND remote_id=?",
                        (f"早于首次 {hours} 小时回填窗口", r["source"], r["remote_id"]),
                    )
                    skipped += 1
        store.kv_set("initial_backfill_done", "1")
        store.kv_set("initial_backfill_at", config.iso())
        store.kv_set("initial_backfill_hours", str(hours))
    elif first and not all(scanned[s]["ok"] for s in sources):
        scanned["note"] = "首次扫描尚未完成，回填游标未推进；下一次仍按初始窗口处理。"
    with store.db() as con:
        rows = con.execute("SELECT * FROM sessions WHERE status IN ('new','changed') ORDER BY COALESCE(updated_at,0) DESC, title").fetchall()
    candidates = [dict(r) for r in rows]
    for c in candidates:
        c["id"] = f"{c['source']}:{c['remote_id']}"
    # Only cap work, not discovery: remaining candidates stay in the ledger.
    if args.max is not None:
        candidates = candidates[: args.max]
    result: dict[str, Any] = {"scanned": scanned, "cutoff_ms": cutoff_ms if first else None, "candidates": [{k: c.get(k) for k in ("id", "source", "title", "updated_at", "status", "updated_hint")} for c in candidates]}
    if args.fetch:
        fetched, failed = [], []
        for c in candidates:
            try:
                doc = collector.capture(c["source"], c["remote_id"], url=c.get("url"), meta={"title": c.get("title"), "updated_at": c.get("updated_at")})
                fetched.append({"source": c["source"], "remote_id": c["remote_id"], "capture_id": doc["capture_id"], "title": c.get("title"), "messages": len(doc["messages"]), "images": doc["image_count"], "issues": doc.get("issues", [])})
            except Exception as exc:
                failed.append({"source": c["source"], "remote_id": c["remote_id"], "title": c.get("title"), "error": str(exc)})
                with store.db() as con:
                    con.execute("UPDATE sessions SET last_error=? WHERE source=? AND remote_id=?", (str(exc)[:1500], c["source"], c["remote_id"]))
            time.sleep(0.8)
        result["fetched"] = fetched
        result["failed"] = failed
    out(result)
    return 0 if all(v.get("ok") for k, v in scanned.items() if isinstance(v, dict)) else 2


def stage_list() -> list[dict]:
    with store.db() as con:
        rows = con.execute("SELECT * FROM sessions WHERE status='staged' ORDER BY source,title").fetchall()
    result = []
    for row in rows:
        if not row["staging_dir"]:
            continue
        p = Path(row["staging_dir"]) / "capture.json"
        if not p.exists():
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        first_user = next((m.get("markdown", "") for m in doc.get("messages", []) if m.get("role") == "user"), "")
        first_assistant = next((m.get("markdown", "") for m in doc.get("messages", []) if m.get("role") == "assistant"), "")
        result.append({
            "id": f"{row['source']}:{row['remote_id']}", "capture_id": doc.get("capture_id"), "source": row["source"],
            "remote_id": row["remote_id"], "title": doc.get("title") or row["title"],
            "message_count": len(doc.get("messages", [])), "image_count": doc.get("image_count", 0),
            "capture_path": str(p), "directory": str(p.parent), "issues": doc.get("issues", []),
            "preview_user": first_user[:350], "preview_assistant": first_assistant[:500],
        })
    return result


def cmd_stage_list(_args) -> int:
    out({"staged": stage_list()})
    return 0


def cmd_show_capture(args) -> int:
    cap = store.capture_by_id(args.capture_id)
    if not cap:
        row = None
        if args.session:
            src, rid = parse_sid(args.session)
            row = store.latest_capture(src, rid)
        if row:
            cap = row
        else:
            found = None
            for s in stage_list():
                if s["capture_id"] == args.capture_id or s["id"] == args.session:
                    found = s
                    break
            if found:
                print((Path(found["capture_path"])).read_text(encoding="utf-8"))
                return 0
            raise SystemExit("找不到该 capture")
    raw = Path(cap["raw_dir"]) / "capture.json"
    print(raw.read_text(encoding="utf-8"))
    return 0


def cmd_classify(args) -> int:
    source, rid = parse_sid(args.session_id)
    row = store.get_session(source, rid)
    if not row:
        raise SystemExit("账本中没有这个会话，请先 scan")
    action = args.action
    if action == "ignored":
        if row["status"] == "staged":
            collector.discard_stage(source, rid, reason=args.reason or "与指定课程无关")
        else:
            with store.db() as con:
                con.execute("UPDATE sessions SET status='ignored', reason=? WHERE source=? AND remote_id=?", (args.reason or "与指定课程无关", source, rid))
        out({"ok": True, "id": f"{source}:{rid}", "action": "ignored", "course": None})
        return 0
    if row["status"] == "staged":
        course = None
        canonical = None
        if action == "relevant":
            resolved = config.resolve_course(args.course or "")
            if not resolved:
                raise SystemExit(f"未知课程：{args.course!r}；可选：{', '.join(config.load_courses())}")
            canonical, cfg = resolved
            if cfg.get("kind") != "simple" and not Path(cfg["vault"]).exists():
                raise SystemExit(f"课程笔记库不存在：{cfg['vault']}")
            course = canonical
        elif action != "uncertain":
            raise SystemExit("action 只能是 relevant / uncertain / ignored")
        cid = collector.promote(source, rid, course=course, classification={"relevant": "relevant", "uncertain": "uncertain"}[action])
        out({"ok": True, "id": f"{source}:{rid}", "capture_id": cid, "action": action, "course": course})
        return 0
    # Reassigning an already archived uncertain conversation.
    if action == "relevant" and row["status"] == "uncertain":
        resolved = config.resolve_course(args.course or "")
        if not resolved:
            raise SystemExit(f"未知课程：{args.course!r}")
        canonical, cfg = resolved
        if cfg.get("kind") != "simple" and not Path(cfg["vault"]).exists():
            raise SystemExit(f"课程笔记库不存在：{cfg['vault']}")
        with store.db() as con:
            con.execute("UPDATE sessions SET status='archived', course=?, reason=? WHERE source=? AND remote_id=?", (canonical, args.reason or "", source, rid))
            if row["last_capture_id"]:
                con.execute("UPDATE captures SET class_status='relevant' WHERE id=?", (row["last_capture_id"],))
        out({"ok": True, "id": f"{source}:{rid}", "capture_id": row["last_capture_id"], "action": "assigned", "course": canonical})
        return 0
    raise SystemExit(f"当前状态 {row['status']} 不能执行 {action}")


def cmd_notes(args) -> int:
    course = None
    if args.course:
        resolved = config.resolve_course(args.course)
        course = resolved[0] if resolved else args.course
    rows = notes.list_notes(course=course, note_type=args.type)
    slim = []
    for n in rows:
        slim.append({k: n.get(k) for k in ("note_id", "course", "type", "title", "aliases", "chapter", "tags", "status", "rel_path", "updated_at", "sources")})
    out({"notes": slim})
    return 0


def cmd_pending(_args) -> int:
    with store.db() as con:
        rows = con.execute(
            """SELECT c.*, s.course AS course FROM captures c JOIN sessions s
               ON s.source=c.source AND s.remote_id=c.remote_id
               WHERE c.notes_status='pending' AND s.status='relevant'
               ORDER BY c.captured_at"""
        ).fetchall()
    out({"pending": [{
        "capture_id": r["id"], "source": r["source"], "remote_id": r["remote_id"], "course": r["course"],
        "title": r["title"], "captured_at": r["captured_at"], "raw_dir": r["raw_dir"],
        "message_count": len(json.loads((Path(r["raw_dir"]) / "capture.json").read_text(encoding="utf-8")).get("messages", [])) if r["raw_dir"] and (Path(r["raw_dir"]) / "capture.json").exists() else 0,
        "image_count": r["image_count"], "issues": store.json_field(r, "issues", []),
    } for r in rows]})
    return 0


def cmd_new_id(args) -> int:
    resolved = config.resolve_course(args.course)
    if not resolved:
        raise SystemExit(f"未知课程：{args.course}")
    if args.type not in notes.TYPE_LABEL:
        raise SystemExit("type 必须是 knowledge 或 problem")
    out({"note_id": notes.make_note_id(resolved[0], args.type, args.title)})
    return 0


def cmd_publish(args) -> int:
    path = Path(args.manifest)
    if not path.exists():
        raise SystemExit(f"manifest 不存在：{path}")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    result = notes.publish_manifest(manifest)
    out(result)
    return 0


def cmd_retention(args) -> int:
    days = args.days if args.days is not None else config.RETENTION_DAYS
    cutoff = config.now() - timedelta(days=days)
    removed = []
    with store.db() as con:
        rows = con.execute("SELECT * FROM captures WHERE notes_status='processed' AND notes_generated_at IS NOT NULL AND raw_dir IS NOT NULL").fetchall()
        for row in rows:
            try:
                generated = datetime.fromisoformat(row["notes_generated_at"])
                if generated.tzinfo is None:
                    generated = generated.replace(tzinfo=config.TZ)
            except ValueError:
                continue
            if generated > cutoff:
                continue
            raw_dir = Path(row["raw_dir"]).resolve()
            raw_root = config.RAW_DIR.resolve()
            if raw_root not in raw_dir.parents:
                continue
            if raw_dir.exists():
                shutil.rmtree(raw_dir)
            con.execute("UPDATE captures SET notes_status='expired', raw_dir=NULL WHERE id=?", (row["id"],))
            removed.append(row["id"])
        # Stale staging from an interrupted run never becomes an archive by itself.
        stale_cutoff = time.time() - 24 * 3600
        for row in con.execute("SELECT * FROM sessions WHERE status='staged'").fetchall():
            if row["staging_dir"] and Path(row["staging_dir"]).exists():
                mtime = Path(row["staging_dir"]).stat().st_mtime
                if mtime < stale_cutoff:
                    shutil.rmtree(row["staging_dir"], ignore_errors=True)
                    con.execute("UPDATE sessions SET status='failed', staging_dir=NULL, last_error='暂存超过 24 小时未归类，已清理' WHERE source=? AND remote_id=?", (row["source"], row["remote_id"]))
    out({"removed_raw": removed, "retention_days": days, "as_of": config.iso()})
    return 0


def cmd_orient_setup(_args) -> int:
    out(orient.setup_runtime())
    return 0


def cmd_orient_existing(args) -> int:
    """按文字方向自动转正网页提问附件里的横图（默认只检查，不写入）。"""
    course = None
    if args.course:
        resolved = config.resolve_course(args.course)
        if not resolved:
            raise SystemExit(f"未知课程：{args.course!r}")
        course = resolved[0]
    if not orient.enabled():
        raise SystemExit("方向识别已通过 WEB_INBOX_ORIENT=0 关闭")
    try:
        orient._runtime()
    except orient.OrientError as exc:
        raise SystemExit(str(exc))
    items = orient.discover_vault_images(course)
    if not items:
        out({"ok": True, "applied": bool(args.apply), "total": 0, "rotated": [], "uncertain": [], "failed": []})
        return 0
    if args.apply:
        tasks = [{"src": str(p), "dest": str(p)} for _c, p in items]
        results = orient.materialize(tasks)
    else:
        results = orient.detect([p for _c, p in items])

    report = []
    rotated, uncertain, failed = [], [], []
    by_course: dict[str, list[Path]] = {}
    for (cname, p), res in zip(items, results):
        entry = {
            "course": cname, "path": str(p),
            "rotation": res.get("rotation"),
            "status": res.get("status"),
            "written": res.get("written"),
            "axis": res.get("axis"),
            "gain": res.get("gain"),
            "best": res.get("best"),
            "other": res.get("other"),
            "warning": res.get("warning") or res.get("error"),
        }
        report.append(entry)
        if not res.get("ok"):
            failed.append(entry)
            continue
        if args.apply:
            if res.get("written") == "rotated":
                rotated.append(entry)
                by_course.setdefault(cname, []).append(p)
        else:
            if int(res.get("rotation") or 0) != 0:
                rotated.append(entry)
            elif res.get("status") == "uncertain":
                uncertain.append(entry)

    commits = {}
    if args.apply:
        courses_cfg = config.load_courses()
        for cname, paths in by_course.items():
            vault = Path(courses_cfg[cname]["vault"])
            commits[cname] = notes._commit_vault(vault, paths, f"网页提问：自动转正题目图片 {len(paths)} 张")

    out({
        "ok": not failed,
        "applied": bool(args.apply),
        "total": len(items),
        "rotated": rotated,
        "uncertain": uncertain,
        "failed": failed,
        "commits": commits,
        "details": report,
    })
    return 0 if not failed else 1


def cmd_status(_args) -> int:
    with store.db() as con:
        statuses = {r["status"]: r["n"] for r in con.execute("SELECT status,count(*) n FROM sessions GROUP BY status")}
        captures = {r["notes_status"]: r["n"] for r in con.execute("SELECT notes_status,count(*) n FROM captures GROUP BY notes_status")}
        note_count = con.execute("SELECT count(*) n FROM notes").fetchone()["n"]
    out({"sessions": statuses, "captures": captures, "notes": note_count, "initial_backfill_done": store.kv_get("initial_backfill_done") == "1"})
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="web-inbox")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("doctor", help="检查 Edge 连接与笔记库路径")
    s.set_defaults(func=cmd_doctor)
    s = sub.add_parser("courses", help="列出当前认可的科目（courses.json 或 笔记库/ 自动发现）")
    s.set_defaults(func=cmd_courses)
    s = sub.add_parser("scan", help="扫描新会话；首次只留下最近 72 小时")
    s.add_argument("--source", choices=["both", "deepseek", "qwen"], default="both")
    s.add_argument("--hours", type=int, default=None)
    s.add_argument("--max", type=int, default=None)
    s.add_argument("--fetch", action="store_true", help="把候选会话抓到暂存区")
    s.set_defaults(func=cmd_scan)
    s = sub.add_parser("stage-list", help="列出待归类的暂存原件")
    s.set_defaults(func=cmd_stage_list)
    s = sub.add_parser("show-capture", help="输出一份 capture JSON")
    s.add_argument("capture_id")
    s.add_argument("--session", help="source:remote_id，改用该会话最近一次 capture")
    s.set_defaults(func=cmd_show_capture)
    s = sub.add_parser("classify", help="归类暂存会话，或给待定会话指定课程")
    s.add_argument("--id", dest="session_id", required=True, help="source:remote_id")
    s.add_argument("--action", choices=["relevant", "uncertain", "ignored"], required=True)
    s.add_argument("--course")
    s.add_argument("--reason")
    s.set_defaults(func=cmd_classify)
    s = sub.add_parser("notes", help="列出已登记的网页知识点/题目笔记")
    s.add_argument("--course")
    s.add_argument("--type", choices=["knowledge", "problem"])
    s.set_defaults(func=cmd_notes)
    s = sub.add_parser("pending", help="列出已归类但还没生成笔记的原件")
    s.set_defaults(func=cmd_pending)
    s = sub.add_parser("new-id", help="根据课程、类型、标题计算稳定 note_id")
    s.add_argument("--course", required=True)
    s.add_argument("--type", required=True, choices=["knowledge", "problem"])
    s.add_argument("--title", required=True)
    s.set_defaults(func=cmd_new_id)
    s = sub.add_parser("publish", help="按 manifest 写入/合并笔记并更新索引")
    s.add_argument("--manifest", required=True)
    s.set_defaults(func=cmd_publish)
    s = sub.add_parser("retention", help="删除已成功整理超过 7 天的后台原件")
    s.add_argument("--days", type=int, default=None)
    s.set_defaults(func=cmd_retention)
    s = sub.add_parser("orient-setup", help="安装自动转正所需的 Pillow/RapidOCR 运行库（只需一次）")
    s.set_defaults(func=cmd_orient_setup)
    s = sub.add_parser("orient-existing", help="按文字方向检查/转正网页提问附件里的横图或倒图")
    s.add_argument("--apply", action="store_true", help="真正旋转并提交到各笔记库；不加只检查不写入")
    s.add_argument("--course", help="只处理某门课的笔记库")
    s.set_defaults(func=cmd_orient_existing)
    s = sub.add_parser("status", help="查看账本概况")
    s.set_defaults(func=cmd_status)
    return p


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    args = build_parser().parse_args()
    try:
        return int(args.func(args) or 0)
    except (collector.CollectError, notes.PublishError, SystemExit) as exc:
        if isinstance(exc, SystemExit):
            raise
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
