#!/usr/bin/env python3
"""
火山机器翻译 HTTP 服务（官方 volcengine-python-sdk），供 Chrome 扩展与本机 CLI 调用。
"""

from __future__ import annotations

import errno
import json
import os
import sys
import time
import warnings

# macOS 系统 Python 常用 LibreSSL；须在 import urllib3 之前注册，否则 import 时就会 warn
warnings.filterwarnings("ignore", message=r".*urllib3 v2 only supports OpenSSL.*")

from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from volcenginesdkcore.api_client import ApiClient
from volcenginesdkcore.configuration import Configuration
from volcenginesdktranslate20250301 import TRANSLATE20250301Api
from volcenginesdktranslate20250301 import TranslateTextRequest

from currency_rules import (
    apply_currency_code_rule,
    currency_code_for_target_lang,
    should_apply_currency_rule,
)
import mg_ops
import review_engine

load_dotenv()

app = FastAPI(title="MasterGo Translate Bridge", version="0.1.0")
# allow_credentials 与 allow_origins=["*"] 不可同时使用（浏览器 CORS 规范），否则 OPTIONS 预检易 400
# allow_private_network：HTTPS 页（MasterGo）访问 http://127.0.0.1 时，POST 预检需此项，否则 fetch 报 Failed to fetch
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_private_network=True,
)

_BATCH = 20

# 火山 TranslateText 使用 ISO 风格码（如 zh、ja），与常见简写不一致时在此映射
_VOLC_LANG_ALIASES: Dict[str, str] = {
    "cn": "zh",
    "zh-cn": "zh",
    "zh-hans": "zh",
    "zh_cn": "zh",
    "cmn": "zh",
    "jp": "ja",
    "ja-jp": "ja",
    # 火山文档为 zh-Hant* 大小写敏感写法；UI/本地存储可用小写别名
    "zh-hant": "zh-Hant",
    "zh-hant-hk": "zh-Hant-hk",
    "zh_hant_hk": "zh-Hant-hk",
    "zh-hk": "zh-Hant-hk",
    "zh-hant-tw": "zh-Hant-tw",
    "zh_hant_tw": "zh-Hant-tw",
    "zh-tw": "zh-Hant-tw",
}


def _normalize_volc_lang(code: Optional[str]) -> Optional[str]:
    """
    将扩展/UI 里习惯的 cn、jp 等转为火山接口接受的 source/target 语言码。
    未命中映射时保持用户原样（去除首尾空格）。
    """
    if code is None or not str(code).strip():
        return None
    raw = str(code).strip()
    key = raw.lower().replace("_", "-")
    return _VOLC_LANG_ALIASES.get(key, raw)


class TranslateExtractRequest(BaseModel):
    """与 extract_cli 输出结构兼容。"""

    items: List[Dict[str, Any]]
    target_language: str = Field(..., description="如 en、ja")
    source_language: Optional[str] = Field(None, description="可留空自动检测")


class PipelineRequest(BaseModel):
    """Chrome 扩展一键：抽取 → 火山翻译 → 回写。"""

    ws_host: str = Field(default="127.0.0.1")
    ws_port: int = Field(default=9509)
    channel: str = Field(..., description="与 MasterGo 插件一致")
    target_language: str = Field(..., description="目标语言代码")
    source_language: Optional[str] = Field(None)
    font_family: Optional[str] = None
    font_size: Optional[float] = None
    font_weight: Optional[int] = None
    scope: str = Field(
        default="page",
        description="page=整页；selection=仅选中范围内的文本节点，未选中时回退整页",
    )
    ws_use_tls: bool = Field(
        default=False,
        description="True 时用 wss（MasterGo 插件页为 HTTPS 时与浏览器 wss 一致）",
    )


def _build_api() -> TRANSLATE20250301Api:
    cfg = Configuration()
    cfg.ak = os.environ.get("VOLC_ACCESSKEY", "")
    cfg.sk = os.environ.get("VOLC_SECRETKEY", "")
    cfg.region = os.environ.get("VOLC_REGION", "cn-north-1")
    if not cfg.ak or not cfg.sk:
        raise HTTPException(
            status_code=500,
            detail="缺少环境变量 VOLC_ACCESSKEY / VOLC_SECRETKEY",
        )
    return TRANSLATE20250301Api(api_client=ApiClient(cfg))


