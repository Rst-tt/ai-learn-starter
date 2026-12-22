from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(tempfile.mkdtemp(prefix="web-inbox-test-"))
DATA = ROOT / "data"
PHYS = ROOT / "物理库"
SIMPLE = ROOT / "datawhale科普"
os.environ["WEB_INBOX_HOME"] = str(DATA)
os.environ["WEB_INBOX_WORKSPACE"] = str(ROOT)
COURSES_FILE = ROOT / "courses.json"
COURSES_FILE.write_text(json.dumps({
    "大学物理": {"vault": str(PHYS), "aliases": ["大物"], "kind": "main"},
    "datawhale科普": {"vault": str(SIMPLE), "aliases": ["科普"], "kind": "simple"},
}, ensure_ascii=False), encoding="utf-8")
os.environ["WEB_INBOX_COURSES"] = str(COURSES_FILE)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cli  # noqa: E402
from wb import cdp, collector, config, notes, orient, store  # noqa: E402


def clear_db() -> None:
    with store.db() as con:
        for table in ("sessions", "captures", "notes", "kv", "runs"):
            con.execute(f"DELETE FROM {table}")
    for sub in ("raw", "staging"):
        p = DATA / sub
        if p.exists():
            shutil.rmtree(p)


class InboxTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_db()
        for p in (ROOT / "物理库", ROOT / "datawhale科普"):
            if p.exists():
                shutil.rmtree(p)

    def source(self, source="qwen", rid="s1", title="测试会话", date="2026-12-20"):
        return {"source": source, "remote_id": rid, "title": title,
                "url": f"https://example.invalid/{rid}", "date": date}

    def test_publish_new_update_preserves_user_and_freezes_verified(self):
        manifest = {
            "schema": 1,
            "notes": [{
                "course": "datawhale科普", "type": "knowledge",
                "note_id": "k-test000001", "title": "测试知识点",
                "aliases": ["别名"], "tags": ["测试"], "status": "待核对",
                "sources": [self.source()],
                "body": "## 是什么\n\n第一版草稿。",
            }],
        }
        r1 = notes.publish_manifest(manifest)
        path = Path(r1["notes"][0]["path"])
        self.assertTrue(path.exists())
        text = path.read_text(encoding="utf-8")
        self.assertIn("第一版草稿", text)
        self.assertNotIn("待核对", text)
        self.assertNotIn("status:", text)
        self.assertNotIn("网页整理草稿", text)
        self.assertNotIn("## 来源", text)
        self.assertNotIn("整理记录", text)
        self.assertNotIn("我的补充", text)
        self.assertTrue((SIMPLE / "00 首页.md").exists())
        self.assertTrue((SIMPLE / "网页提问" / "00 网页提问索引.md").exists())
        index = (SIMPLE / "网页提问" / "00 网页提问索引.md").read_text(encoding="utf-8")
        self.assertIn("测试知识点", index)
        self.assertNotIn("待核对", index)
        self.assertNotIn("状态", index)
        # User writes their own section and an extra line outside the managed block.
        text = text.replace("<!-- web-inbox:auto:end -->", "<!-- web-inbox:auto:end -->\n\n## 我的补充\n\n这是我自己写的理解，不许覆盖。\n")
        text += "\n尾部手工备注。\n"
        path.write_text(text, encoding="utf-8")
        # New source updates the same note.
        manifest["notes"][0]["body"] = "## 是什么\n\n第二版合并草稿。"
        manifest["notes"][0]["sources"].append(self.source("deepseek", "s2", "另一个会话"))
        r2 = notes.publish_manifest(manifest)
        self.assertEqual(r2["notes"][0]["action"], "updated")
        text2 = path.read_text(encoding="utf-8")
        self.assertIn("第二版合并草稿", text2)
        self.assertNotIn("第一版草稿。", text2)
        self.assertIn("这是我自己写的理解，不许覆盖。", text2)
        self.assertIn("尾部手工备注。", text2)
        self.assertNotIn("DeepSeek《另一个会话》", text2)
        self.assertIn('sources: ["qwen:s1", "deepseek:s2"]', text2)
        self.assertEqual(notes.get_note("k-test000001")["status"], "已整理")
        self.assertEqual(notes.get_note("k-test000001")["revision"], 2)
        self.assertEqual(len(notes.get_note("k-test000001")["sources"]), 2)
        # Mark verified; later incoming material must not overwrite the verified body.
        text2 = text2.replace('created:', 'status: "已核对"\ncreated:', 1)
        path.write_text(text2, encoding="utf-8")
        manifest["notes"][0]["body"] = "## 是什么\n\n这是后来才有的新说法。"
        manifest["notes"][0]["sources"] = [self.source("qwen", "s3", "第三个会话")]
        r3 = notes.publish_manifest(manifest)
        self.assertEqual(r3["notes"][0]["action"], "appended_to_verified")
        text3 = path.read_text(encoding="utf-8")
        self.assertIn("第二版合并草稿。", text3)
        self.assertNotIn("这是后来才有的新说法。", text3.split("## 补充")[0])
        self.assertIn("## 补充", text3)
        self.assertIn("这是后来才有的新说法。", text3)
        self.assertIn("这是我自己写的理解，不许覆盖。", text3)
        self.assertIn('status: "已核对"', text3)
        self.assertEqual(notes.get_note("k-test000001")["status"], "已核对")

    def test_invalid_manifest_is_rejected(self):
        with self.assertRaises(notes.PublishError):
            notes.publish_manifest({"schema": 1, "notes": [{
                "course": "不存在", "type": "knowledge", "title": "x", "body": "x",
                "sources": [self.source()],
            }]})
        with self.assertRaises(notes.PublishError):
            notes.publish_manifest({"schema": 1, "notes": [{
                "course": "大学物理", "type": "problem", "title": "x", "body": "   ",
                "sources": [self.source()],
            }]})

    def test_attachments_copy_and_retention(self):
        PHYS.mkdir(parents=True, exist_ok=True)
        cap_id = "cap-test-attach"
        raw = DATA / "raw" / cap_id
        raw.mkdir(parents=True)
        (raw / "img_01.jpg").write_bytes(b"\xff\xd8\xff\xd9fake-jpeg")
        with store.db() as con:
            con.execute("""INSERT INTO captures(id,source,remote_id,title,url,captured_at,content_hash,raw_dir,image_count,complete,issues,class_status,notes_status)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (cap_id, "qwen", "s1", "测试题", "https://example.invalid/s1", config.iso(), "h", str(raw), 1, 1, "[]", "relevant", "pending"))
        manifest = {"schema": 1, "notes": [{
            "course": "大学物理", "type": "problem", "note_id": "p-test000001", "title": "测试题",
            "sources": [self.source()], "body": "## 题目\n\n![[网页提问/附件/p-test000001/原题.jpg|700]]\n\n> [!example]- 解答草稿（待核对）\n> 解答。\n",
            "images": [{"capture_id": cap_id, "file": "img_01.jpg", "name": "原题.jpg"}],
        }], "mark_processed": [cap_id]}
        res = notes.publish_manifest(manifest)
        copy = PHYS / "网页提问" / "附件" / "p-test000001" / "原题.jpg"
        self.assertTrue(copy.exists())
        self.assertEqual(copy.read_bytes(), b"\xff\xd8\xff\xd9fake-jpeg")
        self.assertEqual(store.capture_by_id(cap_id)["notes_status"], "processed")
        with store.db() as con:
            con.execute("UPDATE captures SET notes_generated_at=? WHERE id=?", (config.iso(config.now() - timedelta(days=8)), cap_id))
        # Add an unresolved capture that is also old; retention must not touch it.
        unresolved = DATA / "raw" / "cap-unresolved"
        unresolved.mkdir(parents=True)
        (unresolved / "capture.json").write_text("{}", encoding="utf-8")
        with store.db() as con:
            con.execute("""INSERT INTO captures(id,source,remote_id,title,url,captured_at,content_hash,raw_dir,image_count,complete,issues,class_status,notes_status,notes_generated_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("cap-unresolved", "qwen", "s2", "没做完", "", config.iso(), "h2", str(unresolved), 0, 1, "[]", "uncertain", "pending", None))
        # Even a processed mark must not purge when notes_generated_at is null.
        (DATA / "raw" / "cap-pending").mkdir(parents=True)
        with store.db() as con:
            con.execute("""INSERT INTO captures(id,source,remote_id,title,url,captured_at,content_hash,raw_dir,image_count,complete,issues,class_status,notes_status)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("cap-pending", "qwen", "s3", "未处理", "", config.iso(), "h3", str(DATA / "raw" / "cap-pending"), 0, 1, "[]", "relevant", "pending"))
        captured = io.StringIO()
        with redirect_stdout(captured):
            cli.cmd_retention(SimpleNamespace(days=7))
        out = json.loads(captured.getvalue())
        self.assertIn(cap_id, out["removed_raw"])
        self.assertFalse(raw.exists())
        self.assertTrue(copy.exists())  # vault attachment is independent
        self.assertTrue((DATA / "raw" / "cap-pending").exists())
        self.assertTrue(unresolved.exists())
        with store.db() as con:
            self.assertEqual(con.execute("SELECT count(*) n FROM captures WHERE id='cap-pending'").fetchone()["n"], 1)

    def test_initial_72h_window_then_catch_up(self):
        now_ms = config.epoch_ms(config.now())
        old = {
            "source": "deepseek", "remote_id": "old1", "url": "u", "title": "旧会话", "updated_at": now_ms - 80 * 3600 * 1000,
            "updated_hint": "", "first_seen": config.iso(), "last_seen": config.iso(),
        }
        new = dict(old, remote_id="new1", title="新会话", updated_at=now_ms - 2 * 3600 * 1000)
        qold = dict(old, source="qwen", remote_id="qold1", title="千问旧")
        qnew = dict(old, source="qwen", remote_id="qnew1", title="千问新", updated_at=now_ms - 5 * 3600 * 1000)

        def fake_scan(src):
            items = [m for m in (old, new, qold, qnew) if m["source"] == src]
            for it in items:
                store.upsert_session_meta(it)
            return items

        old_scan = collector.scan
        collector.scan = fake_scan
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.cmd_scan(SimpleNamespace(source="both", hours=None, max=20, fetch=False))
            self.assertEqual(rc, 0)
            first = json.loads(buf.getvalue())
            ids = {c["id"] for c in first["candidates"]}
            self.assertEqual(ids, {"deepseek:new1", "qwen:qnew1"})
            self.assertEqual(store.get_session("deepseek", "old1")["status"], "skipped_old")
            self.assertEqual(store.get_session("qwen", "qold1")["status"], "skipped_old")
            self.assertEqual(store.kv_get("initial_backfill_done"), "1")
            # A session that appears later is picked up even if the PC missed its first evening.
            later = dict(qnew, remote_id="later", title="后来出现", updated_at=now_ms - 90 * 3600 * 1000)
            old_items = [m for m in (old, new, qold, qnew) if m["source"] == "qwen"]
            old_items.append(later)
            q_calls = {"items": old_items}

            def fake_scan2(src):
                items = old_items if src == "qwen" else [old, new, qold, qnew]
                for it in items:
                    if it["source"] == src:
                        store.upsert_session_meta(it)
                return items

            collector.scan = fake_scan2
            buf = io.StringIO()
            with redirect_stdout(buf):
                cli.cmd_scan(SimpleNamespace(source="both", hours=None, max=20, fetch=False))
            second = json.loads(buf.getvalue())
            ids2 = {c["id"] for c in second["candidates"]}
            self.assertIn("qwen:later", ids2)
        finally:
            collector.scan = old_scan

    def test_orientation_recognises_upright_sideways_and_upside_down(self):
        fixtures = Path(__file__).resolve().parent / "fixtures"
        if not orient.available():
            self.skipTest("orientation runtime (.web-inbox/orient-pylibs) is not installed")
        paths = [
            fixtures / "upright_question.png",
            fixtures / "sideways_question.png",
            fixtures / "upside_down_question.png",
        ]
        results = orient.detect(paths)
        self.assertEqual([r.get("ok") for r in results], [True, True, True])
        self.assertEqual([r.get("rotation") for r in results], [0, 1, 2])
        self.assertEqual(results[0].get("status"), "upright")

    def test_publish_rotates_sideways_problem_photo(self):
        fixtures = Path(__file__).resolve().parent / "fixtures"
        if not orient.available():
            self.skipTest("orientation runtime (.web-inbox/orient-pylibs) is not installed")
        PHYS.mkdir(parents=True, exist_ok=True)
        cap_id = "cap-orient-1"
        raw = DATA / "raw" / cap_id
        raw.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fixtures / "sideways_question.png", raw / "img_01.png")
        with store.db() as con:
            con.execute("""INSERT INTO captures(id,source,remote_id,title,url,captured_at,content_hash,raw_dir,image_count,complete,issues,class_status,notes_status)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (cap_id, "qwen", "s-orient", "方向测试题", "https://example.invalid/s-orient",
                         config.iso(), "h-orient", str(raw), 1, 1, "[]", "relevant", "pending"))
        manifest = {"schema": 1, "notes": [{
            "course": "大学物理", "type": "problem", "note_id": "p-testorient1", "title": "方向测试题",
            "sources": [self.source(rid="s-orient", title="方向测试题")],
            "body": "![[网页提问/附件/p-testorient1/原题.png|700]]\n\n> [!example]- 解答\n> 测试。",
            "images": [{"capture_id": cap_id, "file": "img_01.png", "name": "原题.png"}],
        }], "mark_processed": [cap_id]}
        res = notes.publish_manifest(manifest)
        dest = PHYS / "网页提问" / "附件" / "p-testorient1" / "原题.png"
        self.assertTrue(dest.exists())
        self.assertEqual(len(res["orientation"]["rotated"]), 1)
        # PNG header: width/height are big-endian 4-byte ints at offsets 16 and 20.
        header = dest.read_bytes()[:24]
        width = int.from_bytes(header[16:20], "big")
        height = int.from_bytes(header[20:24], "big")
        self.assertGreater(width, height)
        self.assertEqual((width, height), (1220, 272))
        self.assertIn("方向测试题.md", res["notes"][0]["path"])

    def test_classify_moves_only_relevant_or_uncertain(self):
        PHYS.mkdir(parents=True, exist_ok=True)
        # Build a minimal staged capture without touching the network.
        stage = DATA / "staging" / "qwen-q1"
        stage.mkdir(parents=True)
        doc = {"capture_id": "cap-q1", "schema": 1, "source": "qwen", "remote_id": "q1",
               "title": "测试", "url": "u", "captured_at": config.iso(), "content_hash": "abc",
               "messages": [{"role": "user", "markdown": "问", "images": []}], "issues": [], "complete": True, "image_count": 0}
        (stage / "capture.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        meta = {"source": "qwen", "remote_id": "q1", "url": "u", "title": "测试", "updated_at": 1, "updated_hint": "", "first_seen": config.iso(), "last_seen": config.iso()}
        store.upsert_session_meta(meta)
        with store.db() as con:
            con.execute("UPDATE sessions SET status='staged', staging_dir=? WHERE source='qwen' AND remote_id='q1'", (str(stage),))
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.cmd_classify(SimpleNamespace(session_id="qwen:q1", action="relevant", course="大物", reason=None))
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["course"], "大学物理")
        self.assertFalse(stage.exists())
        self.assertTrue((DATA / "raw" / "cap-q1" / "capture.json").exists())
        self.assertEqual(store.get_session("qwen", "q1")["status"], "relevant")
        self.assertEqual(store.capture_by_id("cap-q1")["notes_status"], "pending")


if __name__ == "__main__":
    unittest.main()
