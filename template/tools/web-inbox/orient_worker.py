#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OCR orientation worker for the web-question inbox.

Runs under the Python runtime that has Pillow + RapidOCR installed (the
project keeps those libraries in ``.web-inbox/orient-pylibs`` and uses the
bundled Python 3.12).  The stdlib-only main program talks to this script
through temporary JSON files, so the heavy dependencies never get imported
into the normal inbox CLI.

For each image it:
  1. applies EXIF orientation, so "already upright by EXIF" photos are not
     mistaken for sideways ones;
  2. runs OCR text-line detection to decide whether text lines run
     horizontally or vertically (portrait photos of a turned page produce
     tall boxes);
  3. only for the two rotations that keep lines horizontal, runs OCR
     recognition and compares how much text is recognised;
  4. rotates by the winning multiple of 90 degrees only when the evidence is
     clearly better.  Ambiguous images are left untouched and reported as
     ``uncertain``.

Output is a JSON response file.  Nothing is ever written into a note body.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

# Accept a --pylibs directory either before or after site initialization.
def _bootstrap_pylibs():
    for i, arg in enumerate(sys.argv):
        if arg == "--pylibs" and i + 1 < len(sys.argv):
            p = Path(sys.argv[i + 1]).resolve()
            if p.is_dir():
                sys.path.insert(0, str(p))
                return
    env = os.environ.get("WEB_INBOX_ORIENT_PYLIBS")
    if env:
        p = Path(env).resolve()
        if p.is_dir():
            sys.path.insert(0, str(p))


_bootstrap_pylibs()

from PIL import Image, ImageOps, UnidentifiedImageError  # noqa: E402

# ---------------------------------------------------------------------------
# Tunable confidence gates.  Values were validated against all 112 images of
# the first batch: 14 sideways/upside-down photos corrected, no false turns.
# ---------------------------------------------------------------------------
MIN_AXIS_DOMINANCE = 1.8   # long side of detected line boxes vs the other side
MIN_DIRECTION_GAIN = 1.25  # winning OCR score / runner-up score
MIN_SCORE = 4.0            # sum(recognition confidence * text length)
MIN_CHARS = 4              # recognised characters in the winning direction
MAX_SIDE = 1700            # working resolution, matches OCR validation runs
THREADS_INTRA = 2
THREADS_INTER = 1

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
ROTATE_DEGREES = {0: 0, 1: 90, 2: 180, 3: 270}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _rotated(img, k: int):
    """Rotate counter-clockwise by k*90 degrees (k=1 -> 90° CCW)."""
    angle = ROTATE_DEGREES[int(k)]
    if angle == 0:
        return img
    return img.rotate(angle, expand=True)


def _to_bgr(pil_rgb):
    import numpy as np

    return np.asarray(pil_rgb)[:, :, ::-1].copy()


def _box_spans(boxes):
    spans = []
    for box in boxes or []:
        try:
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
        except Exception:
            continue
        w = max(xs) - min(xs)
        h = max(ys) - min(ys)
        if w > 0 and h > 0:
            spans.append((w, h))
    return spans


def _summarise_lines(result):
    lines = result or []
    score = 0.0
    chars = 0
    for _box, text, conf in lines:
        text = str(text or "")
        score += float(conf) * len(text)
        chars += len(text)
    return {"score": round(score, 3), "chars": chars, "lines": len(lines)}


class OrientEngine:
    """Lazy RapidOCR wrapper so cached writes do not pay the model start-up."""

    def __init__(self):
        self._engine = None

    def _get(self):
        if self._engine is None:
            from rapidocr_onnxruntime import RapidOCR

            self._engine = RapidOCR(
                intra_op_num_threads=THREADS_INTRA,
                inter_op_num_threads=THREADS_INTER,
            )
        return self._engine

    def detect(self, pil_image) -> dict:
        """Return orientation info for an EXIF-corrected PIL image."""
        engine = self._get()
        base = pil_image
        if base.mode != "RGB":
            base = base.convert("RGB")
        width, height = base.size
        work = base.copy()
        work.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)

        det_result, _ = engine(
            _to_bgr(work), use_det=True, use_cls=False, use_rec=False
        )
        spans = _box_spans(det_result)
        tall = sum(h for w, h in spans if h > 1.2 * w)
        wide = sum(w for w, h in spans if w > 1.2 * h)
        axis = "V" if tall > wide else "H"
        dominance = max(tall, wide) / max(1.0, min(tall, wide))
        info = {
            "detected": True,
            "rotation": 0,
            "status": "uncertain",
            "axis": axis,
            "axis_dominance": round(dominance, 2),
            "box_count": len(spans),
            "width": width,
            "height": height,
            "scores": {},
            "best": 0.0,
            "other": 0.0,
            "gain": 0.0,
        }
        if not spans or max(tall, wide) <= 0 or dominance < MIN_AXIS_DOMINANCE:
            info["reason"] = "text-direction-unclear"
            return info

        candidates = (1, 3) if axis == "V" else (0, 2)
        for k in candidates:
            cand = _rotated(work, k)
            result, _ = engine(
                _to_bgr(cand), use_det=True, use_cls=False, use_rec=True
            )
            info["scores"][str(k)] = _summarise_lines(result)

        ordered = sorted(
            candidates,
            key=lambda k: (
                info["scores"][str(k)]["score"],
                info["scores"][str(k)]["chars"],
            ),
            reverse=True,
        )
        best_k, second_k = ordered
        best = info["scores"][str(best_k)]["score"]
        other = info["scores"][str(second_k)]["score"]
        best_chars = info["scores"][str(best_k)]["chars"]
        gain = best / max(0.01, other)
        info.update(best=best, other=other, gain=round(gain, 2), best_chars=best_chars)

        if best_k == 0:
            # Horizontal text already reads best in the stored orientation.
            info.update(rotation=0, status="upright", reason="already-upright")
            return info

        if best < MIN_SCORE or best_chars < MIN_CHARS or gain < MIN_DIRECTION_GAIN:
            info["reason"] = "direction-ambiguous"
            return info

        info["rotation"] = int(best_k)
        info["status"] = "upside-down" if best_k == 2 else "sideways"
        info["reason"] = "ocr-direction"
        return info


