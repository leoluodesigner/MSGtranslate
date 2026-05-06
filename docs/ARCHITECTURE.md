# 3.0 架构说明

## 逻辑分层

```mermaid
flowchart LR
  subgraph mg [MasterGo]
    UI[插件 ui.html]
    CODE[code.js 画布 API]
  end
  subgraph local [本机]
    BRIDGE[FastAPI 翻译桥 + 审查引擎]
  end
  subgraph cloud [云端]
    VOLC[火山翻译 API]
    CLAUDE[Claude Vision API]
  end
  UI -->|fetch /health /pipeline /review| BRIDGE
  BRIDGE -->|WebSocket| CODE
  BRIDGE -->|HTTPS| VOLC
  BRIDGE -->|HTTPS| CLAUDE
```

## HTTP 端点

| 端点 | 方法 | 说明 |
|------|------|------|
| `/health` | GET | 健康检查 |
| `/pipeline` | POST | 翻译全流程：提取 → 翻译 → 回写 |
| `/translate_extract` | POST | 仅提取+翻译（不回写） |
| `/review` | POST | 设计审查：结构检查 + 可选视觉 AI 审查 |

### `/review` 请求体

```json
{
  "channel": "频道ID",
  "node_id": "可选，指定节点ID",
  "max_depth": 10,
  "mode": "auto|structural|full",
  "screenshots": ["base64..."],
  "ws_use_tls": false
}
```

- `mode=structural`：仅结构检查（秒级）
- `mode=full`：结构 + 视觉 AI 审查（需 ANTHROPIC_API_KEY）
- `mode=auto`：有截图时完整，无截图时结构

### `/review` 响应

```json
{
  "ok": true,
  "report": {
    "summary": { "score": 78, "critical": 2, "warning": 5, "info": 3 },
    "issues": [...],
    "visualDimensions": [...]
  },
  "meta": { "source": "selection", "count": 166 },
  "log": [...]
}
```

## 插件命令（code.js）

| 命令 | 说明 |
|------|------|
| `get_document_info` | 获取文档基本信息 |
| `get_selection` | 获取当前选中 |
| `find_all` | 递归查找节点 |
| `batch_get_nodes_info` | 批量获取节点属性 |
| `extract_design_data` | 提取完整设计数据（含继承背景色） |
| `export_screenshot` | 导出节点为 PNG base64 |
| `scroll_to_node` | 滚动并选中指定节点 |

## 结构检查规则

| 检查项 | 数据来源 | 判断逻辑 |
|--------|----------|----------|
| 颜色对比度 | 文本 fills + 继承背景色 | WCAG AA，按标题/正文/辅助文字分级 |
| 字号层级 | fontSize | 同级 >3 种字号告警 |
| 间距体系 | padding/gap | 非 4 倍数、>10 种值告警 |
| 点击区域 | width/height | 名称含 btn/button 等关键词且 <44px |
| 组件复用 | componentId | 同名 INSTANCE 引用不同组件 |
| 文案溢出 | 字符数 × 字号 vs 容器宽度 | 估算超 120% 容器 |
| 颜色多样性 | fills 颜色值 | >15 种颜色告警 |

## 安全

- 密钥仅存在于本机 `backend/.env`，不进代码、不进 commit
- `manifest.json` 网络白名单仅放行 localhost:8787、localhost:9509
- Claude API 调用从 Python 后端发起，不经过插件 iframe

## 环境变量

| 变量 | 必需 | 说明 |
|------|------|------|
| `VOLC_ACCESSKEY` | 翻译 | 火山引擎 AK |
| `VOLC_SECRETKEY` | 翻译 | 火山引擎 SK |
| `VOLC_REGION` | 否 | 默认 cn-north-1 |
| `ANTHROPIC_API_KEY` | 审查 | Claude API key |
| `TRANSLATE_PORT` | 否 | 翻译桥端口，默认 8787 |
