# MasterGo 设计翻译 & 审查 — 3.0

**状态**：可用（翻译 + 设计审查双功能）

## 功能

### 翻译
- 选中画板/整页 → 一键提取文本 → 火山翻译 → 回写画布
- 支持 19 种语言，含繁体、日韩、东南亚语种
- 金额符号自动替换（如 `$` → `¥`）

### 设计审查（新增）
- 结构检查：对比度、字号层级、间距体系、点击区域、组件复用、文案溢出、颜色多样性
- 视觉 AI 审查：Claude Vision 分析截图，5 维度评分（视觉层级/信息密度/一致性/空间节奏/可操作性）
- 自适应深度：小迭代轻量检查，大功能完整审查
- 问题定位：点击报告中的「定位」跳转到对应节点

## 目录

| 路径 | 说明 |
|------|------|
| `mastergo-plugin/` | MasterGo 插件：`manifest.json`、`code.js`、`ui.html`、`app.js` |
| `backend/` | Python 后端：翻译桥 + 审查引擎 |
| `backend/review_engine.py` | 结构检查引擎（7 项规则） |
| `backend/visual_review.py` | Claude Vision 视觉审查 |
| `backend/prompts/` | AI 审查 prompt 模板 |
| `docs/` | 架构说明 |
| `ops/` | macOS 开机自启脚本 |
| `快捷启动/` | 双击一键启动脚本 |

## 快速开始

### 1. 安装依赖

```bash
cd backend
pip install -r requirements.txt
```

### 2. 配置环境变量

复制 `.env.example` → `.env`，填入：

```
VOLC_ACCESSKEY=你的火山AK
VOLC_SECRETKEY=你的火山SK
ANTHROPIC_API_KEY=sk-ant-xxx（审查功能需要）
```

### 3. 启动服务

双击 `快捷启动/① 一键启动-MCP与翻译桥-3.0.command`，或：

```bash
bash scripts/start-mcp-and-translate.sh
```

### 4. 加载插件

MasterGo → 插件开发 → 导入本地插件 → 选择 `mastergo-plugin/manifest.json`

### 5. 使用

1. 「连接」页 → 连接 MCP（`127.0.0.1:9509`）
2. 翻译：「翻译」页 → 选语言 → 启动全流程
3. 审查：「审查」页 → 选中画板 → 开始审查

## 架构

详见 [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)
