"""
设计稿结构层审查引擎。
接收 MasterGo 节点 JSON，执行规则检查，输出结构化问题列表。
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# WCAG 对比度计算
# ---------------------------------------------------------------------------

def _srgb_to_linear(c: float) -> float:
    """sRGB [0,1] → linear [0,1]。"""
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _relative_luminance(r: float, g: float, b: float) -> float:
    """计算相对亮度（WCAG 2.x）。r/g/b 范围 0-1。"""
    return 0.2126 * _srgb_to_linear(r) + 0.7152 * _srgb_to_linear(g) + 0.0722 * _srgb_to_linear(b)


def contrast_ratio(rgb1: Tuple[float, float, float], rgb2: Tuple[float, float, float]) -> float:
    """两色对比度（1:1 ~ 21:1）。"""
    l1 = _relative_luminance(*rgb1)
    l2 = _relative_luminance(*rgb2)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _parse_hex_color(hex_str: str) -> Optional[Tuple[float, float, float]]:
    """#RRGGBB or #RGB → (r, g, b) 0-1。"""
    h = hex_str.lstrip("#")
    if len(h) == 3:
        h = h[0]*2 + h[1]*2 + h[2]*2
    if len(h) != 6:
        return None
    try:
        return (int(h[0:2], 16)/255, int(h[2:4], 16)/255, int(h[4:6], 16)/255)
    except ValueError:
        return None


def _fill_to_rgb(fill: Dict[str, Any]) -> Optional[Tuple[float, float, float]]:
    """从 MasterGo fill 对象提取 RGB。"""
    if not fill or fill.get("type") != "SOLID":
        return None
    color = fill.get("color", {})
    r = color.get("r", 0)
    g = color.get("g", 0)
    b = color.get("b", 0)
    # MasterGo 的 r/g/b 范围是 0-1
    return (r, g, b)


# ---------------------------------------------------------------------------
# 节点数据提取
# ---------------------------------------------------------------------------

def _extract_text_color(node: Dict[str, Any]) -> Optional[Tuple[float, float, float]]:
    """提取文本节点的填充色（前景色）。"""
    fills = node.get("fills", [])
    for f in fills:
        rgb = _fill_to_rgb(f)
        if rgb:
            return rgb
    return None


def _extract_bg_color(node: Dict[str, Any]) -> Optional[Tuple[float, float, float]]:
    """提取背景色：优先用 effectiveBg（继承的），其次取自身 fills。"""
    # 优先使用 code.js 传递的有效背景色
    eff_bg = node.get("effectiveBg")
    if eff_bg:
        r = eff_bg.get("r", 0)
        g = eff_bg.get("g", 0)
        b = eff_bg.get("b", 0)
        return (r, g, b)
    # 回退：取自身 fills
    fills = node.get("fills", [])
    for f in fills:
        rgb = _fill_to_rgb(f)
        if rgb:
            return rgb
    return None


def _classify_text_role(node: Dict[str, Any]) -> str:
    """
    根据字号和字重判断文本角色。
    返回: 'heading', 'subheading', 'body', 'caption'
    """
    font_size = node.get("fontSize", 14)
    font_weight = node.get("fontWeight", 400)

    if font_size >= 24 or (font_size >= 20 and font_weight >= 600):
        return "heading"
    elif font_size >= 18 or (font_size >= 16 and font_weight >= 600):
        return "subheading"
    elif font_size >= 12:
        return "body"
    else:
        return "caption"


# WCAG AA 对比度要求（按文本角色）
CONTRAST_REQUIREMENTS = {
    "heading": 3.0,      # 大文本（>=18pt 或 >=14pt bold）: 3:1
    "subheading": 3.0,   # 同上
    "body": 4.5,         # 正文: 4.5:1
    "caption": 4.5,      # 辅助文字: 4.5:1
}


# ---------------------------------------------------------------------------
# 检查函数
# ---------------------------------------------------------------------------

Issue = Dict[str, Any]


def check_contrast(nodes: List[Dict[str, Any]]) -> List[Issue]:
    """检查文本与背景色对比度。按文本角色（标题/正文/辅助）分别判断。"""
    issues: List[Issue] = []
    for node in nodes:
        if node.get("type") != "TEXT":
            continue
        text_rgb = _extract_text_color(node)
        bg_rgb = _extract_bg_color(node)
        if not text_rgb or not bg_rgb:
            continue
        ratio = contrast_ratio(text_rgb, bg_rgb)

        # 按文本角色分类，使用不同的对比度要求
        role = _classify_text_role(node)
        min_ratio = CONTRAST_REQUIREMENTS.get(role, 4.5)
        role_label = {"heading": "标题", "subheading": "副标题", "body": "正文", "caption": "辅助文字"}.get(role, role)

        if ratio < min_ratio:
            severity = "critical" if ratio < 3.0 else "warning"
            issues.append({
                "severity": severity,
                "category": "contrast",
                "title": f"{role_label}对比度不足",
                "description": (
                    f"对比度 {ratio:.1f}:1，{role_label}（{node.get('fontSize', '?')}px）"
                    f"最低要求 {min_ratio}:1（WCAG AA）"
                ),
                "nodeId": node.get("id"),
                "nodeName": node.get("name"),
                "suggestion": "加深文字颜色或提亮背景色",
            })
    return issues


