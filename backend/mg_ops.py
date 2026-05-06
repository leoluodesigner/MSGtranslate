"""
MasterGo 抽取与回写：供 CLI 与 FastAPI 复用。
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, Dict, List, Optional, Set, Tuple

from mastergo_client import MasterGoClientConfig, MasterGoWsClient

_EXTRACT_CONCURRENCY = max(1, int(os.environ.get("MGO_EXTRACT_CONCURRENCY", "12")))
_APPLY_CONCURRENCY = max(1, int(os.environ.get("MGO_APPLY_CONCURRENCY", "12")))
_EXTRACT_BATCH_SIZE = max(1, int(os.environ.get("MGO_EXTRACT_BATCH_SIZE", "120")))
_APPLY_BATCH_SIZE = max(1, int(os.environ.get("MGO_APPLY_BATCH_SIZE", "120")))


def _chunks(items: List[Any], size: int) -> List[List[Any]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _page_id(doc: Dict[str, Any]) -> str:
    cur = doc.get("document", {}).get("currentPage")
    if not cur or not cur.get("id"):
        raise RuntimeError("get_document_info 未返回 currentPage.id，请在 MasterGo 中打开一页")
    return str(cur["id"])


async def extract_text_items(
    host: str,
    port: int,
    channel: str,
    scope: str = "page",
    use_tls: bool = False,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[str]]:
    """
    抽取可翻译文本节点。

    :param scope: ``page`` 整页；``selection`` 仅选中节点子树内的 TEXT（直接选中的 TEXT 也会纳入）。
                  若为 selection 且当前无选中，则回退为整页（meta.selectionFallback=True）。
    @returns (meta, items, missing_characters_node_ids)
    """
    cfg = MasterGoClientConfig(
        host=host, port=port, channel=channel, use_tls=use_tls
    )
    client = MasterGoWsClient(cfg)
    try:
        await client.connect()
        await client.join()
        doc = await client.command("get_document_info")
        page_id = _page_id(doc)
        page_name = doc.get("document", {}).get("currentPage", {}).get("name", "")
        meta: Dict[str, Any] = {
            "host": host,
            "port": port,
            "channel": channel,
            "pageId": page_id,
            "pageName": page_name,
            "translateScope": scope,
            "selectionCount": 0,
            "selectionFallback": False,
        }

        nodes: List[Dict[str, Any]]
        if scope == "selection":
            sel = await client.command("get_selection")
            roots: List[Dict[str, Any]] = list(sel.get("selection") or [])
            meta["selectionCount"] = int(sel.get("selectionCount") or len(roots))
            if not roots:
                meta["selectionFallback"] = True
                nodes = await client.command(
                    "find_all",
                    {
                        "nodeId": "__CURRENT_PAGE__",
                        "criteria": {"nodeType": "TEXT"},
                    },
                )
            else:
                text_ids: Set[str] = set()
                for r in roots:
                    rid = r.get("id")
                    if not rid:
                        continue
                    rs = str(rid)
                    rtype = r.get("type")
                    if rtype == "TEXT":
                        text_ids.add(rs)
                    else:
                        sub = await client.command(
                            "find_all",
                            {
                                "nodeId": rs,
                                "criteria": {"nodeType": "TEXT"},
                            },
                        )
                        if not isinstance(sub, list):
                            raise RuntimeError(f"find_all 返回异常: {type(sub)}")
                        for sn in sub:
                            sid = sn.get("id")
                            if sid:
                                text_ids.add(str(sid))
                nodes = [{"id": tid} for tid in sorted(text_ids)]
        else:
            nodes = await client.command(
                "find_all",
                {
                    "nodeId": "__CURRENT_PAGE__",
                    "criteria": {"nodeType": "TEXT"},
                },
            )

        if not isinstance(nodes, list):
            raise RuntimeError(f"find_all 返回异常: {type(nodes)}")
        id_name_pairs: List[Tuple[str, Any]] = []
        for n in nodes:
            nid = n.get("id")
            if nid:
                id_name_pairs.append((str(nid), n.get("name")))

        default_name_map: Dict[str, Any] = {nid: default_name for nid, default_name in id_name_pairs}
        info_results: List[Dict[str, Any]] = []
        # 优先批量命令；若插件未升级则自动回退单条命令。
        for id_chunk in _chunks([nid for nid, _ in id_name_pairs], _EXTRACT_BATCH_SIZE):
            try:
                chunk_res = await client.command(
                    "batch_get_nodes_info",
                    {"nodeIds": id_chunk},
                )
                if not isinstance(chunk_res, list):
                    raise RuntimeError(f"batch_get_nodes_info 返回异常: {type(chunk_res)}")
                for entry in chunk_res:
                    nid = str(entry.get("id") or entry.get("nodeId") or "")
                    if not nid:
                        continue
                    info_results.append(
                        {
                            "nodeId": nid,
                            "defaultName": default_name_map.get(nid),
                            "info": entry,
                        }
                    )
            except Exception:
                sem = asyncio.Semaphore(_EXTRACT_CONCURRENCY)

                async def _fetch_node_info(nid: str) -> Dict[str, Any]:
                    async with sem:
                        info = await client.command("get_node_info", {"nodeId": nid})
                    return {"nodeId": nid, "defaultName": default_name_map.get(nid), "info": info}

                fallback_results = await asyncio.gather(
                    *[_fetch_node_info(nid) for nid in id_chunk],
                    return_exceptions=True,
                )
                for fallback in fallback_results:
                    if isinstance(fallback, Exception):
                        continue
                    info_results.append(fallback)

        items: List[Dict[str, Any]] = []
        missing: List[str] = []
        for result in info_results:
            if isinstance(result, Exception):
                continue
            nid = str(result.get("nodeId"))
            info = result.get("info") or {}
            text = info.get("characters")
            if text is None:
                missing.append(nid)
                continue
            items.append(
                {
                    "nodeId": nid,
                    "name": info.get("name", result.get("defaultName")),
                    "type": "TEXT",
                    "text": text,
                }
            )
        return meta, items, missing
    finally:
        await client.close()


async def extract_current_page(
    host: str, port: int, channel: str,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[str]]:
    """兼容旧调用：等同整页抽取。"""
    return await extract_text_items(host, port, channel, scope="page")


async def apply_translations(
    host: str,
    port: int,
    channel: str,
    items: List[Dict[str, Any]],
    font_family: Optional[str] = None,
    font_size: Optional[float] = None,
    font_weight: Optional[int] = None,
    use_tls: bool = False,
) -> List[Dict[str, Any]]:
    """对每条含 translated 的 item 执行 set_text_content（可选 set_font）。"""
    cfg = MasterGoClientConfig(
        host=host, port=port, channel=channel, use_tls=use_tls
    )
    client = MasterGoWsClient(cfg)
    report: List[Dict[str, Any]] = []
    try:
        await client.connect()
        await client.join()
        for chunk in _chunks(items, _APPLY_BATCH_SIZE):
            payload_items: List[Dict[str, str]] = []
            invalid_rows: List[Dict[str, Any]] = []
            for it in chunk:
                nid = it.get("nodeId")
                translated = it.get("translated")
                if not nid or translated is None:
                    invalid_rows.append({"nodeId": nid, "ok": False, "error": "missing nodeId/translated"})
                    continue
                payload_items.append({"nodeId": str(nid), "text": str(translated)})
            report.extend(invalid_rows)
            if not payload_items:
                continue
            try:
                batch_result = await client.command(
                    "batch_set_text_content",
                    {"items": payload_items},
                )
                if not isinstance(batch_result, list):
                    raise RuntimeError(f"batch_set_text_content 返回异常: {type(batch_result)}")
                for row in batch_result:
                    nid = row.get("nodeId")
                    ok = bool(row.get("ok"))
                    if ok and font_family and nid:
                        try:
                            font_payload: Dict[str, Any] = {"nodeId": nid, "fontName": font_family}
                            if font_size is not None:
                                font_payload["fontSize"] = font_size
                            if font_weight is not None:
                                font_payload["fontWeight"] = font_weight
                            await client.command("set_font", font_payload)
                        except Exception as fe:
                            report.append({"nodeId": nid, "ok": False, "error": str(fe)})
                            continue
                    report.append(
                        {
                            "nodeId": nid,
                            "ok": ok,
                            "error": row.get("error") if not ok else None,
                        }
                    )
            except Exception:
                sem = asyncio.Semaphore(_APPLY_CONCURRENCY)

                async def _apply_one(payload: Dict[str, str]) -> Dict[str, Any]:
                    nid = payload.get("nodeId")
                    try:
                        async with sem:
                            await client.command("set_text_content", payload)
                            if font_family:
                                font_payload: Dict[str, Any] = {"nodeId": nid, "fontName": font_family}
                                if font_size is not None:
                                    font_payload["fontSize"] = font_size
                                if font_weight is not None:
                                    font_payload["fontWeight"] = font_weight
                                await client.command("set_font", font_payload)
                        return {"nodeId": nid, "ok": True}
                    except Exception as e:
                        return {"nodeId": nid, "ok": False, "error": str(e)}

                fallback = await asyncio.gather(
                    *[_apply_one(payload) for payload in payload_items],
                    return_exceptions=True,
                )
                for r in fallback:
                    if isinstance(r, Exception):
                        report.append({"nodeId": None, "ok": False, "error": str(r)})
                    else:
                        report.append(r)
        return report
    finally:
        await client.close()
