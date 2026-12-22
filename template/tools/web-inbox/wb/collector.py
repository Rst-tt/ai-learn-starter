"""Read-only collection of the user's own DeepSeek/Qwen web sessions."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import re
import shutil
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import cdp, config, store


SITE_HOME = {
    "deepseek": "https://chat.deepseek.com/",
    "qwen": "https://www.qianwen.com/",
}
SITE_LABEL = {"deepseek": "DeepSeek", "qwen": "千问"}


class CollectError(RuntimeError):
    pass


def _read_js(name: str) -> str:
    return (config.JS_DIR / name).read_text(encoding="utf-8")


def _parse_eval(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    if isinstance(value, dict) and "__error" in value:
        raise CollectError(value.get("__error") + "\n" + value.get("__stack", ""))
    return value


def _eval(target: str, code: str, timeout: float = 90.0) -> Any:
    try:
        return _parse_eval(cdp.eval_js(target, code, timeout=timeout))
    except cdp.CdpError as exc:
        raise CollectError(str(exc)) from exc


def _check_health() -> dict:
    try:
        h = cdp.health()
    except cdp.CdpError as exc:
        raise CollectError(str(exc)) from exc
    if not h.get("connected"):
        raise CollectError("web-access 未连接到 Edge；请打开 Edge，按 web-access 的提示确认远程调试已允许")
    return h


def scan(source: str) -> list[dict]:
    """Return the complete account session index (newest first), read-only."""
    _check_health()
    if source not in SITE_HOME:
        raise CollectError(f"不支持的来源：{source}")
    target = cdp.new_tab(SITE_HOME[source])
    try:
        if source == "qwen":
            cdp.wait_for(
                target,
                "!!document.querySelector('.sider-scrollbar [data-session-id], [data-session-id][data-session-switch-target=\"normal\"]')",
                timeout=25,
            )
            data = _eval(target, _read_js("qw_history.js"))
        else:
            cdp.wait_for(target, "document.querySelectorAll('a[href^=\"/a/chat/s/\"]').length > 0 || !!localStorage.getItem('userToken')", timeout=25)
            time.sleep(1.0)
            data = _eval(target, _read_js("ds_history.js"))
            if not data.get("items"):
                # A logged-out page often shows an empty list. Never try to bypass that.
                body = _eval(target, "document.body.innerText.slice(0,500)")
                if "登录" in str(body) or "Log in" in str(body):
                    raise CollectError(f"{SITE_LABEL[source]} 未登录或登录已失效，请先在 Edge 中登录后重试")
        items = []
        seen = set()
        for it in data.get("items", []):
            rid = str(it.get("id") or "")
            if not rid or rid in seen:
                continue
            seen.add(rid)
            items.append({
                "source": source, "remote_id": rid, "url": it.get("url") or "",
                "title": (it.get("title") or "").strip(), "updated_at": it.get("updated_at"),
                "updated_hint": it.get("bucket") or "",
                "first_seen": config.iso(), "last_seen": config.iso(),
            })
        previous = {it["remote_id"]: store.row_dict(store.get_session(source, it["remote_id"])) for it in items}
        for meta in items:
            store.upsert_session_meta(meta)
            prev = previous.get(meta["remote_id"])
            if (
                prev and prev.get("updated_at") and meta.get("updated_at")
                and meta["updated_at"] > prev["updated_at"]
                and prev.get("status") in {"relevant", "uncertain"}
            ):
                with store.db() as con:
                    con.execute(
                        "UPDATE sessions SET status='changed', last_error=NULL WHERE source=? AND remote_id=?",
                        (source, meta["remote_id"]),
                    )
        items.sort(key=lambda x: (x["updated_at"] or 0), reverse=True)
        return items
    finally:
        try:
            cdp.close_tab(target)
        except Exception:
            pass


def _snapshot_ds(target: str) -> dict:
    return _eval(target, _read_js("ds_snapshot.js"))


def _snapshot_qw(target: str) -> dict:
    return _eval(target, _read_js("qw_snapshot.js"))


def _set_scroll(target: str, source: str, value: int) -> dict:
    if source == "qwen":
        js = f"""(()=>{{const c=document.querySelector('#message-list-scroller'); if(!c)return JSON.stringify({{missing:true}}); c.scrollTop={int(value)}; c.dispatchEvent(new Event('scroll',{{bubbles:true}})); return JSON.stringify({{top:c.scrollTop,height:c.scrollHeight,client:c.clientHeight}});}})()"""
    else:
        js = f"""(()=>{{const v=document.querySelector('.ds-virtual-list'); let c=v; while(c&&!(c.scrollHeight>c.clientHeight+5))c=c.parentElement; if(!c)return JSON.stringify({{missing:true}}); c.scrollTop={int(value)}; c.dispatchEvent(new Event('scroll',{{bubbles:true}})); return JSON.stringify({{top:c.scrollTop,height:c.scrollHeight,client:c.clientHeight}});}})()"""
    return _eval(target, js)


def _merge_images(old: list[dict], new: list[dict]) -> list[dict]:
    by_src = {im.get("src"): im for im in old if im.get("src")}
    for im in new:
        if im.get("src"):
            by_src[im["src"]] = im
    # Preserve the in-page order from whichever snapshot has the most images.
    pool = new if len(new) >= len(old) else old
    ordered, seen = [], set()
    for im in pool + old + new:
        src = im.get("src")
        if src and src not in seen:
            seen.add(src)
            ordered.append(by_src[src])
    return ordered


def _walk_scrolls(target: str, source: str, snapshot_fn, max_steps: int = 80) -> tuple[dict, int, int]:
    snap = snapshot_fn(target)
    scroll = snap.get("scroll")
    if not scroll:
        raise CollectError(f"{SITE_LABEL[source]} 对话页没有找到滚动容器")
    height, client = int(scroll["height"]), max(1, int(scroll["client"]))
    step = max(320, int(client * 0.82))
    positions = list(range(0, height + step, step))
    if positions[-1] < height - client:
        positions.append(max(0, height - client))
    if len(positions) > max_steps:
        # Very long sessions: keep start/end and sample the middle rather than
        # browsing forever. The caller records the gap as an issue.
        keep = positions[: max_steps // 2] + positions[-(max_steps // 2):]
        positions = sorted(set(keep))
    for pos in positions:
        try:
            _set_scroll(target, source, pos)
        except CollectError:
            # A short chat may finish loading after the first measurement.
            time.sleep(0.8)
            _set_scroll(target, source, pos)
        time.sleep(0.48)
        # A DevTools screenshot forces Edge to paint a hidden background tab.
        # Without a paint DeepSeek leaves virtualized messages/files unloaded.
        try:
            cdp.screenshot(target, str(config.DATA_DIR / ".wake.jpg"), fmt="jpeg")
        except Exception:
            pass
        s = snapshot_fn(target)
        yield s


def extract_deepseek(target: str, meta: dict | None = None) -> dict:
    time.sleep(2.0)
    # First jump to the top and give the virtual list time to mount/measure.
    _set_scroll(target, "deepseek", 0)
    time.sleep(2.2)
    items: dict[str, dict] = {}
    order: list[str] = []
    first = _snapshot_ds(target)
    try:
        positions_data = list(_walk_scrolls(target, "deepseek", _snapshot_ds))
    except CollectError:
        positions_data = [first]
    for snap in positions_data:
        for item in snap.get("items", []):
            key = str(item.get("key"))
            if key not in items:
                items[key] = item
                order.append(key)
                continue
            cur = items[key]
            if len(item.get("markdown", "")) > len(cur.get("markdown", "")):
                cur["markdown"] = item["markdown"]
            cur["images"] = _merge_images(cur.get("images", []), item.get("images", []))
            cur["complete"] = bool(cur.get("complete") or item.get("complete"))
    def sort_key(k: str):
        return (0, int(k)) if str(k).isdigit() else (1, order.index(k) if k in order else 9999)
    ordered = [items[k] for k in sorted(items, key=sort_key)]
    messages, issues = [], []
    for it in ordered:
        role = it["role"]
        text = (it.get("markdown") or "").strip()
        images = it.get("images") or []
        if role == "assistant":
            if not text:
                issues.append(f"助手消息 {it.get('key')} 没有正文，可能仍在生成或页面未加载完整")
                continue
            messages.append({"role": "assistant", "markdown": text, "images": images})
        else:
            if not text and not images:
                issues.append(f"用户消息 {it.get('key')} 为空（可能是未加载的图片或非文本内容）")
                continue
            if text or images:
                messages.append({"role": "user", "markdown": text, "images": images})
    return {"messages": messages, "issues": issues, "page_title": first.get("title", ""), "page_url": first.get("url", "")}


def extract_qwen(target: str, meta: dict | None = None) -> dict:
    time.sleep(2.2)
    rounds: dict[str, dict] = {}
    order: list[str] = []
    first = _snapshot_qw(target)
    try:
        snaps = list(_walk_scrolls(target, "qwen", _snapshot_qw))
    except CollectError:
        snaps = [first]
    for snap in snaps:
        for r in snap.get("rounds", []):
            rid = str(r.get("id"))
            if rid not in rounds:
                rounds[rid] = r
                order.append(rid)
                continue
            cur = rounds[rid]
            for side in ("question", "answer"):
                old_len = len(cur[side].get("markdown", ""))
                new_len = len(r[side].get("markdown", ""))
                if new_len > old_len:
                    cur[side]["markdown"] = r[side]["markdown"]
                cur[side]["images"] = _merge_images(cur[side].get("images", []), r[side].get("images", []))
                cur[side]["image_slots"] = max(int(cur[side].get("image_slots") or 0), int(r[side].get("image_slots") or 0))
                if new_len > old_len or (new_len == old_len and new_len > 0 and not r[side].get("incomplete")):
                    cur[side]["incomplete"] = bool(r[side].get("incomplete"))
    ordered = sorted(rounds.values(), key=lambda r: (r.get("pos") or 0, order.index(str(r.get("id")))))
    messages, issues = [], []
    timestamps = []
    for r in ordered:
        rid = r.get("id")
        if r.get("pos"):
            timestamps.append(int(r["pos"]))
        q, a = r.get("question") or {}, r.get("answer") or {}
        qtext, qimgs = (q.get("markdown") or "").strip(), q.get("images") or []
        if qtext or qimgs:
            messages.append({"role": "user", "markdown": qtext, "images": qimgs, "remote_round": rid, "timestamp_ms": r.get("pos")})
        if int(q.get("image_slots") or 0) > len(qimgs):
            issues.append(f"提问 {rid} 有 {q.get('image_slots')} 张图片位，只加载到 {len(qimgs)} 张")
        atext, aimgs = (a.get("markdown") or "").strip(), a.get("images") or []
        if atext or aimgs:
            messages.append({"role": "assistant", "markdown": atext, "images": aimgs, "remote_round": rid, "incomplete": bool(a.get("incomplete")) or not atext})
        explicitly_stopped = "这条消息已停止" in atext or "已停止生成" in atext
        if explicitly_stopped or not atext:
            issues.append(f"回答 {rid} 不完整（页面显示停止或未生成正文）")
        if int(a.get("image_slots") or 0) > len(aimgs):
            issues.append(f"回答 {rid} 的图片没有全部加载")
    # An image-only question whose image never loaded leaves no user message at all.
    if not messages:
        raise CollectError(f"{SITE_LABEL['qwen']} 对话页没有读到任何消息（可能未登录、仍在加载或页面已改版）")
    return {
        "messages": messages, "issues": issues, "page_title": first.get("title", ""),
        "page_url": first.get("url", ""), "first_message_ms": min(timestamps) if timestamps else None,
        "last_message_ms": max(timestamps) if timestamps else None,
    }


def _guess_ext(data: bytes, content_type: str, url: str) -> str:
    ct = (content_type or '').lower()
    if 'png' in ct or data[:8] == b'\x89PNG\r\n\x1a\n':
        return '.png'
    if 'webp' in ct or (data[:4] == b'RIFF' and data[8:12] == b'WEBP'):
        return '.webp'
    if 'gif' in ct or data[:3] == b'GIF':
        return '.gif'
    if 'jpeg' in ct or 'jpg' in ct or data[:2] == b'\xff\xd8':
        return '.jpg'
    suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
    return suffix if suffix in {'.png', '.jpg', '.jpeg', '.webp', '.gif'} else '.bin'


def _download(url: str, referer: str) -> tuple[bytes, str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 Edg/131.0",
        "Referer": referer or "",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=45) as resp:
        ctype = resp.headers.get("Content-Type", "")
        data = resp.read(40 * 1024 * 1024 + 1)
        if len(data) > 40 * 1024 * 1024:
            raise CollectError("单张图片超过 40MB，未下载")
        return data, ctype


def _save_images(capture: dict, directory: Path) -> dict:
    saved_errors = []
    counter = 0
    url_to_file: dict[str, str] = {}
    for msg in capture.get("messages", []):
        new_images = []
        for im in msg.get("images", []):
            src = im.get("src") or ''
            if not src:
                continue
            if src in url_to_file:
                fname = url_to_file[src]
            else:
                try:
                    data, ctype = _download(src, capture.get("url") or "")
                    ext = _guess_ext(data, ctype, src)
                    if ext == '.bin':
                        raise CollectError("返回内容不是可识别的图片")
                    counter += 1
                    fname = f"img_{counter:02d}{ext}"
                    (directory / fname).write_bytes(data)
                    url_to_file[src] = fname
                except Exception as exc:
                    saved_errors.append(f"图片下载失败：{type(exc).__name__}: {str(exc)[:180]}")
                    new_images.append({"file": None, "alt": im.get("alt", ""), "width": im.get("width", 0), "height": im.get("height", 0), "error": str(exc)[:180]})
                    continue
            new_images.append({"file": fname, "alt": im.get("alt", ""), "width": im.get("width", 0), "height": im.get("height", 0)})
        msg["images"] = new_images
    if saved_errors:
        capture.setdefault("issues", []).extend(saved_errors)
    capture["image_count"] = counter
    return capture


def _content_hash(messages: list[dict]) -> str:
    canonical = []
    for m in messages:
        canonical.append({
            "role": m.get("role"),
            "markdown": m.get("markdown", ""),
            "images": [im.get("alt", "") for im in m.get("images", [])],
        })
    return hashlib.sha256(json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def capture(source: str, remote_id: str, *, url: str | None = None, meta: dict | None = None) -> dict:
    """Fetch one conversation into staging. No note is written here."""
    if source not in SITE_HOME:
        raise CollectError(f"不支持的来源：{source}")
    session = store.row_dict(store.get_session(source, remote_id)) or {}
    url = url or (session.get("url") if session else None)
    if not url:
        if source == "deepseek":
            url = f"https://chat.deepseek.com/a/chat/s/{remote_id}"
        else:
            url = f"https://www.qianwen.com/chat/{remote_id}"
    _check_health()
    target = cdp.new_tab(url)
    try:
        if source == "qwen":
            cdp.wait_for(target, "document.querySelectorAll('.chat-round').length > 0", timeout=30)
            deadline = time.time() + 25
            while time.time() < deadline:
                try:
                    cdp.screenshot(target, str(config.DATA_DIR / ".wake.jpg"), fmt="jpeg")
                except Exception:
                    pass
                ready = _eval(target, "document.querySelectorAll('.chat-round .qk-markdown').length > 0 || /这条消息已停止/.test(document.body.innerText)")
                if ready:
                    break
                time.sleep(0.8)
            time.sleep(1.0)
            body = _eval(target, "document.body.innerText.slice(0,800)")
            if "登录" in body and not cdp.eval_js(target, "document.querySelectorAll('.chat-round').length > 0"):
                raise CollectError("千问未登录或登录已失效，请先在 Edge 中登录")
            data = extract_qwen(target, meta or {})
        else:
            cdp.wait_for(target, "document.querySelectorAll('.ds-virtual-list-visible-items > [data-virtual-list-item-key]').length > 0", timeout=30)
            deadline = time.time() + 30
            while time.time() < deadline:
                try:
                    cdp.screenshot(target, str(config.DATA_DIR / ".wake.jpg"), fmt="jpeg")
                except Exception:
                    pass
                ready = _eval(target, "document.querySelectorAll('.ds-assistant-message-main-content').length > 0")
                if ready:
                    break
                time.sleep(0.8)
            time.sleep(1.2)
            data = extract_deepseek(target, meta or {})
    finally:
        try:
            cdp.close_tab(target)
        except Exception:
            pass
    if not data.get("messages"):
        raise CollectError(f"{SITE_LABEL[source]} 会话没有可保存的正文")
    content_hash = _content_hash(data["messages"])
    capture_id = "cap-" + hashlib.sha256(f"{source}|{remote_id}|{content_hash}".encode()).hexdigest()[:16]
    ensure = store.ensure_dirs if hasattr(store, "ensure_dirs") else config.ensure_dirs
    ensure()
    stage_dir = config.STAGING_DIR / f"{source}-{remote_id}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)
    capture_doc = {
        "schema": 1,
        "capture_id": capture_id,
        "source": source,
        "remote_id": remote_id,
        "title": (meta or {}).get("title") or session.get("title") or data.get("page_title") or "未命名会话",
        "url": data.get("page_url") or url,
        "captured_at": config.iso(),
        "updated_at_remote": (meta or {}).get("updated_at") or session.get("updated_at"),
        "first_message_ms": data.get("first_message_ms"),
        "last_message_ms": data.get("last_message_ms"),
        "content_hash": content_hash,
        "messages": data["messages"],
        "issues": data.get("issues", []),
        "complete": len(data.get("issues", [])) == 0,
    }
    _save_images(capture_doc, stage_dir)
    # Download failures don't mean the text isn't useful, but keep the issue visible.
    capture_doc["complete"] = len(capture_doc.get("issues", [])) == 0
    (stage_dir / "capture.json").write_text(json.dumps(capture_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    with store.db() as con:
        con.execute(
            """UPDATE sessions SET status='staged', staging_dir=?, last_hash=?, last_error=NULL, course=NULL,
                   reason=NULL WHERE source=? AND remote_id=?""",
            (str(stage_dir), content_hash, source, remote_id),
        )
    return capture_doc


def promote(source: str, remote_id: str, *, course: str | None, classification: str) -> str:
    """Move a staged capture into protected local raw storage."""
    row = store.get_session(source, remote_id)
    if not row or not row["staging_dir"]:
        raise CollectError("没有待归档的暂存会话，请先抓取")
    stage_dir = Path(row["staging_dir"]).resolve()
    staging_root = config.STAGING_DIR.resolve()
    if staging_root not in stage_dir.parents:
        raise CollectError("staging 路径不在本工具目录内，拒绝移动")
    doc = json.loads((stage_dir / "capture.json").read_text(encoding="utf-8"))
    cid = doc["capture_id"]
    raw_dir = config.RAW_DIR / cid
    if not raw_dir.exists():
        shutil.move(str(stage_dir), str(raw_dir))
    else:
        shutil.rmtree(stage_dir)
    raw_doc = json.loads((raw_dir / "capture.json").read_text(encoding="utf-8"))
    raw_doc["raw_dir"] = str(raw_dir)
    raw_doc["notes_rel"] = []
    (raw_dir / "capture.json").write_text(json.dumps(raw_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    with store.db() as con:
        con.execute(
            """INSERT INTO captures(id,source,remote_id,title,url,captured_at,content_hash,raw_dir,image_count,complete,issues,class_status,notes_status)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?, 'pending')
               ON CONFLICT(id) DO UPDATE SET raw_dir=excluded.raw_dir, image_count=excluded.image_count,
                   complete=excluded.complete, issues=excluded.issues, class_status=excluded.class_status""",
            (cid, source, remote_id, raw_doc.get("title"), raw_doc.get("url"), raw_doc.get("captured_at"), doc["content_hash"], str(raw_dir), int(raw_doc.get("image_count", 0)), 1 if raw_doc.get("complete") else 0, json.dumps(raw_doc.get("issues", []), ensure_ascii=False), classification),
        )
        con.execute(
            """UPDATE sessions SET status=?, course=?, staging_dir=NULL, last_capture_id=?, last_hash=?, last_error=NULL
               WHERE source=? AND remote_id=?""",
            (classification, course, cid, doc["content_hash"], source, remote_id),
        )
    return cid


def discard_stage(source: str, remote_id: str, *, reason: str = "") -> None:
    row = store.get_session(source, remote_id)
    if row and row["staging_dir"]:
        stage_dir = Path(row["staging_dir"]).resolve()
        if config.STAGING_DIR.resolve() in stage_dir.parents and stage_dir.exists():
            shutil.rmtree(stage_dir)
    with store.db() as con:
        con.execute(
            "UPDATE sessions SET status='ignored', staging_dir=NULL, course=NULL, reason=?, last_error=NULL WHERE source=? AND remote_id=?",
            (reason, source, remote_id),
        )
