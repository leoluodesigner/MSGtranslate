"""
视觉层审查：调用 Claude Vision 分析设计稿截图。
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import anthropic

_PROMPT_PATH = Path(__file__).parent / "prompts" / "visual_review.txt"


def _load_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


def _build_client() -> anthropic.Anthropic:
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        raise RuntimeError("缺少环境变量 ANTHROPIC_API_KEY")
    return anthropic.Anthropic(api_key=api_key)


def visual_review(
    image_base64: str,
    design_data: Optional[Dict[str, Any]] = None,
    model: str = "claude-sonnet-4-20250514",
) -> Dict[str, Any]:
    """
    对设计稿截图执行 AI 视觉审查。

    :param image_base64: PNG base64 编码的截图
    :param design_data: 可选的结构数据（extract_design_data 返回值），作为补充上下文
    :param model: Claude 模型 ID
    :return: { dimensions, overallScore, summary }
    """
    client = _build_client()
    prompt = _load_prompt()

    # 构建消息内容
    content: List[Dict[str, Any]] = []

    # 截图
    content.append({
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/png",
            "data": image_base64,
        },
    })

    # 结构数据（如有）
    if design_data:
        nodes = design_data.get("nodes", [])
        meta = design_data.get("meta", {})
        # 精简结构数据，只传关键信息给 AI
        compact = {
            "meta": meta,
            "nodeCount": len(nodes),
            "textNodes": [
                {
                    "name": n.get("name"),
                    "fontSize": n.get("fontSize"),
                    "fontWeight": n.get("fontWeight"),
                    "characters": (n.get("characters") or "")[:50],
                    "width": n.get("width"),
                    "height": n.get("height"),
                }
                for n in nodes if n.get("type") == "TEXT"
            ][:30],  # 最多传 30 个文本节点
            "layoutNodes": [
                {
                    "name": n.get("name"),
                    "type": n.get("type"),
                    "width": n.get("width"),
                    "height": n.get("height"),
                    "flexMode": n.get("flexMode"),
                    "itemSpacing": n.get("itemSpacing"),
                    "paddingLeft": n.get("paddingLeft"),
                    "paddingRight": n.get("paddingRight"),
                }
                for n in nodes if n.get("flexMode")
            ][:20],
        }
        content.append({
            "type": "text",
            "text": f"\n\n补充结构数据（JSON）：\n```json\n{json.dumps(compact, ensure_ascii=False, indent=2)}\n```",
        })

    # 调用 Claude
    message = client.messages.create(
        model=model,
        max_tokens=4096,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    *content,
                ],
            }
        ],
    )

    # 解析响应
    response_text = message.content[0].text
    return _parse_response(response_text)


def _parse_response(text: str) -> Dict[str, Any]:
    """从 Claude 响应中提取 JSON。"""
    # 尝试直接解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 尝试从 markdown code block 中提取
    import re
    match = re.search(r"```(?:json)?\s*\n(.*?)\n```", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # 解析失败，返回原始文本
    return {
        "dimensions": [],
        "overallScore": 0,
        "summary": text[:500],
        "parseError": True,
    }
