"""Publish AI-written knowledge/problem drafts into Obsidian vaults."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from . import config, orient, store


AUTO_START = "<!-- web-inbox:auto:start -->"
AUTO_END = "<!-- web-inbox:auto:end -->"
LOG_START = "<!-- web-inbox:log:start -->"
LOG_END = "<!-- web-inbox:log:end -->"
USER_START = "<!-- web-inbox:user:start -->"
USER_END = "<!-- web-inbox:user:end -->"
SUPPLEMENT_MARK = "<!-- web-inbox:frozen-additions -->"

TYPE_LABEL = {"knowledge": "知识点", "problem": "题目"}


class PublishError(RuntimeError):
    pass


def normalized_title(title: str) -> str:
    return re.sub(r"[\s\-—–_:：,，。.!！?？()（）\[\]【】]+", "", title).lower()


def make_note_id(course: str, note_type: str, title: str) -> str:
    prefix = "k" if note_type == "knowledge" else "p"
    digest = hashlib.sha256(f"{course}|{note_type}|{normalized_title(title)}".encode("utf-8")).hexdigest()[:10]
    return f"{prefix}-{digest}"


def _safe_component(value: str, fallback: str = "文件") -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", value).strip(" .")
    return value[:80] or fallback


def _ensure_vault(course: str, cfg: dict) -> Path:
    vault = Path(cfg["vault"])
    if cfg.get("kind") == "simple":
        vault.mkdir(parents=True, exist_ok=True)
        (vault / ".obsidian").mkdir(exist_ok=True)
        home = vault / "00 首页.md"
        if not home.exists():
            home.write_text(
                "# datawhale科普\n\n"
                "平时了解 AI、编程和数据技术的科普笔记。\n\n"
                "- 这里的知识点是网页问答整理出的简版草稿，不是考试讲义。\n"
                "- 草稿在 `网页提问/`；原始网页会话只在本机后台保留 7 天。\n"
                "- 每个知识点尽量只说清：是什么、为什么、一个例子。\n",
                encoding="utf-8",
            )
    if not vault.exists():
        raise PublishError(f"笔记库目录不存在：{vault}")
    return vault


def _frontmatter(meta: dict[str, Any]) -> str:
    keys = [
        "web_inbox_id", "type", "course", "title", "aliases", "chapter", "tags",
        "status", "created", "updated", "sources",
    ]
    lines = ["---"]
    for key in keys:
        val = meta.get(key)
        if val is None or val == "" or val == []:
            continue
        lines.append(f"{key}: {json.dumps(val, ensure_ascii=False)}")
    lines.append("---")
    return "\n".join(lines)


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---"):
        return {}, text
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?", text, re.S)
    if not m:
        return {}, text
    result: dict[str, Any] = {}
    for line in m.group(1).splitlines():
        if ":" not in line or line.startswith((" ", "\t")):
            continue
        key, raw = line.split(":", 1)
        raw = raw.strip()
        try:
            result[key.strip()] = json.loads(raw)
        except json.JSONDecodeError:
            result[key.strip()] = raw.strip('"').strip("'")
    return result, text[m.end():]


def _sources_section(sources: list[dict]) -> str:
    lines = ["## 来源", ""]
    for s in sources:
        label = {"deepseek": "DeepSeek", "qwen": "千问"}.get(s.get("source"), s.get("source", "网页"))
        title = s.get("title") or "（无标题）"
        date = s.get("date") or s.get("captured_date") or ""
        url = s.get("url") or ""
        tail = f" · {date}" if date else ""
        if url:
            lines.append(f"- {label}《{title}》{tail} · [原会话]({url})")
        else:
            lines.append(f"- {label}《{title}》{tail}")
    lines.append("")
    return "\n".join(lines)


def _merge_sources(old: list[dict], new: list[dict]) -> list[dict]:
    out = {f"{s.get('source')}:{s.get('remote_id')}": dict(s) for s in old}
    for s in new:
        key = f"{s.get('source')}:{s.get('remote_id')}"
        if key in out:
            out[key].update({k: v for k, v in s.items() if v})
        else:
            out[key] = dict(s)
    return list(out.values())


def _read_log(auto_block: str) -> list[str]:
    m = re.search(re.escape(LOG_START) + r"(.*?)" + re.escape(LOG_END), auto_block, re.S)
    if not m:
        return []
    return [ln.rstrip() for ln in m.group(1).strip("\n").splitlines() if ln.strip()]


def _render_auto(body: str, sources: list[dict], log: list[str]) -> str:
    # Notes are meant to be read and reviewed directly. Source/provenance data
    # lives in frontmatter and the local ledger, not in the reading body.
    return AUTO_START + "\n" + body.strip() + "\n" + AUTO_END


def _render_new(meta: dict[str, Any], body: str, sources: list[dict], log: list[str]) -> str:
    auto = _render_auto(body, sources, log)
    return _frontmatter(meta) + "\n" + auto + "\n"


_OLD_USER_TEMPLATE = (
    "## 我的补充\n\n"
    "（在这里写自己的理解或核对结果；夜间自动更新不会改这一段。把上方 `status` 改成 `已核对` 后，草稿正文也不再自动改写。）"
)


def _drop_empty_user_placeholder(text: str) -> str:
    """Remove the old automatically inserted empty 'my notes' block.

    A block with real user writing is kept untouched.
    """
    pattern = re.compile(re.escape(USER_START) + r"(.*?)" + re.escape(USER_END), re.S)
    def repl(match: re.Match) -> str:
        inner = match.group(1).strip()
        return "" if inner == _OLD_USER_TEMPLATE or inner == "## 我的补充" else match.group(0)
    result = pattern.sub(repl, text)
    return re.sub(r"\n{3,}$", "\n\n", result)


def _source_label(s: dict) -> str:
    label = {"deepseek": "DeepSeek", "qwen": "千问"}.get(s.get("source"), s.get("source", "网页"))
    return f"{label}《{s.get('title') or '无标题'}》"


def _note_path(vault: Path, note_type: str, title: str) -> Path:
    sub = "知识点" if note_type == "knowledge" else "题目"
    return vault / "网页提问" / sub / (config.slugify_title(title) + ".md")


def get_note(note_id: str) -> dict | None:
    with store.db() as con:
        row = con.execute("SELECT * FROM notes WHERE note_id=?", (note_id,)).fetchone()
    if row is None:
        return None
    d = dict(row)
    d["aliases"] = store.json_field(row, "aliases", [])
    d["tags"] = store.json_field(row, "tags", [])
    d["sources"] = store.json_field(row, "sources", [])
    return d


def list_notes(course: str | None = None, note_type: str | None = None) -> list[dict]:
    query = "SELECT * FROM notes WHERE 1=1"
    args: list[Any] = []
    if course:
        query += " AND course=?"
        args.append(course)
    if note_type:
        query += " AND type=?"
        args.append(note_type)
    query += " ORDER BY updated_at DESC, title"
    with store.db() as con:
        rows = con.execute(query, args).fetchall()
    out = []
    for row in rows:
        d = dict(row)
        d["aliases"] = store.json_field(row, "aliases", [])
        d["tags"] = store.json_field(row, "tags", [])
        d["sources"] = store.json_field(row, "sources", [])
        out.append(d)
    return out


def _validate_attachment(note: dict, att: dict) -> tuple[Path, str]:
    cap = store.capture_by_id(str(att.get("capture_id", "")))
    if not cap or not cap["raw_dir"]:
        raise PublishError(f"附件来源 capture 不存在：{att.get('capture_id')}")
    raw_dir = Path(cap["raw_dir"]).resolve()
    fname = str(att.get("file") or "")
    src = (raw_dir / fname).resolve()
    if raw_dir not in src.parents or not src.is_file():
        raise PublishError(f"附件不在该原件目录中：{fname}")
    name = _safe_component(str(att.get("name") or fname), src.name)
    if not Path(name).suffix:
        name += src.suffix
    return src, name


def _rebuild_index(course: str, vault: Path) -> Path:
    folder = vault / "网页提问"
    folder.mkdir(parents=True, exist_ok=True)
    notes = [n for n in list_notes(course) if (vault / n["rel_path"]).exists()]
    lines = [
        "# 网页提问索引",
        "",
        "> 自动生成，请不要手改本页。",
        "",
        f"最近更新：{config.iso()}",
        "",
    ]
    for note_type, heading in (("knowledge", "知识点"), ("problem", "题目")):
        items = [n for n in notes if n["type"] == note_type]
        lines += [f"## {heading}（{len(items)}）", ""]
        if not items:
            lines += ["（暂无）", ""]
            continue
        lines += ["| 笔记 | 章节/标签 | 最近更新 |", "|---|---|---|"]
        for n in items:
            rel = n["rel_path"]
            link = rel[:-3] if rel.endswith(".md") else rel
            label = Path(rel).stem
            tags = n.get("chapter") or "、".join(n.get("tags") or []) or "—"
            lines.append(f"| [[{link}\\|{label}]] | {tags} | {str(n['updated_at'])[:10]} |")
        lines.append("")
    out = folder / "00 网页提问索引.md"
    out.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return out


def _upsert_note_record(note: dict[str, Any]) -> None:
    with store.db() as con:
        con.execute(
            """
            INSERT INTO notes(note_id,course,type,title,aliases,chapter,tags,status,rel_path,created_at,updated_at,sources,content_hash,revision)
            VALUES(:note_id,:course,:type,:title,:aliases,:chapter,:tags,:status,:rel_path,:created_at,:updated_at,:sources,:content_hash,:revision)
            ON CONFLICT(note_id) DO UPDATE SET
              course=excluded.course,type=excluded.type,title=excluded.title,aliases=excluded.aliases,chapter=excluded.chapter,
              tags=excluded.tags,status=excluded.status,rel_path=excluded.rel_path,updated_at=excluded.updated_at,
              sources=excluded.sources,content_hash=excluded.content_hash,revision=excluded.revision
            """,
            {**note, "aliases": json.dumps(note.get("aliases", []), ensure_ascii=False), "tags": json.dumps(note.get("tags", []), ensure_ascii=False), "sources": json.dumps(note.get("sources", []), ensure_ascii=False)},
        )


def _commit_vault(vault: Path, paths: list[Path], message: str) -> dict:
    """Best-effort path-scoped commit; never stages unrelated user edits."""
    if not (vault / ".git").exists():
        return {"skipped": "not a git vault"}
    rels = []
    for p in paths:
        try:
            rels.append(p.resolve().relative_to(vault.resolve()).as_posix())
        except ValueError:
            continue
    rels = list(dict.fromkeys(rels))
    if not rels:
        return {"skipped": "no generated files"}
    def run(args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(vault), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    added = run(["add", "--", *rels])
    if added.returncode != 0:
        return {"error": (added.stderr or added.stdout).strip()[:500]}
    committed = run(["commit", "-m", message, "--", *rels])
    if committed.returncode != 0:
        detail = (committed.stderr or committed.stdout).strip()
        if "nothing to commit" in detail.lower() or "nothing added to commit" in detail.lower():
            head = run(["rev-parse", "--short", "HEAD"])
            return {"skipped": "already committed", "head": head.stdout.strip()}
        return {"error": detail[:500]}
    head = run(["rev-parse", "--short", "HEAD"])
    return {"commit": head.stdout.strip(), "files": rels}


def publish_manifest(manifest: dict) -> dict:
    """Validate and write a batch of notes. The manifest is produced by DSH."""
    if manifest.get("schema", 1) != 1:
        raise PublishError("不支持的 manifest schema")
    raw_notes = manifest.get("notes") or []
    if not isinstance(raw_notes, list):
        raise PublishError("manifest.notes 必须是数组")
    courses_cfg = config.load_courses()
    prepared = []
    # First validate all items and prepare final text without writing anything.
    for idx, spec in enumerate(raw_notes):
        course = str(spec.get("course") or "")
        if course not in courses_cfg:
            raise PublishError(f"第 {idx+1} 篇：不支持的课程 {course!r}")
        cfg = courses_cfg[course]
        vault = _ensure_vault(course, cfg)
        ntype = str(spec.get("type") or "")
        if ntype not in TYPE_LABEL:
            raise PublishError(f"第 {idx+1} 篇：type 必须是 knowledge 或 problem")
        title = str(spec.get("title") or "").strip()
        if not title:
            raise PublishError(f"第 {idx+1} 篇：缺少标题")
        body = str(spec.get("body") or "").strip()
        if not body:
            raise PublishError(f"第 {idx+1} 篇：正文为空，拒绝写入")
        note_id = str(spec.get("note_id") or make_note_id(course, ntype, title))
        now = config.iso()
        incoming = spec.get("sources") or []
        if not isinstance(incoming, list) or not incoming:
            raise PublishError(f"第 {idx+1} 篇：必须带至少一个来源")
        for s in incoming:
            if not s.get("source") or not s.get("remote_id"):
                raise PublishError(f"第 {idx+1} 篇：来源要有 source 和 remote_id")
            s.setdefault("date", (s.get("captured_at") or "")[:10])
        existing = get_note(note_id)
        rel = None
        frozen = False
        old_sources: list[dict] = []
        existing_text = ""
        old_status = ""
        if existing:
            rel = existing["rel_path"]
            old_sources = existing.get("sources") or []
            existing_text = (vault / rel).read_text(encoding="utf-8")
            fm, _ = _parse_frontmatter(existing_text)
            old_status = str(fm.get("status") or "")
            frozen = old_status == "已核对"
            old_created = existing["created_at"]
            old_rev = int(existing["revision"] or 1)
            old_aliases = existing.get("aliases") or []
            old_tags = existing.get("tags") or []
        else:
            old_created = now
            old_rev = 0
            old_aliases = []
            old_tags = []
        sources = _merge_sources(old_sources, incoming)
        aliases = list(dict.fromkeys([*(spec.get("aliases") or []), *old_aliases]))
        tags = list(dict.fromkeys([*(spec.get("tags") or []), *old_tags]))
        requested_status = str(spec.get("status") or "")
        if requested_status in {"待核对", "网页整理·待核对", "草稿"}:
            requested_status = ""
        meta = {
            "web_inbox_id": note_id, "type": ntype, "course": course, "title": title,
            "aliases": aliases, "chapter": spec.get("chapter") or (existing or {}).get("chapter") or "",
            "tags": tags, "status": "已核对" if frozen else requested_status,
            "created": str(old_created)[:10], "updated": now,
            "sources": [f"{s.get('source')}:{s.get('remote_id')}" for s in sources],
        }
        if not rel:
            final_path = _note_path(vault, ntype, title)
            rel = final_path.relative_to(vault).as_posix()
        else:
            final_path = vault / rel
        old_auto_match = None
        if existing and not frozen:
            old_auto_match = re.search(re.escape(AUTO_START) + r".*?" + re.escape(AUTO_END), existing_text, re.S)
            if not old_auto_match:
                frozen = True
        if existing and frozen:
            # Add-only region below the user's area; never rewrite verified content.
            stamp = config.now().strftime("%Y-%m-%d %H:%M")
            addition = (
                f"\n\n{SUPPLEMENT_MARK} {note_id} {stamp}\n"
                + "## 补充 " + stamp[:10] + "\n\n"
                + body
            )
            final_text = existing_text.rstrip() + addition + "\n"
            status = old_status
        else:
            if existing and not frozen and old_auto_match:
                # Replace only the managed block; preserve the user's section and
                # anything they wrote outside the markers byte-for-byte.
                fresh_auto = _render_auto(body, sources, [])
                updated = existing_text[:old_auto_match.start()] + fresh_auto + existing_text[old_auto_match.end():]
                updated = _drop_empty_user_placeholder(updated)
                _, without_old_frontmatter = _parse_frontmatter(updated)
                final_text = _frontmatter(meta) + "\n" + without_old_frontmatter.lstrip("\r\n")
            else:
                final_text = _render_new(meta, body, sources, [])
            status = meta.get("status") or "已整理"
        attachments = []
        for att in spec.get("images") or []:
            src, name = _validate_attachment({"note_id": note_id}, att)
            dest = vault / "网页提问" / "附件" / note_id / name
            attachments.append((src, dest, final_path, att))
        prepared.append({
            "note_id": note_id, "course": course, "vault": vault, "type": ntype, "title": title,
            "aliases": aliases, "chapter": meta.get("chapter") or "", "tags": tags, "status": status,
            "rel_path": rel, "final_path": final_path, "text": final_text, "created": str(old_created)[:10],
            "updated": now, "sources": sources, "revision": old_rev + 1, "attachments": attachments,
            "frozen": frozen,
        })
    for cid in manifest.get("mark_processed") or []:
        if not store.capture_by_id(cid):
            raise PublishError(f"无法标记不存在的 capture：{cid}")
    # Attachments are written first: before a note embeds a question photo,
    # pictures whose text is sideways/upside-down are turned upright.
    attachment_tasks: list[dict] = []
    for p in prepared:
        for src, dest, _final, _att in p["attachments"]:
            attachment_tasks.append({"src": str(src), "dest": str(dest)})
    attachment_results: list[dict] = []
    if attachment_tasks:
        try:
            attachment_results = orient.materialize(attachment_tasks)
        except Exception as exc:  # noqa: BLE001 - orientation must not block publishing
            attachment_results = [{
                "ok": False, "rotation": 0, "status": "orientation-unavailable",
                "warning": f"{type(exc).__name__}: {exc}",
            } for _ in attachment_tasks]
        # Safety net: copy unchanged if orientation failed to write the file.
        for task, res in zip(attachment_tasks, attachment_results):
            dest = Path(task["dest"])
            if not dest.is_file():
                dest.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(task["src"], dest)
                    res.update(ok=True, written="copied", rotation=0)
                except Exception as exc:  # noqa: BLE001
                    res.update(ok=False, error=str(exc))
        for task, res in zip(attachment_tasks, attachment_results):
            if not Path(task["dest"]).is_file():
                raise PublishError(f"附件写入失败：{task['dest']}（{res.get('error') or res.get('warning') or 'unknown error'}）")
    rotated_attachments = [
        r.get("dest") for r in attachment_results
        if r.get("ok") and r.get("written") == "rotated"
    ]
    orientation_warnings = [
        str(r.get("warning")) for r in attachment_results if r.get("warning")
    ]
    # Write files.
    results = []
    for p in prepared:
        p["final_path"].parent.mkdir(parents=True, exist_ok=True)
        tmp = p["final_path"].with_suffix(p["final_path"].suffix + ".tmp")
        tmp.write_text(p["text"], encoding="utf-8")
        tmp.replace(p["final_path"])
        content_hash = hashlib.sha256(p["text"].encode("utf-8")).hexdigest()
        _upsert_note_record({
            "note_id": p["note_id"], "course": p["course"], "type": p["type"], "title": p["title"],
            "aliases": p["aliases"], "chapter": p["chapter"], "tags": p["tags"], "status": p["status"],
            "rel_path": p["rel_path"], "created_at": p["created"], "updated_at": p["updated"],
            "sources": p["sources"], "content_hash": content_hash, "revision": p["revision"],
        })
        results.append({
            "note_id": p["note_id"], "action": "appended_to_verified" if p["frozen"] else ("updated" if p["revision"] > 1 else "created"),
            "course": p["course"], "type": p["type"], "title": p["title"],
            "path": str(p["final_path"]), "images": len(p["attachments"]), "status": p["status"],
        })
    marked = []
    now = config.iso()
    with store.db() as con:
        for cid in manifest.get("mark_processed") or []:
            row = con.execute("SELECT raw_dir FROM captures WHERE id=?", (cid,)).fetchone()
            con.execute("UPDATE captures SET notes_status='processed', notes_generated_at=?, processed_at=?, summary=? WHERE id=?", (now, now, manifest.get("summary") or "", cid))
            if row and row["raw_dir"]:
                cap_path = Path(row["raw_dir"]) / "capture.json"
                try:
                    doc = json.loads(cap_path.read_text(encoding="utf-8"))
                    doc["notes_generated_at"] = now
                    doc["notes_rel"] = [r["path"] for r in results]
                    cap_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
                except Exception:
                    pass
            marked.append(cid)
    # Rebuild index for each affected vault.
    indexes = {}
    for course, cfg in courses_cfg.items():
        if any(r["course"] == course for r in results):
            vault = Path(cfg["vault"])
            indexes[course] = str(_rebuild_index(course, vault))
    commits = {}
    for course, cfg in courses_cfg.items():
        mine = [p for p in prepared if p["course"] == course]
        if not mine:
            continue
        paths = [p["final_path"] for p in mine]
        for p in mine:
            paths.extend(dest for _src, dest, _final, _att in p["attachments"])
        if indexes.get(course):
            paths.append(Path(indexes[course]))
        touched = "、".join(dict.fromkeys(p["title"] for p in mine))
        commits[course] = _commit_vault(Path(cfg["vault"]), paths, f"网页提问：更新 {touched}")
    return {
        "notes": results, "marked_processed": marked, "indexes": indexes, "commits": commits,
        "orientation": {
            "total": len(attachment_tasks),
            "rotated": rotated_attachments,
            "warnings": orientation_warnings[:20],
        },
    }
