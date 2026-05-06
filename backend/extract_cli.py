#!/usr/bin/env python3
"""
从 MasterGo 当前页抽取文本节点，输出 extract.json。
验收：MasterGo + Talk To MSG 已连接；已应用 docs/required-plugin-patch.md。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any, Dict, List

import mg_ops


async def extract(host: str, port: int, channel: str, out_path: str) -> None:
    meta, items, missing = await mg_ops.extract_current_page(host, port, channel)
    payload: Dict[str, Any] = {
        "meta": meta,
        "items": items,
        "warnings": {
            "missing_characters_node_ids": missing,
            "hint": "若 missing 非空，请按 docs/required-plugin-patch.md 修补插件",
        },
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(
        json.dumps(
            {
                "ok": True,
                "count": len(items),
                "missing_characters": len(missing),
                "out": out_path,
            },
            ensure_ascii=False,
        )
    )
    if missing:
        print(
            "警告: 有 TEXT 节点未返回 characters，请检查插件补丁",
            file=sys.stderr,
        )


def main() -> None:
    p = argparse.ArgumentParser(description="MasterGo → extract.json")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=9509)
    p.add_argument("--channel", required=True)
    p.add_argument("-o", "--output", default="extract.json")
    args = p.parse_args()
    asyncio.run(extract(args.host, args.port, args.channel, args.output))


if __name__ == "__main__":
    main()
