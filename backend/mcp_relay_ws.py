#!/usr/bin/env python3
"""
本机 MCP WebSocket 中继，协议与 ``talk-to-msg-main/src/socket.ts``（bun）对齐，
供 MasterGo 插件与 ``translate_service`` 共用频道通信。

未安装 bun 或未携带 ``talk-to-msg-main`` 时，用本脚本代替 ``bun run src/socket.ts``。

环境变量：
- ``MCP_RELAY_HOST``：默认 ``0.0.0.0``
- ``MCP_RELAY_PORT``：默认 ``9509``
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections import defaultdict
from typing import Any, DefaultDict, Dict, Set

try:
    from websockets.asyncio.server import serve
except ImportError:
    print("需要 websockets，请在 backend 目录执行: python3 -m pip install -r requirements.txt", file=sys.stderr)
    sys.exit(1)

# 每个 channel 对应一组已 join 的连接（与 socket.ts 一致）
channels: DefaultDict[str, Set[Any]] = defaultdict(set)


def _discard_from_all_channels(ws: Any) -> None:
    """连接关闭时从所有频道移除。"""
    empty: list[str] = []
    for name, clients in channels.items():
        clients.discard(ws)
        if not clients:
            empty.append(name)
    for name in empty:
        del channels[name]


async def _relay_connection(ws: Any) -> None:
    await ws.send(
        json.dumps(
            {"type": "system", "message": "Please join a channel to start chatting"},
            ensure_ascii=False,
        )
    )
    try:
        async for raw in ws:
            try:
                data: Dict[str, Any] = json.loads(raw)
            except json.JSONDecodeError:
                continue
            await _dispatch(ws, data)
    finally:
        _discard_from_all_channels(ws)


async def _dispatch(ws: Any, data: Dict[str, Any]) -> None:
    msg_type = data.get("type")
    if msg_type == "join":
        await _join(ws, data)
    elif msg_type == "message":
        await _relay_message(ws, data)


async def _join(ws: Any, data: Dict[str, Any]) -> None:
    channel_name = data.get("channel")
    if not channel_name or not isinstance(channel_name, str):
        await ws.send(json.dumps({"type": "error", "message": "Channel name is required"}))
        return

    ch = channels[channel_name]
    ch.add(ws)

    await ws.send(
        json.dumps(
            {
                "type": "system",
                "message": f"Joined channel: {channel_name}",
                "channel": channel_name,
            },
            ensure_ascii=False,
        )
    )
    await ws.send(
        json.dumps(
            {
                "type": "system",
                "message": {
                    "id": data.get("id"),
                    "result": "Connected to channel: " + channel_name,
                },
                "channel": channel_name,
            },
            ensure_ascii=False,
        )
    )

    for client in ch:
        if client is ws:
            continue
        try:
            await client.send(
                json.dumps(
                    {
                        "type": "system",
                        "message": "A new user has joined the channel",
                        "channel": channel_name,
                    },
                    ensure_ascii=False,
                )
            )
        except Exception:
            pass


async def _relay_message(ws: Any, data: Dict[str, Any]) -> None:
    channel_name = data.get("channel")
    if not channel_name or not isinstance(channel_name, str):
        await ws.send(json.dumps({"type": "error", "message": "Channel name is required"}))
        return

    ch = channels.get(channel_name)
    if not ch or ws not in ch:
        await ws.send(json.dumps({"type": "error", "message": "You must join the channel first"}))
        return

    inner = data.get("message")
    for client in ch:
        try:
            await client.send(
                json.dumps(
                    {
                        "type": "broadcast",
                        "message": inner,
                        "sender": "You" if client is ws else "User",
                        "channel": channel_name,
                    },
                    ensure_ascii=False,
                )
            )
        except Exception:
            pass


async def _run_server(host: str, port: int) -> None:
    print(
        f"[mcp_relay_ws] 监听 ws://{host}:{port}（Python，协议兼容 talk-to-msg socket.ts）",
        flush=True,
    )
    print("保持本终端打开；停止：Control + C", flush=True)
    async with serve(_relay_connection, host, port, ping_interval=20, ping_timeout=20) as server:
        await server.serve_forever()


def main() -> None:
    host = os.environ.get("MCP_RELAY_HOST", "0.0.0.0")
    port = int(os.environ.get("MCP_RELAY_PORT", "9509"))
    try:
        asyncio.run(_run_server(host, port))
    except KeyboardInterrupt:
        print("\n已停止。", flush=True)


if __name__ == "__main__":
    main()
