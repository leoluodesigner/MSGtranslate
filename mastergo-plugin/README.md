# MasterGo 插件 3.0

MasterGo 插件根目录。通过「链接本地插件」指向 `manifest.json` 即可加载。

## 文件

| 文件 | 说明 |
|------|------|
| `manifest.json` | 权限、网络白名单、入口声明 |
| `code.js` | 画布 API 命令服务（~2800 行） |
| `ui.html` | 自包含面板（内联样式 + app.js） |
| `app.js` | UI 逻辑源码，改完运行 `node embed-ui.mjs` 同步 |
| `embed-ui.mjs` | 将 app.js 内联进 ui.html |
| `styles.css` | 仅供参考，运行时以 ui.html 内 `<style>` 为准 |

## 功能 Tab

| Tab | 功能 |
|-----|------|
| 连接 | MCP WebSocket 连接管理 |
| 翻译 | 文本提取 → 火山翻译 → 回写 |
| 审查 | 设计质量检查（结构 + AI 视觉） |
| 关于 | 项目信息 |

## 开发

改 `app.js` 后必须运行：

```bash
node embed-ui.mjs
```

否则 MasterGo 不会加载新逻辑（不支持外链脚本）。