def _save_rgb(img, dest: Path):
    """Atomically save an RGB image, inferring the format from the suffix."""
    suffix = dest.suffix.lower()
    if suffix in (".jpg", ".jpeg"):
        fmt, kwargs = "JPEG", {"quality": 95, "subsampling": 0, "optimize": True}
    elif suffix == ".png":
        fmt, kwargs = "PNG", {"optimize": False}
    elif suffix == ".webp":
        fmt, kwargs = "WEBP", {"quality": 95, "method": 4}
    elif suffix == ".bmp":
        fmt, kwargs = "BMP", {}
    elif suffix in (".tif", ".tiff"):
        fmt, kwargs = "TIFF", {}
    else:
        raise ValueError(f"unsupported output suffix: {dest.suffix}")

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".orienting" + suffix)
    try:
        img.save(tmp, format=fmt, **kwargs)
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return a.resolve() == b.resolve()


def process_task(engine: OrientEngine, task: dict) -> dict:
    src = Path(task["src"])
    dest = Path(task["dest"]) if task.get("dest") else None
    given = task.get("rotation")
    result = {"src": str(src), "dest": str(dest) if dest else None}
    given_int = int(given) if given is not None else None
    if given_int == 0:
        # Cached as already upright: copy bytes without decoding or OCR.
        try:
            if dest is not None and not _same_file(src, dest):
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
            result.update(ok=True, detected=False, rotation=0)
            if dest is not None:
                result["written"] = "kept" if _same_file(src, dest) else "copied"
                result["dest_sha256"] = _sha256_file(dest) if dest.is_file() else ""
            return result
        except Exception as exc:  # noqa: BLE001
            result.update(ok=False, error=f"{type(exc).__name__}: {exc}")
            return result
    if given_int is not None and dest is None:
        # Detection-only call whose answer is already cached.
        result.update(ok=True, detected=False, rotation=given_int)
        return result
    try:
        with Image.open(src) as opened:
            if getattr(opened, "is_animated", False) and getattr(opened, "n_frames", 1) > 1:
                raise ValueError("animated image is not rotated automatically")
            opened.load()
            full = ImageOps.exif_transpose(opened).convert("RGB")
            if given is None:
                info = engine.detect(full)
                result["detected"] = True
            else:
                info = {
                    "detected": False,
                    "rotation": int(given),
                    "status": "cached",
                    "reason": "orientation-cache",
                    "width": full.width,
                    "height": full.height,
                }
                result["detected"] = False
            result.update(info)

            if dest is not None:
                k = int(info.get("rotation") or 0)
                if k == 0:
                    if not _same_file(src, dest):
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, dest)
                    result["written"] = "kept"
                else:
                    _save_rgb(_rotated(full, k), dest)
                    result["written"] = "rotated"
                result["dest_sha256"] = _sha256_file(dest) if dest.is_file() else ""
        result["ok"] = True
    except Exception as exc:  # noqa: BLE001 - report per-image failure, never abort batch
        result.update(ok=False, error=f"{type(exc).__name__}: {exc}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("request")
    parser.add_argument("response")
    parser.add_argument("--pylibs", default="")
    args = parser.parse_args()
    if args.pylibs:
        p = Path(args.pylibs).resolve()
        if p.is_dir() and str(p) not in sys.path:
            sys.path.insert(0, str(p))

    request = json.loads(Path(args.request).read_text(encoding="utf-8"))
    tasks = request.get("tasks") or []
    response = {"ok": True, "engine": "rapidocr", "results": []}
    engine = OrientEngine()
    started = time.time()
    results = []
    for n, task in enumerate(tasks, 1):
        results.append(process_task(engine, task))
        try:
            print(f"orient {n}/{len(tasks)}", file=sys.stderr, flush=True)
        except Exception:
            pass
    response["results"] = results
    response["elapsed_seconds"] = round(time.time() - started, 1)
    tmp = Path(args.response).with_suffix(".tmp")
    tmp.write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, Path(args.response))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        # Best-effort error envelope: wb/orient.py falls back to plain copies.
        try:
            Path(sys.argv[2]).write_text(
                json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass
        print(f"orient_worker error: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