def check_font_hierarchy(nodes: List[Dict[str, Any]]) -> List[Issue]:
    """检查同级文本节点字号层级是否清晰。"""
    issues: List[Issue] = []
    # 按 parent 分组
    parent_map: Dict[str, List[Dict[str, Any]]] = {}
    for node in nodes:
        if node.get("type") != "TEXT":
            continue
        pid = node.get("parentId", "__root__")
        parent_map.setdefault(pid, []).append(node)

    for pid, siblings in parent_map.items():
        font_sizes = {}
        for n in siblings:
            fs = n.get("fontSize", 14)
            font_sizes.setdefault(fs, []).append(n)
        # 同级超过 3 种字号 → 警告
        if len(font_sizes) > 3:
            sizes_str = ", ".join(f"{s}px({len(ns)}个)" for s, ns in sorted(font_sizes.items()))
            issues.append({
                "severity": "warning",
                "category": "typography",
                "title": "字号层级过多",
                "description": f"同级区域使用了 {len(font_sizes)} 种字号：{sizes_str}",
                "nodeId": None,
                "nodeName": None,
                "suggestion": "建议同级区域控制在 2-3 种字号以内",
            })
    return issues


def check_spacing_consistency(nodes: List[Dict[str, Any]]) -> List[Issue]:
    """检查间距是否使用了 token 化数值（是否成体系）。"""
    issues: List[Issue] = []
    spacing_values: Dict[float, int] = {}

    for node in nodes:
        # 收集 padding 和 gap 值
        for prop in ("paddingLeft", "paddingRight", "paddingTop", "paddingBottom"):
            val = node.get(prop)
            if val and val > 0:
                spacing_values[val] = spacing_values.get(val, 0) + 1
        gap = node.get("itemSpacing") or node.get("gap")
        if gap and gap > 0:
            spacing_values[gap] = spacing_values.get(gap, 0) + 1

    if not spacing_values:
        return issues

    # 检查是否集中在 4 的倍数（常见 token 体系）
    non_aligned = [v for v in spacing_values if v % 4 != 0]
    if len(non_aligned) > 3:
        vals_str = ", ".join(f"{v}px" for v in sorted(non_aligned)[:5])
        issues.append({
            "severity": "info",
            "category": "spacing",
            "title": "间距未对齐 4px 网格",
            "description": f"发现非 4 倍数间距：{vals_str}",
            "nodeId": None,
            "nodeName": None,
            "suggestion": "建议间距对齐 4px 或 8px 网格体系",
        })

    # 检查间距种类是否过多（>10 种不同值）
    if len(spacing_values) > 10:
        issues.append({
            "severity": "warning",
            "category": "spacing",
            "title": "间距值过于分散",
            "description": f"共 {len(spacing_values)} 种不同间距值，可能缺乏统一 token",
            "nodeId": None,
            "nodeName": None,
            "suggestion": "建议建立间距 token 体系，控制在 6-8 种以内",
        })

    return issues


def check_tap_target(nodes: List[Dict[str, Any]]) -> List[Issue]:
    """检查可交互元素点击区域是否 ≥ 44px（移动端标准）。"""
    issues: List[Issue] = []
    interactive_types = {"FRAME", "RECTANGLE", "ELLIPSE", "COMPONENT", "INSTANCE"}

    for node in nodes:
        ntype = node.get("type", "")
        name = (node.get("name") or "").lower()
        # 推断可交互：名称包含按钮/链接/点击等关键词，或类型为按钮组件
        is_interactive = any(kw in name for kw in ("btn", "button", "链接", "link", "点击", "tap", "icon"))
        if not is_interactive:
            continue
        if ntype not in interactive_types:
            continue
        w = node.get("width", 0)
        h = node.get("height", 0)
        if w > 0 and w < 44:
            issues.append({
                "severity": "warning",
                "category": "tap-target",
                "title": "点击区域过小",
                "description": f"「{node.get('name', '')}」宽度仅 {w:.0f}px，低于 44px 最小标准",
                "nodeId": node.get("id"),
                "nodeName": node.get("name"),
                "suggestion": "增大点击区域至至少 44×44px",
            })
        if h > 0 and h < 44:
            issues.append({
                "severity": "warning",
                "category": "tap-target",
                "title": "点击区域过小",
                "description": f"「{node.get('name', '')}」高度仅 {h:.0f}px，低于 44px 最小标准",
                "nodeId": node.get("id"),
                "nodeName": node.get("name"),
                "suggestion": "增大点击区域至至少 44×44px",
            })
    return issues


