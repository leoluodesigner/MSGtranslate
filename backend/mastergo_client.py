"""
与 Talk To MSG WebSocket 中继通信的客户端，报文格式与 talk_to_msg_mcp 一致。
"""

from __future__ import annotations

import asyncio
import json
import os
import ssl
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

import websockets
from websockets.protocol import OPEN


@dataclass
class MasterGoClientConfig:
    """客户端连接参数。"""

    host: str = "127.0.0.1"
    port: int = 9509
    channel: str = ""
    request_timeout_s: float = 60.0
    #: MasterGo 插件若在 HTTPS 页内，仅允许 wss://；与 Caddy 等 TLS 反代端口一致
    use_tls: bool = False


class MasterGoWsClient:
    """
    异步 WebSocket 客户端：join 频道后发送 command 并等待带相同 id 的 result。
    """

    def __init__(self, config: MasterGoClientConfig) -> None:
        self._config = config
        # websockets≥15 为 ClientConnection，无 .closed 属性，需用 .state
        self._ws: Optional[Any] = None
        self._pending: Dict[str, asyncio.Future] = {}
        self._recv_task: Optional[asyncio.Task] = None
        self._joined: bool = False

    @property
    def url(self) -> str:
        scheme = "wss" if self._config.use_tls else "ws"
        return f"{scheme}://{self._config.host}:{self._config.port}"

    @staticmethod
    def _ssl_context_for_wss() -> ssl.SSLContext:
        """
        wss 连接使用的 SSL 上下文。
        团队内网自签名证书时设置环境变量 MGO_WS_SSL_INSECURE=1 跳过校验（勿用于公网）。
        """
        ctx = ssl.create_default_context()
        if os.environ.get("MGO_WS_SSL_INSECURE") == "1":
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        return ctx

    async def connect(self) -> None:
        """建立连接并启动接收循环。"""
        if self._ws is not None and self._ws.state is OPEN:
            return
        await self._teardown_transport()
        kw: Dict[str, Any] = {"ping_interval": 20, "ping_timeout": 20}
        if self._config.use_tls:
            kw["ssl"] = self._ssl_context_for_wss()
        # 本机 MCP 不应走系统 HTTP/SOCKS 代理；否则 websockets 会尝试 SOCKS 并依赖 python-socks
        host_lc = (self._config.host or "").strip().lower()
        if host_lc in ("127.0.0.1", "localhost", "::1"):
            kw["proxy"] = None
        try:
            self._ws = await websockets.connect(self.url, **kw)
        except TypeError:
            # websockets 旧版无 proxy 参数时退回
            kw.pop("proxy", None)
            self._ws = await websockets.connect(self.url, **kw)
        self._recv_task = asyncio.create_task(self._recv_loop())

    async def _teardown_transport(self) -> None:
        """关闭旧连接并取消接收循环（用于重连前或 state 非 OPEN）。"""
        if self._recv_task:
            self._recv_task.cancel()
            try:
                await self._recv_task
            except asyncio.CancelledError:
                pass
            self._recv_task = None
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None

    async def close(self) -> None:
        await self._teardown_transport()
        self._joined = False
        for fut in list(self._pending.values()):
            if not fut.done():
                fut.set_exception(ConnectionError("connection closed"))
        self._pending.clear()

    async def join(self, channel: Optional[str] = None) -> Any:
        """加入频道（须与 MasterGo 插件一致）。"""
        ch = channel or self._config.channel
        if not ch:
            raise ValueError("channel is required")
        self._config.channel = ch
        result = await self._send_command("join", {"channel": ch})
        self._joined = True
        return result

    async def command(self, name: str, params: Optional[dict] = None) -> Any:
        """发送业务命令（须已成功 join）。"""
        if not self._joined:
            raise RuntimeError("call join() before other commands")
        return await self._send_command(name, params or {})

    async def _send_command(self, command: str, params: dict) -> Any:
        if self._ws is None or self._ws.state is not OPEN:
            await self.connect()
        assert self._ws is not None
        req_id = str(uuid.uuid4())
        if command == "join":
            payload = {
                "id": req_id,
                "type": "join",
                "channel": params.get("channel", self._config.channel),
                "message": {"id": req_id, "command": command, "params": params},
            }
        else:
            payload = {
                "id": req_id,
                "type": "message",
                "channel": self._config.channel,
                "message": {"id": req_id, "command": command, "params": params},
            }

        loop = asyncio.get_event_loop()
        fut: asyncio.Future = loop.create_future()
        self._pending[req_id] = fut
        await self._ws.send(json.dumps(payload, ensure_ascii=False))
        try:
            return await asyncio.wait_for(fut, timeout=self._config.request_timeout_s)
        finally:
            self._pending.pop(req_id, None)

    async def _recv_loop(self) -> None:
        assert self._ws is not None
        try:
            async for raw in self._ws:
                self._dispatch_message(raw)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    def _dispatch_message(self, raw: str) -> None:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return

        msg = self._extract_result_message(data)
        if not msg or not isinstance(msg, dict):
            return
        req_id = msg.get("id")
        if not req_id or req_id not in self._pending:
            return
        fut = self._pending[req_id]
        if fut.done():
            return
        err = msg.get("error")
        if err:
            fut.set_exception(RuntimeError(str(err)))
            return
        # MCP 侧以 result 存在为成功；部分响应 result 可能为 falsy，仍透传
        if "result" in msg:
            fut.set_result(msg.get("result"))
        elif msg.get("command"):
            # 广播 echoed 请求，忽略
            pass

    @staticmethod
    def _extract_result_message(data: dict) -> Optional[dict]:
        if not isinstance(data, dict):
            return None
        if data.get("type") == "broadcast":
            inner = data.get("message")
            if not isinstance(inner, dict):
                return None
            # 中继广播的请求回声：含 command、无 result
            if "command" in inner and "result" not in inner and "error" not in inner:
                return None
            return inner
        inner = data.get("message")
        if isinstance(inner, dict) and ("result" in inner or "error" in inner):
            return inner
        return None


async def run_smoke(
    host: str, port: int, channel: str, log: Callable[[str], None] = print,
) -> None:
    """阶段 0 验收：join + get_document_info。"""
    cfg = MasterGoClientConfig(host=host, port=port, channel=channel)
    client = MasterGoWsClient(cfg)
    try:
        await client.connect()
        log("connected")
        await client.join()
        log("joined")
        doc = await client.command("get_document_info")
        log("get_document_info: " + json.dumps(doc, ensure_ascii=False)[:500])
    finally:
        await client.close()
