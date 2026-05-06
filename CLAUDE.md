# MasterGo 设计翻译 & 审查 3.0

## 技术栈

- **插件前端**：原生 JS（无框架、无构建工具），MasterGo Plugin API
- **后端**：Python FastAPI + WebSocket（MCP Relay）
- **翻译**：火山引擎 Python SDK
- **视觉审查**：Claude Vision API（anthropic SDK）

## 关键约定

- 改 `app.js` 后必须运行 `node mastergo-plugin/embed-ui.mjs` 同步到 `ui.html`
- `code.js` 在 MasterGo 沙箱运行，`ui.html` 在 iframe 运行，通过 `postMessage` 通信
- 后端 `.env` 存密钥，不进代码、不进 commit
- 插件不直接调用外部 API，所有网络请求通过 localhost 后端代理

## 文件结构

```
3.0/
├── mastergo-plugin/    # 插件（code.js + ui.html + app.js）
├── backend/            # Python 后端（FastAPI）
│   ├── translate_service.py   # HTTP 端点（/health, /pipeline, /review）
│   ├── review_engine.py       # 结构检查引擎
│   ├── visual_review.py       # Claude Vision 视觉审查
│   ├── mg_ops.py              # MasterGo 节点操作
│   └── prompts/               # AI 审查 prompt 模板
├── docs/               # 架构说明
├── ops/                # macOS 开机自启
└── 快捷启动/            # 双击启动脚本
```

## 开发命令

```bash
# 构建插件 UI（改 app.js 后必跑）
cd mastergo-plugin && node embed-ui.mjs

# 启动后端
cd backend && python3 translate_service.py

# 安装依赖
cd backend && pip install -r requirements.txt
```

## API 端点

- `GET /health` — 健康检查
- `POST /pipeline` — 翻译全流程
- `POST /review` — 设计审查（结构 + 可选视觉 AI）

## 环境变量

- `VOLC_ACCESSKEY` / `VOLC_SECRETKEY` — 火山翻译
- `ANTHROPIC_API_KEY` — Claude 审查（可选）