def _translate_items_inplace(
    items: List[Dict[str, Any]],
    target_language: str,
    source_language: Optional[str],
    api: TRANSLATE20250301Api,
) -> None:
    """为 items 填入 translated。"""
    texts: List[str] = []
    index_map: List[int] = []
    for i, it in enumerate(items):
        t = it.get("text")
        if t is None or str(t).strip() == "":
            continue
        texts.append(str(t))
        index_map.append(i)
    translations: Dict[int, str] = {}
    for start in range(0, len(texts), _BATCH):
        chunk = texts[start : start + _BATCH]
        mapped = index_map[start : start + _BATCH]
        outs = _translate_chunk(
            api,
            chunk,
            target_language,
            source_language,
        )
        for idx, tr in zip(mapped, outs):
            translations[idx] = tr
    for i, it in enumerate(items):
        if i in translations:
            it["translated"] = translations[i]
        else:
            it["translated"] = it.get("text", "")


def _translate_chunk(
    api: TRANSLATE20250301Api,
    texts: List[str],
    target_language: str,
    source_language: Optional[str],
) -> List[str]:
    tgt = _normalize_volc_lang(target_language) or ""
    if not tgt:
        raise ValueError("target_language 不能为空")
    src = _normalize_volc_lang(source_language)
    body = TranslateTextRequest(
        target_language=tgt,
        text_list=texts,
    )
    if src:
        body.source_language = src
    resp = api.translate_text(body)
    if not resp.translation_list:
        return [""] * len(texts)
    out = [item.translation or "" for item in resp.translation_list]
    if len(out) != len(texts):
        raise RuntimeError(f"翻译条数不一致: 请求 {len(texts)} 返回 {len(out)}")
    return out


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/translate_extract")
def translate_extract(req: TranslateExtractRequest) -> dict:
    """
    输入 items（含 nodeId + text），输出每项增加 translated 字段。
    """
    api = _build_api()
    items = [dict(x) for x in req.items]
    try:
        _translate_items_inplace(
            items, req.target_language, req.source_language, api
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return {"items": items}


@app.post("/pipeline")
async def pipeline(req: PipelineRequest) -> dict:
    """
    抽取当前页 → 翻译 → 回写；返回日志式结果（扩展可展示）。
    """
    log: List[str] = []
    try:
        api = _build_api()
    except HTTPException as e:
        detail = e.detail
        msg = detail if isinstance(detail, str) else str(detail)
        return {"ok": False, "log": [msg]}

    try:
        t0_total = time.perf_counter()
        log.append("extract: 开始")
        t0_extract = time.perf_counter()
        scope = (req.scope or "page").strip().lower()
        if scope not in ("page", "selection"):
            scope = "page"
        meta, items, missing = await mg_ops.extract_text_items(
            req.ws_host,
            req.ws_port,
            req.channel,
            scope=scope,
            use_tls=req.ws_use_tls,
        )
        log.append(
            f"extract: scope={scope} "
            f"selectionCount={meta.get('selectionCount')} "
            f"fallback={meta.get('selectionFallback')} "
            f"文本节点 {len(items)}，缺 characters 的节点 {len(missing)}"
        )
        if missing:
            log.append("warn: 请应用 docs/required-plugin-patch.md，否则无法读出文字")
        extract_ms = int((time.perf_counter() - t0_extract) * 1000)
        log.append(f"extract: 耗时 {extract_ms}ms")

        log.append("translate: 开始")
        t0_translate = time.perf_counter()
        _src = _normalize_volc_lang(req.source_language)
        _tgt = _normalize_volc_lang(req.target_language)
        log.append(
            f"translate: 源语言={_src or '自动检测'}, 目标语言={_tgt}（已按火山码规范映射，如 cn→zh）"
        )
        _translate_items_inplace(
            items, req.target_language, req.source_language, api
        )
        log.append(f"translate: 完成 {len(items)} 条")
        translate_ms = int((time.perf_counter() - t0_translate) * 1000)
        log.append(f"translate: 耗时 {translate_ms}ms")

        target_currency = currency_code_for_target_lang(req.target_language)
        if target_currency:
            currency_hit = 0
            for it in items:
                src_text = str(it.get("text") or "")
                tr_text = str(it.get("translated") or "")
                if should_apply_currency_rule(src_text, tr_text):
                    it["translated"] = apply_currency_code_rule(
                        tr_text, target_currency
                    )
                    currency_hit += 1
            log.append(
                f"rule_currency_code: 目标币种={target_currency} 命中 {currency_hit} 条"
            )
        else:
            log.append("rule_currency_code: 未找到目标语言对应币种，已跳过")

        log.append("apply: 开始")
        t0_apply = time.perf_counter()
        report = await mg_ops.apply_translations(
            req.ws_host,
            req.ws_port,
            req.channel,
            items,
            req.font_family,
            req.font_size,
            req.font_weight,
            use_tls=req.ws_use_tls,
        )
        failed = [r for r in report if not r.get("ok")]
        log.append(f"apply: 成功 {len(report) - len(failed)} 失败 {len(failed)}")
        for r in failed[:20]:
            log.append(f"apply_err: {r.get('nodeId')} {r.get('error')}")
        if len(failed) > 20:
            log.append("apply_err: ... 更多见 applyReport")
        apply_ms = int((time.perf_counter() - t0_apply) * 1000)
        total_ms = int((time.perf_counter() - t0_total) * 1000)
        log.append(f"apply: 耗时 {apply_ms}ms")
        log.append(f"pipeline: 总耗时 {total_ms}ms")
        source_chars = int(
            sum(len(str(it.get("text") or "")) for it in items)
        )
        translated_chars = int(
            sum(len(str(it.get("translated") or "")) for it in items)
        )
        text_nodes = int(len(items))
        stats = {
            "text_nodes": text_nodes,
            "source_chars": source_chars,
            "translated_chars": translated_chars,
            "extract_ms": extract_ms,
            "translate_ms": translate_ms,
            "apply_ms": apply_ms,
            "total_ms": total_ms,
        }
        log.append("stats_json: " + json.dumps(stats, ensure_ascii=False))
        return {
            "ok": len(failed) == 0,
            "meta": meta,
            "missing_characters_node_ids": missing,
            "applyReport": report,
            "log": log,
            "stats": stats,
        }
    except Exception as e:
        log.append(f"error: {e}")
        return {"ok": False, "log": log, "error": str(e)}


# ---------------------------------------------------------------------------
# 设计审查端点
# ---------------------------------------------------------------------------

class ReviewRequest(BaseModel):
    """设计审查请求。"""
    ws_host: str = Field(default="127.0.0.1")
    ws_port: int = Field(default=9509)
    channel: str = Field(..., description="与 MasterGo 插件一致的 channel")
    node_id: Optional[str] = Field(None, description="指定审查的节点 ID，留空则审查选中/当前页")
    max_depth: int = Field(default=10, description="节点遍历最大深度")
    ws_use_tls: bool = Field(default=False)
    screenshots: Optional[List[str]] = Field(None, description="PNG base64 截图列表，传入则启用视觉审查")
    mode: str = Field(default="auto", description="auto=自适应(1-2画板轻量,3+完整); structural=仅结构; full=结构+视觉")


@app.post("/review")
async def review(req: ReviewRequest) -> dict:
    """
    设计审查：提取节点数据 → 结构检查 → (可选)视觉AI审查 → 返回报告。
    """
    from mastergo_client import MasterGoClientConfig, MasterGoWsClient

    log: List[str] = []
    cfg = MasterGoClientConfig(
        host=req.ws_host, port=req.ws_port, channel=req.channel, use_tls=req.ws_use_tls,
    )
    client = MasterGoWsClient(cfg)
    try:
        await client.connect()
        await client.join()
        log.append("connected: MCP relay")

        # 1. 提取设计数据
        extract_params: Dict[str, Any] = {"maxDepth": req.max_depth}
        if req.node_id:
            extract_params["nodeId"] = req.node_id

        t0 = time.perf_counter()
        design_data = await client.command("extract_design_data", extract_params)
        extract_ms = int((time.perf_counter() - t0) * 1000)
        nodes = design_data.get("nodes", [])
        meta = design_data.get("meta", {})
        log.append(f"extract: {len(nodes)} nodes, {extract_ms}ms")

        # 2. 结构检查
        t1 = time.perf_counter()
        structural_report = review_engine.run_structural_review(nodes)
        check_ms = int((time.perf_counter() - t1) * 1000)
        log.append(f"structural: {structural_report['summary']['total_issues']} issues, {check_ms}ms")

        # 3. 判断是否需要视觉审查
        need_visual = False
        if req.mode == "full":
            need_visual = True
        elif req.mode == "auto" and req.screenshots:
            # 自适应：有截图就做视觉审查
            need_visual = True
        elif req.mode == "structural":
            need_visual = False

        visual_report = None
        visual_ms = 0
        if need_visual and req.screenshots:
            try:
                import visual_review
                t2 = time.perf_counter()
                # 对第一张截图做视觉审查（后续可扩展为多张）
                visual_report = visual_review.visual_review(
                    image_base64=req.screenshots[0],
                    design_data=design_data,
                )
                visual_ms = int((time.perf_counter() - t2) * 1000)
                log.append(f"visual: score={visual_report.get('overallScore', '?')}, {visual_ms}ms")
            except Exception as ve:
                log.append(f"visual_warn: {ve}")

        # 4. 合并报告
        total_ms = extract_ms + check_ms + visual_ms
        log.append(f"total: {total_ms}ms")

        merged_report = _merge_reports(structural_report, visual_report)

        return {
            "ok": True,
            "report": merged_report,
            "meta": meta,
            "log": log,
        }
    except Exception as e:
        log.append(f"error: {e}")
        return {"ok": False, "log": log, "error": str(e)}
    finally:
        await client.close()


def _merge_reports(structural: Dict[str, Any], visual: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """合并结构检查和视觉审查报告。"""
    if not visual:
        return structural

    structural_issues = structural.get("issues", [])
    visual_dims = visual.get("dimensions", [])

    # 将视觉问题转化为统一格式
    visual_issues: List[Dict[str, Any]] = []
    for dim in visual_dims:
        dim_name = dim.get("name", "")
        for issue in dim.get("issues", []):
            visual_issues.append({
                "severity": issue.get("severity", "info"),
                "category": f"visual-{dim_name}",
                "title": issue.get("title", ""),
                "description": issue.get("description", ""),
                "nodeId": None,
                "nodeName": issue.get("location"),
                "suggestion": issue.get("suggestion"),
                "source": "ai",
            })

    all_issues = structural_issues + visual_issues
    severity_order = {"critical": 0, "warning": 1, "info": 2}
    all_issues.sort(key=lambda x: severity_order.get(x.get("severity", "info"), 2))

    critical = sum(1 for i in all_issues if i["severity"] == "critical")
    warning = sum(1 for i in all_issues if i["severity"] == "warning")
    info = sum(1 for i in all_issues if i["severity"] == "info")

    # 综合评分：结构分和视觉分加权平均
    struct_score = structural.get("summary", {}).get("score", 100)
    visual_score = visual.get("overallScore", struct_score)
    final_score = int(struct_score * 0.6 + visual_score * 0.4)

    return {
        "summary": {
            "total_issues": len(all_issues),
            "critical": critical,
            "warning": warning,
            "info": info,
            "score": final_score,
            "structuralScore": struct_score,
            "visualScore": visual_score,
        },
        "issues": all_issues,
        "visualDimensions": visual_dims,
        "visualSummary": visual.get("summary"),
    }


def main() -> None:
    import uvicorn

    host = os.environ.get("TRANSLATE_BIND", "127.0.0.1")
    port = int(os.environ.get("TRANSLATE_PORT", "8787"))
    try:
        uvicorn.run(app, host=host, port=port)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE or "address already in use" in str(exc).lower():
            print(
                "\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
                "\n翻译桥端口已被占用（通常表示「③」已在另一个窗口运行，无需再开一份）。"
                f"\n当前配置: {host}:{port}"
                "\n查看占用进程:  lsof -iTCP:%s -sTCP:LISTEN"
                "\n或换端口启动:  export TRANSLATE_PORT=8877  再运行「③」"
                "\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                % port,
                file=sys.stderr,
            )
            sys.exit(1)
        raise


if __name__ == "__main__":
    main()
