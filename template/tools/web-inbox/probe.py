"""Read-only live probe used while developing site adapters."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wb import cdp  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--expr")
    ap.add_argument("--expr-file", help="Use - to read the expression from stdin")
    ap.add_argument("--info", action="store_true")
    ap.add_argument("--out")
    args = ap.parse_args()
    if args.info:
        result = cdp.info(args.target)
    else:
        if args.expr is not None:
            code = args.expr
        elif args.expr_file == "-":
            code = sys.stdin.buffer.read().decode("utf-8-sig")
        else:
            code = Path(args.expr_file).read_text(encoding="utf-8")
        wrapped = "(async()=>{try{return await (" + code + "\n)}catch(e){return JSON.stringify({__error:String(e),__stack:String(e&&e.stack||'')})}})()"
        result = cdp.eval_js(args.target, wrapped, timeout=120)
    text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {len(text)} chars to {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
