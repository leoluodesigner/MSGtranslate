#!/usr/bin/env python3
"""
将 translated.json 写回 MasterGo（set_text_content，可选 set_font）。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any, Dict, List

import mg_ops


def _load_items(path: str) -> List[Dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("items")
    if not isinstance(items, list):
        raise ValueError("JSON 需包含 items 数组")
    return items


async def apply(
    host: str,
    port: int,
    channel: str,
    path: str,
    report_path: str,
    font_family: str | None,
    font_size: float | None,
    font_weight: int | None,
) -> None:
    items = _load_items(path)
    report = await mg_ops.apply_translations(
        host, port, channel, items, font_family, font_size, font_weight
    )
    out = {"meta": {"channel": channel}, "results": report}
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    fails = [r for r in report if not r.get("ok")]
    print(
        json.dumps(
            {
                "ok": len(fails) == 0,
                "total": len(report),
                "failed": len(fails),
                "report": report_path,
            },
            ensure_ascii=False,
        )
    )


def main() -> None:
    p = argparse.ArgumentParser(description="translated.json → MasterGo")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=9509)
    p.add_argument("--channel", required=True)
    p.add_argument("-i", "--input", required=True, help="含 items[].nodeId + translated")
    p.add_argument("-o", "--report", default="apply-report.json")
    p.add_argument("--font-family", default=None)
    p.add_argument("--font-size", type=float, default=None)
    p.add_argument("--font-weight", type=int, default=None)
    args = p.parse_args()
    asyncio.run(
        apply(
            args.host,
            args.port,
            args.channel,
            args.input,
            args.report,
            args.font_family,
            args.font_size,
            args.font_weight,
        )
    )


if __name__ == "__main__":
    main()
