/**
 * MasterGo 插件 3.0：MCP WebSocket + 本机翻译桥（与 1.0 Chrome 扩展等价能力）。
 * @file app.js
 */

(function () {
  "use strict";

  const PIPELINE_TIMEOUT_MS = 30 * 60 * 1000;
  const LS_PREFIX = "mg_tr20_";

  /**
   * 目标语言下拉选项（火山接口码 + 金额规则币种）。
   * 展示格式：名称 · 缩写 · 币种字母码（如 USD/CNY）。
   * @type {ReadonlyArray<{ code: string, name: string, abbr: string, currency: string }>}
   */
  const TARGET_LANG_OPTIONS = [
    { code: "zh", name: "中文（简体）", abbr: "zh", currency: "CNY" },
    { code: "zh-Hant", name: "中文（繁体）", abbr: "zh-Hant", currency: "TWD" },
    { code: "zh-Hant-hk", name: "中文（香港繁体）", abbr: "zh-Hant-hk", currency: "HKD" },
    { code: "zh-Hant-tw", name: "中文（台湾繁体）", abbr: "zh-Hant-tw", currency: "TWD" },
    { code: "en", name: "英语", abbr: "en", currency: "USD" },
    { code: "ja", name: "日语", abbr: "ja", currency: "JPY" },
    { code: "ko", name: "韩语", abbr: "ko", currency: "KRW" },
    { code: "fr", name: "法语", abbr: "fr", currency: "EUR" },
    { code: "de", name: "德语", abbr: "de", currency: "EUR" },
    { code: "es", name: "西班牙语", abbr: "es", currency: "EUR" },
    { code: "it", name: "意大利语", abbr: "it", currency: "EUR" },
    { code: "pt", name: "葡萄牙语", abbr: "pt", currency: "EUR" },
    { code: "ru", name: "俄语", abbr: "ru", currency: "RUB" },
    { code: "ar", name: "阿拉伯语", abbr: "ar", currency: "SAR" },
    { code: "th", name: "泰语", abbr: "th", currency: "THB" },
    { code: "vi", name: "越南语", abbr: "vi", currency: "VND" },
    { code: "id", name: "印尼语", abbr: "id", currency: "IDR" },
    { code: "ms", name: "马来语", abbr: "ms", currency: "MYR" },
    { code: "tr", name: "土耳其语", abbr: "tr", currency: "TRY" },
  ];

  /** @type {{ connected: boolean, socket: WebSocket|null, serverPort: number, pendingRequests: Map<string,{resolve:Function,reject:Function}>, channel: string|null }} */
  const state = {
    connected: false,
    socket: null,
    serverPort: 9509,
    pendingRequests: new Map(),
    channel: null,
  };

  let lastFullResponse = "";

  const STORAGE_KEYS = [
    "bridgeUrl",
    "channelManual",
    "targetLang",
    "sourceLang",
    "fontFamily",
    "fontSize",
    "fontWeight",
  ];

  function $(id) {
    return document.getElementById(id);
  }

  function generateId() {
    return (
      Date.now().toString(36) + Math.random().toString(36).substr(2, 5)
    );
  }

  /**
   * 本机部署：MCP 用 127.0.0.1 / localhost 时，多数环境下仍可用 ws://。
   * 若插件页为 HTTPS 且 MCP 在非本机 IP，则须 wss://（见仓库 快捷启动/可选-内网或HTTPS高级）。
   * @param {string} host MCP 主机
   * @returns {boolean}
   */
  function useWssWithHost(host) {
    const h = (host || "").trim().toLowerCase();
    const isLocal = !h || h === "127.0.0.1" || h === "localhost";
    try {
      return window.location.protocol === "https:" && !isLocal;
    } catch (e) {
      return false;
    }
  }

  function generateChannelName() {
    const chars = "abcdefghijklmnopqrstuvwxyz0123456789";
    let s = "";
    for (let i = 0; i < 8; i++) {
      s += chars.charAt(Math.floor(Math.random() * chars.length));
    }
    return s;
  }

  function loadPrefs() {
    try {
      if ($("wsHost") && localStorage.getItem(LS_PREFIX + "wsHost"))
        $("wsHost").value = localStorage.getItem(LS_PREFIX + "wsHost");
      if (localStorage.getItem(LS_PREFIX + "bridgeUrl"))
        $("bridgeUrl").value = localStorage.getItem(LS_PREFIX + "bridgeUrl");
      if (localStorage.getItem(LS_PREFIX + "channelManual"))
        $("trChannel").value = localStorage.getItem(LS_PREFIX + "channelManual");
      if (localStorage.getItem(LS_PREFIX + "sourceLang") !== null)
        $("sourceLang").value = localStorage.getItem(LS_PREFIX + "sourceLang") || "";
      if (localStorage.getItem(LS_PREFIX + "fontFamily"))
        $("fontFamily").value = localStorage.getItem(LS_PREFIX + "fontFamily");
      if (localStorage.getItem(LS_PREFIX + "fontSize"))
        $("fontSize").value = localStorage.getItem(LS_PREFIX + "fontSize");
      if (localStorage.getItem(LS_PREFIX + "fontWeight"))
        $("fontWeight").value = localStorage.getItem(LS_PREFIX + "fontWeight");
    } catch (e) {
      console.warn("loadPrefs", e);
    }
  }

  function savePrefs() {
    try {
      if ($("wsHost"))
        localStorage.setItem(LS_PREFIX + "wsHost", $("wsHost").value.trim());
      localStorage.setItem(LS_PREFIX + "bridgeUrl", $("bridgeUrl").value.trim());
      localStorage.setItem(LS_PREFIX + "channelManual", $("trChannel").value.trim());
      const tl = $("targetLang");
      if (tl)
        localStorage.setItem(
          LS_PREFIX + "targetLang",
          (tl.value || "").trim()
        );
      localStorage.setItem(LS_PREFIX + "sourceLang", $("sourceLang").value.trim());
      localStorage.setItem(LS_PREFIX + "fontFamily", $("fontFamily").value.trim());
      const fs = $("fontSize").value;
      const fw = $("fontWeight").value;
      localStorage.setItem(LS_PREFIX + "fontSize", fs);
      localStorage.setItem(LS_PREFIX + "fontWeight", fw);
    } catch (e) {
      console.warn("savePrefs", e);
    }
  }

  function updateWsPortMirror() {
    const el = $("trWsPortMirror");
    if (el) el.textContent = String(parseInt($("port").value, 10) || 9509);
  }

  const wsHostInput = () => $("wsHost");
  const portInput = () => $("port");
  const connectButton = () => $("btn-connect");
  const disconnectButton = () => $("btn-disconnect");
  const connectionStatus = () => $("connection-status");

  function updateConnectionStatus(isConnected, message) {
    state.connected = isConnected;
    const st = connectionStatus();
    st.innerHTML =
      message ||
      (isConnected
        ? "已连接到 MCP 服务器"
        : "未连接");
    st.className = "status " + (isConnected ? "connected" : "disconnected");
    connectButton().disabled = isConnected;
    disconnectButton().disabled = !isConnected;
    portInput().disabled = isConnected;
    if (wsHostInput()) wsHostInput().disabled = isConnected;
    updateWsPortMirror();
    if (isConnected && state.channel) {
      $("trChannel").value = state.channel;
      if ($("reviewChannel")) $("reviewChannel").value = state.channel;
    }
  }

  /**
   * 连接 MCP WebSocket。join 报文与 talk-to-msg 原版插件一致（simple json），兼容 bun `socket.ts` 等服务端。
   * @param {number} port 端口
   */
  function connectToServer(port) {
    let connectionTimeout = null;
    /** @type {boolean} */
    let sawOpen = false;
    /** onerror 已提示过时，避免 onclose 再盖成含糊的「已断开」 */
    let connectErrorDetailShown = false;
    try {
      if (state.connected && state.socket) {
        updateConnectionStatus(true, "已连接到服务器");
        return;
      }
      if (state.socket) {
        try {
          state.socket.close();
        } catch (e) {
          /* ignore */
        }
        state.socket = null;
      }
      state.serverPort = port;
      updateConnectionStatus(false, "正在连接…");
      connectionStatus().className = "status info";

      const host = (wsHostInput() && wsHostInput().value.trim()) || "127.0.0.1";
      const scheme = useWssWithHost(host) ? "wss" : "ws";
      const wsUrl = scheme + "://" + host + ":" + port;
      console.log("[MCP] WebSocket:", wsUrl);
      state.socket = new WebSocket(wsUrl);

      connectionTimeout = setTimeout(() => {
        if (!state.connected) {
          updateConnectionStatus(
            false,
            "连接超时。请确认本机 " +
              port +
              " 上已启动 MCP WebSocket（与翻译桥 8787 不是同一个服务）。"
          );
          if (state.socket) state.socket.close();
        }
      }, 10000);

      state.socket.onopen = () => {
        sawOpen = true;
        const channelName = generateChannelName();
        state.channel = channelName;
        // 必须与原版插件一致：仅 type + channel，否则部分服务端不返回带 result 的 system 包
        state.socket.send(
          JSON.stringify({
            type: "join",
            channel: channelName.trim(),
          })
        );
      };

      state.socket.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.type === "system") {
            if (data.message && data.message.result) {
              if (connectionTimeout) clearTimeout(connectionTimeout);
              state.connected = true;
              const channelName = data.channel || state.channel;
              state.channel = channelName;
              updateConnectionStatus(
                true,
                "已连接到 " +
                  host +
                  ":" +
                  port +
                  "，频道: <strong>" +
                  channelName +
                  "</strong>"
              );
              parent.postMessage(
                {
                  pluginMessage: {
                    type: "notify",
                    message:
                      "已连接 MCP，端口: " +
                      port +
                      "，频道: " +
                      channelName,
                  },
                },
                "*"
              );
            }
          } else if (data.type === "error") {
            if (connectionTimeout) clearTimeout(connectionTimeout);
            const errText =
              typeof data.message === "string"
                ? data.message
                : JSON.stringify(data.message || data);
            updateConnectionStatus(false, "错误: " + errText);
            state.socket.close();
          }
          handleSocketMessage(data);
        } catch (err) {
          console.error(err);
        }
      };

      state.socket.onclose = (event) => {
        if (connectionTimeout) clearTimeout(connectionTimeout);
        const wasConnected = state.connected;
        state.connected = false;
        state.socket = null;
        if (wasConnected) {
          updateConnectionStatus(
            false,
            "已断开" + (event.reason ? ": " + event.reason : "")
          );
          return;
        }
        if (connectErrorDetailShown) {
          return;
        }
        const code = event.code;
        const codeHint =
          code === 1006
            ? "（异常关闭，常见于 9509 未监听或握手被拒）"
            : code
              ? "（关闭码 " + code + "）"
              : "";
        if (sawOpen) {
          updateConnectionStatus(
            false,
            "MCP 在加入频道前关闭了连接，请确认端口 " +
              port +
              " 上为 MCP WebSocket（⑦ 或 bun socket）" +
              codeHint
          );
        } else {
          updateConnectionStatus(
            false,
            "未连上 MCP（" +
              host +
              ":" +
              port +
              "）" +
              codeHint +
              "。翻译桥 8787 正常≠本服务已启动，请先按部署指南启动 9509。"
          );
        }
      };

      state.socket.onerror = (ev) => {
        console.error("[MCP] WebSocket error", ev);
        if (connectionTimeout) clearTimeout(connectionTimeout);
        if (!state.connected) {
          connectErrorDetailShown = true;
          updateConnectionStatus(
            false,
            "无法连接 MCP WebSocket。请在本机启动 9509：双击「⑦ 启动 MCP WebSocket-9509」或 bun socket；仅翻译桥不够。"
          );
        }
        state.connected = false;
        state.socket = null;
      };
    } catch (error) {
      if (connectionTimeout) clearTimeout(connectionTimeout);
      updateConnectionStatus(false, "连接错误: " + (error.message || ""));
    }
  }

  function disconnectFromServer() {
    if (state.socket) {
      state.socket.close();
      state.socket = null;
      state.connected = false;
      updateConnectionStatus(false, "已断开");
    }
  }

  function handleSocketMessage(payload) {
    try {
      if (!payload || payload.type === "system" || payload.type === "error")
        return;

      if (payload.type === "broadcast") {
        const data = payload.message;
        if (!data || !data.command) return;

        const simpleMsg = { command: data.command, id: data.id };
        if (data.params) Object.assign(simpleMsg, data.params);

        parent.postMessage(simpleMsg, "*");
        return;
      }

      if (
        payload.message &&
        payload.message.id &&
        state.pendingRequests.has(payload.message.id)
      ) {
        const { resolve, reject } = state.pendingRequests.get(
          payload.message.id
        );
        if (payload.message.error)
          reject(new Error(payload.message.error));
        else resolve(payload.message.result);
        state.pendingRequests.delete(payload.message.id);
      }
    } catch (e) {
      console.error("handleSocketMessage", e);
    }
  }

  function sendCommand(command, params) {
    return new Promise((resolve, reject) => {
      if (!state.connected || !state.socket) {
        reject(new Error("未连接到服务器"));
        return;
      }
      const id = generateId();
      state.pendingRequests.set(id, { resolve, reject });
      try {
        state.socket.send(
          JSON.stringify({
            id,
            type: "message",
            channel: state.channel,
            message: { id, command, params },
          })
        );
        setTimeout(() => {
          if (!state.pendingRequests.has(id)) return;
          state.pendingRequests.delete(id);
          if (state.socket && state.socket.readyState === WebSocket.OPEN) {
            resolve({
              success: true,
              warning: "请求超时，命令可能已执行",
            });
          } else {
            reject(new Error("请求超时"));
          }
        }, 60000);
      } catch (err) {
        state.pendingRequests.delete(id);
        reject(err);
      }
    });
  }

  function sendSuccessResponse(id, result) {
    if (!state.connected || !state.socket) return;
    state.socket.send(
      JSON.stringify({
        id,
        type: "message",
        channel: state.channel,
        message: { id, result },
      })
    );
  }

  function sendErrorResponse(id, errorMessage) {
    if (!state.connected || !state.socket) return;
    state.socket.send(
      JSON.stringify({ id, error: errorMessage })
    );
  }

  function appendLog(text) {
    const el = $("log");
    el.value += (el.value ? "\n" : "") + text;
    el.scrollTop = el.scrollHeight;
  }

  /**
   * 统一解析 /pipeline 返回的 stats（兼容 snake_case / camelCase，及 stats 被序列化成字符串等情况）。
   * @param {unknown} rawStats
   * @param {Record<string, unknown>|null} data 完整响应，便于从 applyReport 退化推断节点数
   * @returns {{ text_nodes: number|null, source_chars: number|null, translated_chars: number|null }}
   */
  function normalizePipelineStats(rawStats, data) {
    let s = rawStats;
    if (s != null && typeof s === "string") {
      try {
        s = JSON.parse(s);
      } catch (e) {
        s = null;
      }
    }
    if (!s || typeof s !== "object" || Array.isArray(s)) s = {};

    function pick(a, b) {
      if (a != null && a !== "") return a;
      if (b != null && b !== "") return b;
      return null;
    }
    const tn = pick(
      /** @type {*} */ ( s.text_nodes ),
      /** @type {*} */ ( s.textNodes )
    );
    const sc = pick(
      /** @type {*} */ ( s.source_chars ),
      /** @type {*} */ ( s.sourceChars )
    );
    const tc = pick(
      /** @type {*} */ ( s.translated_chars ),
      /** @type {*} */ ( s.translatedChars )
    );

    function toNum(v) {
      if (v == null || v === "") return null;
      const n = Number(v);
      return Number.isFinite(n) ? n : null;
    }

    let textNodes = toNum(tn);
    let sourceChars = toNum(sc);
    let translatedChars = toNum(tc);

    if (
      textNodes == null &&
      data &&
      Array.isArray(/** @type {*} */ ( data.applyReport ))
    ) {
      const rep = /** @type {Array<{ok?:boolean}>} */ ( data.applyReport );
      textNodes = rep.filter((r) => r && r.ok === true).length;
    }

    return {
      text_nodes: textNodes,
      source_chars: sourceChars,
      translated_chars: translatedChars,
    };
  }

  function formatDuration(ms) {
    if (ms < 0) ms = 0;
    const s = Math.floor(ms / 1000);
    const m = Math.floor(s / 60);
    const h = Math.floor(m / 60);
    const sec = s % 60;
    const min = m % 60;
    if (h > 0) return h + " 小时 " + min + " 分 " + sec + " 秒";
    if (m > 0) return m + " 分 " + sec + " 秒";
    return sec + " 秒";
  }

  function setPipelineLoading(on, message) {
    const bar = $("loadingBar");
    const txt = $("loadingText");
    bar.classList.toggle("hidden", !on);
    bar.setAttribute("aria-busy", on ? "true" : "false");
    if (message) txt.textContent = message;
    else if (on) txt.textContent = "正在执行：抽取 → 翻译 → 回写…";
  }

  /**
   * @param {number} elapsedMs
   * @param {{ text_nodes: number|null, source_chars: number|null, translated_chars: number|null }|null} stats
   * @param {{ ok?: boolean, timedOut?: boolean }} opts
   */
  function showStatsSummary(elapsedMs, stats, opts) {
    opts = opts || {};
    const ok = opts.ok === true;
    const timedOut = opts.timedOut === true;
    const foot = $("statsSummary");
    let statusHtml;
    if (timedOut)
      statusHtml = '<span class="stats-err">等待超时</span>';
    else if (ok) statusHtml = "<strong>已完成</strong>";
    else statusHtml = '<span class="stats-err">已结束（存在错误）</span>';
    const st = stats || null;
    const nodes = st && st.text_nodes != null ? st.text_nodes : "—";
    const src = st && st.source_chars != null ? st.source_chars : "—";
    const dst = st && st.translated_chars != null ? st.translated_chars : "—";
    foot.innerHTML =
      "<div>" +
      statusHtml +
      " · 总耗时 <em>" +
      formatDuration(elapsedMs) +
      "</em></div>" +
      '<div class="stats-row">' +
      "<span>文本节点 <em>" +
      nodes +
      "</em></span>" +
      "<span>原文合计 <em>" +
      src +
      "</em> 字符</span>" +
      "<span>译文合计 <em>" +
      dst +
      "</em> 字符</span>" +
      "</div>";
    foot.classList.remove("hidden");
  }

  function hideStatsSummary() {
    $("statsSummary").classList.add("hidden");
    $("statsSummary").innerHTML = "";
  }

  function setFormDisabled(busy) {
    $("btnStart").disabled = busy;
    $("btnHealth").disabled = busy;
    const scopeEl = $("scopeSelection");
    if (scopeEl) scopeEl.disabled = busy;
    const wh = $("wsHost");
    if (wh) wh.disabled = busy;
    document.querySelectorAll("#plugin-tabs .tab").forEach((t) => {
      t.disabled = busy;
    });
    document
      .querySelectorAll(
        "#content-translate input, #content-translate select, #content-translate fieldset"
      )
      .forEach((el) => {
        if (
          el.matches &&
          (el.matches("input") || el.matches("select"))
        )
          el.disabled = busy;
      });
  }

  async function checkHealth() {
    const base = $("bridgeUrl").value.replace(/\/$/, "");
    hideStatsSummary();
    appendLog("[health] GET " + base + "/health");
    $("btnHealth").disabled = true;
    try {
      const res = await fetch(base + "/health");
      const j = await res.json();
      appendLog("[health] " + JSON.stringify(j));
    } catch (e) {
      appendLog("[health][error] " + (e.message || e));
    } finally {
      $("btnHealth").disabled = false;
    }
  }

  async function runPipeline() {
    savePrefs();
    const base = $("bridgeUrl").value.replace(/\/$/, "");
    const scope = $("scopeSelection") && $("scopeSelection").checked
      ? "selection"
      : "page";
    const wsHostVal =
      ($("wsHost") && $("wsHost").value.trim()) || "127.0.0.1";
    const body = {
      ws_host: wsHostVal,
      ws_port: parseInt($("port").value, 10) || 9509,
      ws_use_tls: useWssWithHost(wsHostVal),
      channel: $("trChannel").value.trim(),
      target_language: $("targetLang").value.trim(),
      source_language: $("sourceLang").value.trim() || null,
      font_family: $("fontFamily").value.trim() || null,
      font_size:
        $("fontSize").value === "" ? null : Number($("fontSize").value),
      font_weight:
        $("fontWeight").value === "" ? null : Number($("fontWeight").value),
      scope,
    };

    if (!body.channel) {
      appendLog("[error] 请填写频道 ID（连接成功后会自动填入，也可手动改）");
      return;
    }
    if (!body.target_language) {
      appendLog("[error] 请选择目标语言");
      return;
    }

    hideStatsSummary();
    $("log").value = "";
    setFormDisabled(true);
    setPipelineLoading(true);
    $("btnDownload").disabled = true;
    appendLog("[pipeline] POST " + base + "/pipeline");
    appendLog("[pipeline] body " + JSON.stringify({ ...body, channel: body.channel }));

    const t0 = performance.now();
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => {
      controller.abort();
      setPipelineLoading(true, "已超时，正在中止等待…");
    }, PIPELINE_TIMEOUT_MS);

    try {
      const res = await fetch(base + "/pipeline", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: controller.signal,
      });
      const data = await res.json();
      const elapsed = performance.now() - t0;
      (data.log || []).forEach((line) => appendLog(line));
      if (data.error) appendLog("[error] " + data.error);
      appendLog("[done] ok=" + (data.ok === true));
      appendLog(
        "[stats][raw] " +
          JSON.stringify(data.stats != null ? data.stats : null)
      );
      if (data.applyReport)
        appendLog(
          "[applyReport] " + JSON.stringify(data.applyReport).slice(0, 2000)
        );
      lastFullResponse = JSON.stringify(data, null, 2);
      $("btnDownload").disabled = false;
      showStatsSummary(
        elapsed,
        normalizePipelineStats(data.stats, data),
        { ok: data.ok === true }
      );
    } catch (e) {
      const elapsed = performance.now() - t0;
      if (e.name === "AbortError") {
        appendLog(
          "[error] 等待超时（>" +
            Math.floor(PIPELINE_TIMEOUT_MS / 60000) +
            " 分钟）。"
        );
        showStatsSummary(elapsed, null, { ok: false, timedOut: true });
      } else {
        appendLog("[error] " + (e.message || e));
        showStatsSummary(elapsed, null, { ok: false });
      }
    } finally {
      window.clearTimeout(timeoutId);
      setPipelineLoading(false);
      setFormDisabled(false);
    }
  }

  function downloadLog() {
    const raw = lastFullResponse || $("log").value;
    const blob = new Blob([raw], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "mastergo-translate-" + Date.now() + ".log";
    a.click();
    URL.revokeObjectURL(a.href);
  }

  let selectionPollTimer = null;

  function requestSelectionFromPlugin() {
    try {
      parent.postMessage(
        { pluginMessage: { type: "poll-selection-ui" } },
        "*"
      );
    } catch (e) {
      console.warn("requestSelectionFromPlugin", e);
    }
  }

  function startSelectionPoll() {
    if (selectionPollTimer) return;
    requestSelectionFromPlugin();
    selectionPollTimer = setInterval(requestSelectionFromPlugin, 2000);
  }

  function stopSelectionPoll() {
    if (selectionPollTimer) {
      clearInterval(selectionPollTimer);
      selectionPollTimer = null;
    }
  }

  /**
   * @param {{ selectionCount?: number, selection?: Array<{id?:string,name?:string,type?:string}>, error?: string }} pm
   */
  function updateSelectionStatusBanner(pm) {
    const el = $("selectionStatus");
    const chk = $("scopeSelection");
    if (!el) return;
    if (pm && pm.error) {
      el.textContent = "选中状态：无法读取（" + pm.error + "）";
      return;
    }
    const n =
      pm && pm.selectionCount != null
        ? pm.selectionCount
        : pm && pm.selection
          ? pm.selection.length
          : 0;
    const scopeOn = chk && chk.checked;
    if (!scopeOn) {
      el.textContent = "范围：整页 · 勾选「仅翻译选中范围」后只处理画布里已选节点子树";
      return;
    }
    if (n === 0)
      el.textContent =
        "已选 0 个节点 · 将翻译整页（未选中时等同全选）";
    else
      el.textContent =
        "已选 " +
        n +
        " 个节点 · 仅翻译选中范围内的文本（含画板/编组等子树）";
  }

  /** 顶部 Tab：连接 / 翻译 / 关于（与 talk-to-msg .tab / .tab-content 一致） */
  function initMainTabs() {
    const tabs = document.querySelectorAll("#plugin-tabs .tab");
    const contents = document.querySelectorAll(".tab-content");
    tabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        const key = tab.getAttribute("data-tab");
        tabs.forEach((t) => {
          t.classList.toggle("active", t === tab);
          t.setAttribute("aria-selected", t === tab ? "true" : "false");
        });
        contents.forEach((c) => {
          c.classList.toggle("active", c.getAttribute("data-tab") === key);
        });
        if (key === "translate") {
          updateWsPortMirror();
          startSelectionPoll();
        } else stopSelectionPoll();
      });
    });
  }

  function initLangInfoToggle() {
    const btn = $("btnLangInfo");
    const panel = $("langCodePanel");
    if (!btn || !panel) return;
    btn.addEventListener("click", () => {
      panel.classList.toggle("hidden");
      btn.setAttribute(
        "aria-expanded",
        panel.classList.contains("hidden") ? "false" : "true"
      );
    });
  }

  /**
   * 填充目标语言下拉，并恢复 localStorage（含旧版手填码的兼容）。
   */
  function initTargetLangSelect() {
    const sel = $("targetLang");
    if (!sel || sel.tagName !== "SELECT") return;
    while (sel.firstChild) sel.removeChild(sel.firstChild);
    const saved = (() => {
      try {
        return (localStorage.getItem(LS_PREFIX + "targetLang") || "").trim();
      } catch (e) {
        return "";
      }
    })();
    TARGET_LANG_OPTIONS.forEach((o) => {
      const opt = document.createElement("option");
      opt.value = o.code;
      opt.textContent =
        o.name + " · " + o.abbr + " · " + o.currency;
      opt.title =
        "火山目标语言: " + o.code + " · 金额规则币种: " + o.currency;
      sel.appendChild(opt);
    });
    let picked = "";
    if (saved) {
      const exact = TARGET_LANG_OPTIONS.some((o) => o.code === saved);
      if (exact) picked = saved;
      else {
        const lower = saved.toLowerCase();
        const byLower = TARGET_LANG_OPTIONS.find(
          (o) => o.code.toLowerCase() === lower
        );
        if (byLower) picked = byLower.code;
        else {
          const opt = document.createElement("option");
          opt.value = saved;
          opt.textContent = saved + "（历史自定义）";
          opt.title = "来自旧版手填，若翻译失败请改选列表内标准项";
          sel.insertBefore(opt, sel.firstChild);
          picked = saved;
        }
      }
    }
    if (!picked) picked = "ja";
    sel.value = picked;
  }

  // =====================================================================
  // 审查功能
  // =====================================================================

  let _reviewPendingResolve = null;
  let _reviewPendingReject = null;

  function sendToBackendForReview(path, body) {
    const url = ($("reviewBridgeUrl")?.value || "http://127.0.0.1:8787").replace(/\/+$/, "") + path;
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    });
  }

  function reviewLog(msg) {
    const el = $("reviewLog");
    if (el) el.value = (el.value ? el.value + "\n" : "") + msg;
  }

  function reviewLogClear() {
    const el = $("reviewLog");
    if (el) el.value = "";
  }

  function setReviewLoading(on, text) {
    const bar = $("reviewLoading");
    const txt = $("reviewLoadingText");
    if (bar) bar.classList.toggle("hidden", !on);
    if (txt && text) txt.textContent = text;
  }

  function renderReviewReport(report) {
    const result = $("reviewResult");
    if (!result) return;
    result.classList.remove("hidden");

    const summary = report.summary || {};
    const scoreEl = $("reviewScoreValue");
    const critEl = $("reviewCritical");
    const warnEl = $("reviewWarning");
    const infoEl = $("reviewInfo");

    if (scoreEl) {
      const score = summary.score || 0;
      scoreEl.textContent = score;
      scoreEl.style.color = score >= 80 ? "#52c41a" : score >= 60 ? "#faad14" : "#ff4d4f";
    }
    if (critEl) critEl.textContent = "严重 " + (summary.critical || 0);
    if (warnEl) warnEl.textContent = "警告 " + (summary.warning || 0);
    if (infoEl) infoEl.textContent = "建议 " + (summary.info || 0);

    const issuesEl = $("reviewIssues");
    if (!issuesEl) return;
    issuesEl.innerHTML = "";

    const issues = report.issues || [];
    if (issues.length === 0) {
      issuesEl.innerHTML = '<p style="color:#52c41a;text-align:center;padding:12px">未发现问题</p>';
      return;
    }

    const severityStyle = {
      critical: "color:#ff4d4f;border-left:3px solid #ff4d4f",
      warning: "color:#faad14;border-left:3px solid #faad14",
      info: "color:#4080ff;border-left:3px solid #4080ff",
    };

    issues.forEach((issue) => {
      const div = document.createElement("div");
      div.style.cssText = "padding:6px 8px;margin:4px 0;background:#1a1a2e;border-radius:4px;font-size:12px;line-height:1.5;" + (severityStyle[issue.severity] || "");
      div.innerHTML =
        '<strong>' + (issue.title || "未命名") + "</strong>" +
        (issue.nodeId ? ' <span style="color:#666;cursor:pointer" data-node-id="' + issue.nodeId + '" title="点击定位">[定位]</span>' : "") +
        "<br/>" +
        '<span style="color:#ccc">' + (issue.description || "") + "</span>" +
        (issue.suggestion ? '<br/><span style="color:#52c41a">→ ' + issue.suggestion + "</span>" : "");
      issuesEl.appendChild(div);
    });

    // 定位按钮
    issuesEl.querySelectorAll("[data-node-id]").forEach((el) => {
      el.addEventListener("click", () => {
        const nid = el.getAttribute("data-node-id");
        if (nid) {
          parent.postMessage({ pluginMessage: { type: "scroll_to_node", nodeId: nid } }, "*");
        }
      });
    });
  }

  function downloadReviewReport() {
    const el = $("reviewLog");
    const text = el ? el.value : "";
    const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "review-report-" + Date.now() + ".txt";
    a.click();
    URL.revokeObjectURL(a.href);
  }

  async function runReview() {
    reviewLogClear();
    $("reviewResult")?.classList.add("hidden");
    setReviewLoading(true, "正在提取设计数据…");

    const channel = $("reviewChannel")?.value?.trim() || state.channel;
    if (!channel) {
      reviewLog("错误: 请先在「连接」页连接 MCP");
      setReviewLoading(false);
      return;
    }

    const withVisual = $("reviewWithVisual")?.checked !== false;

    try {
      // 1. 调用后端 /review
      reviewLog("调用审查服务…");
      const resp = await sendToBackendForReview("/review", {
        channel: channel,
        mode: withVisual ? "full" : "structural",
        screenshots: null, // 截图由后端通过 MCP 获取
      });

      if (!resp.ok) {
        reviewLog("审查失败: " + (resp.error || JSON.stringify(resp.log || [])));
        setReviewLoading(false);
        return;
      }

      const logs = resp.log || [];
      logs.forEach((l) => reviewLog(l));

      const report = resp.report;
      if (report) {
        renderReviewReport(report);
        // 保存报告到日志供下载
        reviewLog("\n--- 审查报告 ---");
        reviewLog(JSON.stringify(report, null, 2));
      }
    } catch (err) {
      reviewLog("错误: " + err.message);
    } finally {
      setReviewLoading(false);
    }
  }

  function init() {
    loadPrefs();
    initTargetLangSelect();
    $("bridgeUrl").placeholder = "http://127.0.0.1:8787";
    updateWsPortMirror();
    portInput().addEventListener("input", updateWsPortMirror);

    initMainTabs();
    initLangInfoToggle();

    const chkScope = $("scopeSelection");
    if (chkScope)
      chkScope.addEventListener("change", () => requestSelectionFromPlugin());

    connectButton().addEventListener("click", () => {
      const port = parseInt(portInput().value, 10) || 9509;
      updateConnectionStatus(false, "正在连接…");
      connectionStatus().className = "status info";
      connectToServer(port);
    });

    disconnectButton().addEventListener("click", () => {
      disconnectFromServer();
    });

    $("btnStart").addEventListener("click", runPipeline);
    $("btnHealth").addEventListener("click", () => {
      $("log").value = "";
      checkHealth();
    });
    $("btnDownload").addEventListener("click", downloadLog);

    // 审查 Tab
    $("btnReview")?.addEventListener("click", runReview);
    $("btnReviewDownload")?.addEventListener("click", downloadReviewReport);
    // 同步频道 ID
    const reviewCh = $("reviewChannel");
    if (reviewCh && state.channel) reviewCh.value = state.channel;

    window.onmessage = (event) => {
      const message = event.data.pluginMessage;
      if (!message) return;
      switch (message.type) {
        case "connection-status":
          updateConnectionStatus(message.connected, message.message);
          break;
        case "auto-connect":
          connectButton().click();
          break;
        case "auto-disconnect":
          disconnectButton().click();
          break;
        case "command-result":
          sendSuccessResponse(message.id, message.result);
          break;
        case "command-error":
          sendErrorResponse(message.id, message.error);
          break;
        case "selection-ui-update":
          updateSelectionStatusBanner(message);
          break;
        default:
          break;
      }
    };

    const activeTab = document.querySelector("#plugin-tabs .tab.active");
    if (
      activeTab &&
      activeTab.getAttribute("data-tab") === "translate"
    )
      startSelectionPoll();
  }

  if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded", init);
  else init();
})();
