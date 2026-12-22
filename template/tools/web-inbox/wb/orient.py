# -*- coding: utf-8 -*-
"""Automatic upright rotation for question photos in the web inbox.

Design goals
------------
* Keep the inbox CLI itself stdlib-only.  The OCR stack (Pillow + RapidOCR /
  onnxruntime) lives in the local ``.web-inbox/orient-pylibs`` directory and
  is invoked through ``orient_worker.py`` in a bundled Python 3.12 runtime.
* Orientation is decided from the text itself: OCR text-line boxes tell
  horizontal from sideways text, and recognition confidence tells upright from
  upside-down.  Ambiguous images are left untouched instead of being guessed.
* Every decision is cached by the SHA-256 of the source file (``
  .web-inbox/orient-cache.json``), so repeated publish/orient runs are cheap.
* Orientation is best-effort and never blocks publishing.  If the runtime is
  missing, an image cannot be decoded, or OCR fails, the original bytes are
  copied unchanged and the caller gets a warning in its JSON result.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from . import config

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
CACHE_VERSION = 1
CACHE_NAME = "orient-cache.json"
WORKER_NAME = "orient_worker.py"
PYLIBS_NAME = "orient-pylibs"
RUNTIME_FILE = "orient-runtime.json"


class OrientError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Runtime discovery / setup
# ---------------------------------------------------------------------------

def enabled() -> bool:
    return os.environ.get("WEB_INBOX_ORIENT", "1").strip().lower() not in ("0", "false", "off", "no")


def _pylibs_dir() -> Path:
    env = os.environ.get("WEB_INBOX_ORIENT_PYLIBS")
    if env:
        return Path(env)
    candidates = [
        config.DATA_DIR / PYLIBS_NAME,
        config.TOOL_DIR.parents[1] / ".web-inbox" / PYLIBS_NAME,
    ]
    runtime = config.DATA_DIR / RUNTIME_FILE
    if runtime.is_file():
        try:
            val = json.loads(runtime.read_text(encoding="utf-8")).get("pylibs")
            if val:
                candidates.insert(0, Path(val))
        except Exception:
            pass
    for p in candidates:
        if p.is_dir():
            return p
    return candidates[0]


def _worker_python(pylibs: Path) -> str:
    env = os.environ.get("WEB_INBOX_ORIENT_PYTHON")
    if env:
        return env
    runtime_files = [config.DATA_DIR / RUNTIME_FILE, pylibs.parent / RUNTIME_FILE]
    for runtime in runtime_files:
        if runtime.is_file():
            try:
                val = json.loads(runtime.read_text(encoding="utf-8")).get("python")
                if val and Path(val).is_file():
                    return str(val)
            except Exception:
                pass
    candidates: list[Path] = []
    if sys.version_info[:2] == (3, 12):
        candidates.append(Path(sys.executable))
        # The worker pylibs were installed for the bundled Python 3.12.
    dsh_home = os.environ.get("DSH_HOME")
    if dsh_home:
        candidates.append(Path(dsh_home) / "dsh-runtimes" / "dsh-primary-runtime" / "dependencies" / "python" / "python.exe")
    candidates.append(pylibs.parents[2] / "dsh-home" / "dsh-runtimes" / "dsh-primary-runtime" / "dependencies" / "python" / "python.exe")
    for c in candidates:
        if c.is_file():
            return str(c)
    return sys.executable


def _runtime() -> tuple[str, Path, Path]:
    pylibs = _pylibs_dir()
    worker = config.TOOL_DIR / WORKER_NAME
    if not pylibs.is_dir():
        raise OrientError(
            f"缺少图片方向识别运行库：{pylibs}；请运行 python tools/web-inbox/cli.py orient-setup 安装"
        )
    python = _worker_python(pylibs)
    if not Path(python).is_file():
        raise OrientError(f"找不到用于方向识别的 Python：{python}")
    if not worker.is_file():
        raise OrientError(f"缺少方向识别脚本：{worker}")
    return python, pylibs, worker


def available() -> bool:
    if not enabled():
        return False
    try:
        _runtime()
        return True
    except OrientError:
        return False


def setup_runtime(python: str | None = None, pylibs: str | None = None) -> dict:
    """Install Pillow + RapidOCR into the local orient-pylibs directory."""
    target = Path(pylibs) if pylibs else config.DATA_DIR / PYLIBS_NAME
    if python:
        py = python
    else:
        dsh_home = os.environ.get("DSH_HOME") or str(Path.home() / "dsh-home")
        cand = Path(dsh_home) / "dsh-runtimes" / "dsh-primary-runtime" / "dependencies" / "python" / "python.exe"
        py = str(cand) if cand.is_file() else (sys.executable if sys.version_info[:2] == (3, 12) else "")
    if not py or not Path(py).is_file():
        raise OrientError("找不到 Python 3.12（Pillow/RapidOCR 运行库需要它）；请用 --python 指定")
    target.mkdir(parents=True, exist_ok=True)
    cmd = [py, "-m", "pip", "install", "--disable-pip-version-check", "--timeout", "30", "--retries", "2", "--target", str(target), "rapidocr_onnxruntime", "pillow"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise OrientError(f"安装方向识别运行库失败：{tail}")
    runtime = config.DATA_DIR / RUNTIME_FILE
    runtime.write_text(json.dumps({"python": py, "pylibs": str(target)}, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"python": py, "pylibs": str(target), "installed": True}


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

def _cache_path() -> Path:
    return config.DATA_DIR / CACHE_NAME


def _read_cache() -> dict:
    path = _cache_path()
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("version") == CACHE_VERSION and isinstance(doc.get("entries"), dict):
            return doc
    except Exception:
        pass
    return {"version": CACHE_VERSION, "entries": {}}


def _write_cache(doc: dict) -> None:
    path = _cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return a.resolve() == b.resolve()


# ---------------------------------------------------------------------------
# Worker invocation
# ---------------------------------------------------------------------------

def _run_worker(tasks: list[dict]) -> tuple[list[dict], dict]:
    python, pylibs, worker = _runtime()
    tmp_dir = config.DATA_DIR / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    req_path = tmp_dir / f"orient-{token}-req.json"
    resp_path = tmp_dir / f"orient-{token}-resp.json"
    req_path.write_text(json.dumps({"tasks": tasks}, ensure_ascii=False), encoding="utf-8")
    try:
        cmd = [python, str(worker), str(req_path), str(resp_path), "--pylibs", str(pylibs)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if not resp_path.is_file():
            tail = ((proc.stderr or "") + (proc.stdout or "")).strip()[-800:]
            raise OrientError(f"方向识别进程没有写回结果：{tail or 'unknown error'}")
        doc = json.loads(resp_path.read_text(encoding="utf-8"))
        if not doc.get("ok"):
            raise OrientError(str(doc.get("error") or "方向识别失败"))
        results = doc.get("results") or []
        if len(results) != len(tasks):
            raise OrientError(f"方向识别结果数量不符：{len(results)} != {len(tasks)}")
        return results, doc
    finally:
        for p in (req_path, resp_path):
            try:
                p.unlink()
            except OSError:
                pass


def _copy_unchanged(src: Path, dest: Path | None) -> str:
    if dest is None or _same_file(src, dest):
        return "kept"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return "copied"


def _process(tasks: list[dict]) -> list[dict]:
    """Detect (and optionally write) all tasks, preserving input order."""
    results: list[dict | None] = [None] * len(tasks)
    work: list[tuple[int, Path, Path | None, str, int | None]] = []
    cache = _read_cache()
    cache_dirty = False

    for i, task in enumerate(tasks):
        src = Path(task["src"])
        dest = Path(task["dest"]) if task.get("dest") else None
        try:
            sha = _sha256_file(src)
        except OSError as exc:
            results[i] = {"ok": False, "src": str(src), "dest": str(dest) if dest else None,
                          "status": "source-unreadable", "error": str(exc)}
            continue
        entry = cache["entries"].get(sha)
        cached_rotation = entry.get("rotation") if isinstance(entry, dict) else None
        if cached_rotation not in (0, 1, 2, 3):
            cached_rotation = None
        work.append((i, src, dest, sha, cached_rotation))
    if not work:
        return results  # type: ignore[return-value]

    if not enabled():
        for i, src, dest, _sha, _rot in work:
            try:
                written = _copy_unchanged(src, dest)
                results[i] = {"ok": True, "src": str(src), "dest": str(dest) if dest else None,
                              "detected": False, "rotation": 0, "status": "orientation-disabled",
                              "written": written}
            except Exception as exc:  # noqa: BLE001
                results[i] = {"ok": False, "src": str(src), "dest": str(dest) if dest else None,
                              "error": f"{type(exc).__name__}: {exc}"}
        return results  # type: ignore[return-value]

    worker_tasks = [{"src": str(src), "dest": str(dest) if dest else None, "rotation": rot}
                    for _i, src, dest, _sha, rot in work]
    try:
        wres, _doc = _run_worker(worker_tasks)
    except Exception as exc:  # noqa: BLE001 - orientation must never block publishing
        warning = f"{type(exc).__name__}: {exc}"
        for i, src, dest, _sha, _rot in work:
            try:
                written = _copy_unchanged(src, dest)
                results[i] = {"ok": True, "src": str(src), "dest": str(dest) if dest else None,
                              "detected": False, "rotation": 0, "status": "orientation-unavailable",
                              "written": written, "warning": warning}
            except Exception as exc2:  # noqa: BLE001
                results[i] = {"ok": False, "src": str(src), "dest": str(dest) if dest else None,
                              "error": f"{warning}; copy failed: {exc2}"}
        return results  # type: ignore[return-value]

    for (i, src, dest, sha, _cached), res in zip(work, wres):
        res = dict(res)
        res["src"] = str(src)
        res["dest"] = str(dest) if dest else None
        if not res.get("ok"):
            err = res.get("error") or "orientation failed"
            try:
                written = _copy_unchanged(src, dest)
                res.update(ok=True, fallback=True, rotation=0, status="image-unreadable",
                           written=written, warning=err)
                res.pop("error", None)
            except Exception as exc:  # noqa: BLE001
                res.update(ok=False, error=f"{err}; copy failed: {exc}")
            results[i] = res
            continue

        if not res.get("detected"):
            # Worker skipped OCR because the cache already knows the answer;
            # expose the cached verdict so dry-run reports stay meaningful.
            entry = cache["entries"].get(sha)
            if isinstance(entry, dict):
                for key in ("status", "reason", "axis", "axis_dominance", "best", "other",
                            "gain", "best_chars", "box_count"):
                    if key in entry:
                        res[key] = entry[key]
                res["rotation"] = int(entry.get("rotation") or 0)

        if res.get("detected"):
            cache["entries"][sha] = {
                "rotation": int(res.get("rotation") or 0),
                "status": res.get("status") or "uncertain",
                "reason": res.get("reason") or "",
                "axis": res.get("axis") or "",
                "axis_dominance": res.get("axis_dominance"),
                "best": res.get("best"),
                "other": res.get("other"),
                "gain": res.get("gain"),
                "best_chars": res.get("best_chars"),
                "box_count": res.get("box_count"),
                "checked_at": config.iso(),
            }
            cache_dirty = True

        out_sha = res.get("dest_sha256")
        if res.get("written") == "rotated" and out_sha and out_sha != sha:
            prior = cache["entries"].get(out_sha)
            if not (isinstance(prior, dict) and prior.get("rotation") == 0 and prior.get("status") == "upright"):
                cache["entries"][out_sha] = {
                    "rotation": 0, "status": "upright", "reason": "upright-after-fix",
                    "checked_at": config.iso(),
                }
                cache_dirty = True
        results[i] = res

    if cache_dirty:
        _write_cache(cache)
    return results  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

def detect(paths: list[str | Path]) -> list[dict]:
    """Detect orientation without writing any image."""
    return _process([{"src": str(p)} for p in paths])


def materialize(tasks: list[dict]) -> list[dict]:
    """Detect + write (or copy) each ``{"src", "dest"}`` task.

    Writing is done by the worker in one batch (OCR models load once).  If a
    source cannot be decoded or the runtime is unavailable, the original bytes
    are copied unchanged instead.
    """
    return _process(tasks)


def discover_vault_images(course: str | None = None) -> list[tuple[str, Path]]:
    """All images under ``网页提问/附件`` in configured vaults (deduplicated)."""
    courses = config.load_courses()
    out: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for name, cfg in courses.items():
        if course and name != course:
            continue
        root = Path(cfg["vault"]) / "网页提问" / "附件"
        if not root.is_dir():
            continue
        for p in sorted(root.glob("*/*")):
            if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES:
                key = str(p.resolve()).lower()
                if key not in seen:
                    seen.add(key)
                    out.append((name, p))
    return out