def check_component_reuse(nodes: List[Dict[str, Any]]) -> List[Issue]:
    """检查同名节点是否使用了不同组件实例。"""
    issues: List[Issue] = []
    # 按名称分组 INSTANCE 节点
    name_map: Dict[str, List[Dict[str, Any]]] = {}
    for node in nodes:
        if node.get("type") != "INSTANCE":
            continue
        comp_id = node.get("componentId") or node.get("componentId")
        name = node.get("name", "__unnamed__")
        name_map.setdefault(name, []).append(node)

    for name, instances in name_map.items():
        if len(instances) < 2:
            continue
        comp_ids = set(inst.get("componentId", "") for inst in instances)
        if len(comp_ids) > 1:
            issues.append({
                "severity": "warning",
                "category": "consistency",
                "title": "同名组件引用不一致",
                "description": f"「{name}」有 {len(instances)} 个实例但引用了 {len(comp_ids)} 个不同组件",
                "nodeId": instances[0].get("id"),
                "nodeName": name,
                "suggestion": "统一使用同一个组件",
            })
    return issues


def check_text_overflow(nodes: List[Dict[str, Any]]) -> List[Issue]:
    """检查文本是否可能溢出容器。"""
    issues: List[Issue] = []
    for node in nodes:
        if node.get("type") != "TEXT":
            continue
        text = node.get("characters", "")
        w = node.get("width", 0)
        fs = node.get("fontSize", 14)
        if not text or w <= 0 or fs <= 0:
            continue
        # 粗略估算：每个字符约 0.6 * fontSize 宽度（中文约 1.0）
        char_count = len(text)
        # 中文字符占比
        cjk_count = sum(1 for c in text if '一' <= c <= '鿿')
        latin_count = char_count - cjk_count
        estimated_width = cjk_count * fs + latin_count * fs * 0.55
        if estimated_width > w * 1.2:  # 超过容器 120% 视为溢出风险
            issues.append({
                "severity": "info",
                "category": "overflow",
                "title": "文本可能溢出",
                "description": (
                    f"「{node.get('name', '')}」估算文本宽度 "
                    f"~{estimated_width:.0f}px，容器仅 {w:.0f}px"
                ),
                "nodeId": node.get("id"),
                "nodeName": node.get("name"),
                "suggestion": "缩短文案或增大容器宽度",
            })
    return issues


def check_color_diversity(nodes: List[Dict[str, Any]]) -> List[Issue]:
    """检查颜色使用是否过于分散。"""
    issues: List[Issue] = []
    colors: Dict[str, int] = {}

    def _rgb_to_hex(r: float, g: float, b: float) -> str:
        return f"#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}"

    for node in nodes:
        fills = node.get("fills", [])
        for f in fills:
            rgb = _fill_to_rgb(f)
            if rgb:
                hex_c = _rgb_to_hex(*rgb)
                colors[hex_c] = colors.get(hex_c, 0) + 1

    # 超过 15 种颜色 → 警告
    if len(colors) > 15:
        top5 = sorted(colors.items(), key=lambda x: -x[1])[:5]
        top_str = ", ".join(f"{c}({n}次)" for c, n in top5)
        issues.append({
            "severity": "info",
            "category": "color",
            "title": "颜色使用过于分散",
            "description": f"共 {len(colors)} 种颜色，Top5：{top_str}",
            "nodeId": None,
            "nodeName": None,
            "suggestion": "建议收敛颜色至设计 token 体系",
        })
    return issues


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

ALL_CHECKS = [
    check_contrast,
    check_font_hierarchy,
    check_spacing_consistency,
    check_tap_target,
    check_component_reuse,
    check_text_overflow,
    check_color_diversity,
]


def run_structural_review(nodes: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    执行全部结构检查，返回审查报告。

    :param nodes: 从 MasterGo 提取的节点列表（含 id, name, type, fills, fontSize 等属性）
    :return: { summary, issues }
    """
    all_issues: List[Issue] = []
    for check_fn in ALL_CHECKS:
        try:
            all_issues.extend(check_fn(nodes))
        except Exception as e:
            all_issues.append({
                "severity": "info",
                "category": "system",
                "title": f"检查异常: {check_fn.__name__}",
                "description": str(e),
                "nodeId": None,
                "nodeName": None,
                "suggestion": None,
            })

    severity_order = {"critical": 0, "warning": 1, "info": 2}
    all_issues.sort(key=lambda x: severity_order.get(x.get("severity", "info"), 2))

    critical = sum(1 for i in all_issues if i["severity"] == "critical")
    warning = sum(1 for i in all_issues if i["severity"] == "warning")
    info = sum(1 for i in all_issues if i["severity"] == "info")

    # 简单评分：100 分起，每个 critical -15，warning -8，info -2
    score = max(0, 100 - critical * 15 - warning * 8 - info * 2)

    return {
        "summary": {
            "total_issues": len(all_issues),
            "critical": critical,
            "warning": warning,
            "info": info,
            "score": score,
        },
        "issues": all_issues,
    }
