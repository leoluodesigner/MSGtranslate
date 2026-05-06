/**
 * 将 app.js 嵌入 ui.html（MasterGo 多数环境下外链脚本不生效）。
 * 用法：在本目录执行 `node embed-ui.mjs`
 */
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const appPath = path.join(__dirname, "app.js");
const uiPath = path.join(__dirname, "ui.html");

const app = fs.readFileSync(appPath, "utf8");
let ui = fs.readFileSync(uiPath, "utf8");

const startMark = "<script>\n";
const endMark = "\n  </script>";
const i0 = ui.indexOf(startMark);
const i1 = ui.indexOf(endMark, i0 + 1);
if (i0 === -1 || i1 === -1) {
  console.error("ui.html 中未找到内联 script 区间，请手动检查。");
  process.exit(1);
}
ui = ui.slice(0, i0 + startMark.length) + app + ui.slice(i1);
fs.writeFileSync(uiPath, ui);
console.log("已写入", uiPath);
