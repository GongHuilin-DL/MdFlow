/* MdFlow · 前端应用（原生 JS，无构建步骤） */
(() => {
  "use strict";

  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const CDN = "https://cdn.jsdelivr.net/npm";

  const state = {
    config: {}, catalog: {}, treeData: null, current: null, mode: "preview",
    dirty: false, uploadFiles: null, pendingPlan: null, modal: null,
    selection: { text: "", start: -1, end: -1 }, lastSelection: "",
    theme: "xuanzhi", draft: null, metaPath: "",
    libs: {}, libsReady: false, filter: "", collapsedCode: new Set(),
  };

  /* ---------------------------------------------------------- 快捷键 ---- */
  // 单一数据源：F1 帮助弹窗与「设置 → 关于」共用，避免两处清单不同步。
  // 只列应用自己的快捷键；浏览器保留键（Ctrl+T / Ctrl+N / Ctrl+L / F5 等）一律不抢。
  const SHORTCUTS = [
    { group: "全局", items: [
      ["Ctrl + S", "保存当前笔记"],
      ["Ctrl + E", "预览 ⇄ 源码编辑"],
      ["Ctrl + P", "回到预览阅读"],
      ["Ctrl + K", "聚焦全站搜索框"],
      ["Ctrl + ,", "打开设置"],
      ["Alt + N", "新建笔记"],
      ["Alt + I", "导入笔记 / 目录"],
      ["F1 / Ctrl + /", "显示本快捷键帮助"],
      ["Esc", "关闭弹窗 / 收起搜索结果"],
    ]},
    { group: "源码编辑模式（光标在编辑器里）", items: [
      ["Ctrl + B", "选中文字加粗 **…**"],
      ["Ctrl + I", "选中文字斜体 *…*"],
      ["Ctrl + `", "选中文字设为行内代码 `…`"],
      ["Ctrl + Shift + K", "插入链接 [文字](url)"],
      ["Ctrl + Shift + 7", "选中行转为有序列表"],
      ["Ctrl + Shift + 8", "选中行转为无序列表"],
      ["Ctrl + Shift + 9", "选中行转为引用 >"],
      ["Ctrl + Enter", "保存并回到预览"],
      ["Tab", "插入两个空格缩进"],
    ]},
    { group: "预览阅读", items: [
      ["双击正文 / Ctrl + E", "进入源码编辑"],
      ["点击代码块右上角", "折叠 / 展开该代码块"],
    ]},
  ];

  function shortcutTableHtml() {
    return SHORTCUTS.map((g) => `
      <div class="shortcut-group">
        <div class="shortcut-group-title">${esc(g.group)}</div>
        <div class="shortcut-grid">${g.items.map(([k, d]) =>
          `<div><kbd>${esc(k)}</kbd></div><div>${esc(d)}</div>`).join("")}</div>
      </div>`).join("");
  }

  function shortcutHelpDialog() {
    const body = `<div class="callout">快捷键在弹窗打开时会自动让位（只响应 Esc 与 F1），
      编辑类快捷键只在光标位于源码编辑器时生效，不会干扰设置面板里的输入。</div>
      ${shortcutTableHtml()}`;
    const foot = `<span class="foot-note">共 ${SHORTCUTS.reduce((n, g) => n + g.items.length, 0)} 组组合键</span>
      <button class="btn" data-close>知道了</button>`;
    openModal("快捷键", body, foot, true);
    $("#modal-close").onclick = closeModal;
    $$("#modal-foot [data-close]").forEach((b) => b.onclick = closeModal);
  }

  /* 语言下拉：与后端 LANGUAGES 单一数据源保持一致 */
  function langOptions(selected, includeAuto = false) {
    const list = state.catalog?.languages || [];
    if (!list.length) return `<option value="${esc(selected || "")}" selected>${esc(selected || "")}</option>`;
    const items = list.filter((x) => includeAuto || x.code !== "auto");
    let html = items.map((x) =>
      `<option value="${esc(x.code)}" ${x.code === selected ? "selected" : ""}>${esc(x.name)}（${esc(x.code)}）</option>`).join("");
    // 兼容老配置里不在列表中的语言码，避免静默丢失
    if (selected && !items.some((x) => x.code === selected)) {
      html = `<option value="${esc(selected)}" selected>${esc(selected)}（自定义）</option>` + html;
    }
    return html;
  }

  /* ------------------------------------------------------------ API ---- */
  async function api(path, opts = {}) {
    const init = { method: opts.method || "GET", headers: {} };
    if (opts.body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(opts.body);
    }
    let token = "";
    try { token = localStorage.getItem("mdflow.token") || ""; } catch { /* ignore */ }
    if (token && token !== "********") init.headers["X-MdFlow-Token"] = token;
    const r = await fetch(path, init);
    let j;
    try { j = await r.json(); } catch { throw new Error(`HTTP ${r.status}：响应不是 JSON`); }
    if (!r.ok || j.ok === false) {
      // 服务端开启了访问令牌：首次启动时让用户输入一次，之后存本地
      if (r.status === 401 && !opts._retried) {
        const t = window.prompt("服务端要求访问令牌（config.json 里的 server.token）：", "");
        if (t) {
          try { localStorage.setItem("mdflow.token", t.trim()); } catch { /* ignore */ }
          return api(path, { ...opts, _retried: true });
        }
      }
      throw new Error(j.error || `HTTP ${r.status}`);
    }
    return j.data;
  }

  function toast(msg, err = false) {
    const el = document.createElement("div");
    el.className = "toast-item" + (err ? " err" : "");
    el.textContent = msg;
    $("#toast").appendChild(el);
    setTimeout(() => el.remove(), err ? 6000 : 3200);
  }

  /* --------------------------------------------------- 渲染引擎加载 ---- */
  const LIBS = [
    { key: "marked", local: "./vendor/marked.min.js", cdn: `${CDN}/marked@12.0.2/marked.min.js`, check: () => !!window.marked },
    { key: "purify", local: "./vendor/purify.min.js", cdn: `${CDN}/dompurify@3.1.6/dist/purify.min.js`, check: () => !!window.DOMPurify },
    { key: "hljs", local: "./vendor/highlight.min.js", cdn: `${CDN}/@highlightjs/cdn-assets@11.9.0/highlight.min.js`, check: () => !!window.hljs },
    { key: "katex", local: "./vendor/katex.min.js", cdn: `${CDN}/katex@0.16.11/dist/katex.min.js`, check: () => !!window.katex },
    { key: "autorender", local: "./vendor/auto-render.min.js", cdn: `${CDN}/katex@0.16.11/dist/contrib/auto-render.min.js`, check: () => !!window.renderMathInElement },
  ];
  const EXTRA_LANGS = [
    "kotlin", "swift", "scala", "dart", "r", "lua", "powershell", "toml", "ini",
    "dockerfile", "makefile", "cmake", "nginx", "apache", "properties", "gradle",
    "graphql", "protobuf", "latex", "diff", "elixir", "erlang", "haskell",
    "julia", "matlab", "perl", "clojure", "fsharp", "groovy", "objective-c",
    "solidity", "verilog", "vhdl", "awk", "sas", "stata", "zig", "nim", "vbscript",
  ];

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src; s.onload = resolve;
      s.onerror = () => reject(new Error("加载失败 " + src));
      document.head.appendChild(s);
    });
  }

  async function ensureLibs() {
    if (state.libsReady) return true;
    const source = state.config?.render?.source || "auto";
    const vendor = state.assets?.vendor || [];
    const hasLocal = (lib) => vendor.includes(lib.local.split("/").pop());
    for (const lib of LIBS) {
      if (lib.check()) continue;
      // 「仅本地 vendor」是严格离线模式：不回退 CDN
      const urls = source === "cdn" ? [lib.cdn]
        : source === "local" ? [lib.local]
        : hasLocal(lib) ? [lib.local, lib.cdn] : [lib.cdn];
      let ok = false;
      for (const u of urls) {
        try { await loadScript(u); ok = lib.check(); if (ok) break; } catch { /* 尝试下一个 */ }
      }
      if (!ok) console.warn("[MdFlow] 未能加载渲染库：", lib.key);
    }
    // 补充高亮语言包：有本地 vendor 走本地；否则仅非严格离线模式才走 CDN
    if (window.hljs) {
      const local = !!state.assets?.has_local_langs;
      const urls = local
        ? EXTRA_LANGS.map((l) => `./vendor/languages/${l}.min.js`)
        : source === "local" ? []
        : EXTRA_LANGS.map((l) => `${CDN}/@highlightjs/cdn-assets@11.9.0/languages/${l}.min.js`);
      await Promise.allSettled(urls.map((u) => loadScript(u).catch(() => {})));
    }
    // Mermaid：本地优先用 UMD 单文件（+esm 模块含 CDN 相对 import，离线会失效）
    if (!state.libs.mermaid) {
      if (source !== "cdn" && vendor.includes("mermaid.min.js")) {
        try {
          await loadScript("./vendor/mermaid.min.js");
          state.libs.mermaid = window.mermaid || null;
        } catch { /* 继续尝试 ESM CDN */ }
      }
      if (!state.libs.mermaid && source !== "local") {
        try {
          const mod = await import(/* @vite-ignore */ `${CDN}/mermaid@10.9.1/+esm`);
          state.libs.mermaid = mod.default || mod;
        } catch {
          console.warn("[MdFlow] Mermaid 未能加载，图表将保持源码显示");
        }
      }
    }
    state.libs.marked = window.marked;
    state.libs.purify = window.DOMPurify;
    state.libs.hljs = window.hljs;
    state.libs.katex = window.katex;
    state.libs.autorender = window.renderMathInElement;
    state.libsReady = true;
    return !!state.libs.marked;
  }

  /* ------------------------------------------------------------ 主题 ---- */
  function applyTheme(id, save = true) {
    state.theme = id;
    document.documentElement.dataset.theme = id;
    const theme = (state.catalog.themes || []).find((t) => t.id === id);
    const dark = theme?.mode === "dark";
    $("#hljs-light").disabled = !!dark;
    $("#hljs-dark").disabled = !dark;
    const sel = $("#theme-select");
    if (sel) sel.value = id;
    if (save) {
      state.config.ui = state.config.ui || {};
      state.config.ui.theme = id;
      api("/api/config", { method: "PUT", body: { ui: { theme: id } } })
        .catch((e) => toast("主题保存失败：" + e.message, true));
    }
    if (state.current && state.mode === "preview") renderPreview(state.current.content);
  }

  function fillThemes() {
    const sel = $("#theme-select");
    sel.innerHTML = (state.catalog.themes || [])
      .map((t) => `<option value="${esc(t.id)}">${esc(t.name)}（${t.mode === "dark" ? "暗" : "亮"}）</option>`).join("");
  }

  /* -------------------------------------------------------------- 树 ---- */
  function renderTree() {
    const d = state.treeData;
    if (!d) return;
    $("#vault-path").textContent = d.path;
    $("#vault-path").title = d.path;
    const stats = `${d.count} 篇笔记 · ${d.categories.length} 个类别`;
    $("#side-stats").textContent = stats;
    const filterSel = $("#category-filter");
    const keep = filterSel.value;
    filterSel.innerHTML = `<option value="">全部类别</option>` +
      d.categories.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
    filterSel.value = keep;

    const match = (n) => {
      if (!state.filter) return true;
      return (n.category || "") === state.filter;
    };
    const nodeHtml = (node, depth = 0) => {
      if (node.type === "note") {
        if (!match(node)) return "";
        const active = state.current?.path === node.path ? " active" : "";
        const badge = node.starred ? "★" : (node.category ? node.category : "");
        return `<button class="tree-row${active}" data-path="${esc(node.path)}" style="padding-left:${6 + depth * 4}px" title="${esc(node.path)}">
            <span class="caret"></span><span class="t-ico">▤</span>
            <span class="t-name">${esc(node.name.replace(/\.(md|markdown|mdown)$/i, ""))}</span>
            <span class="t-badge">${esc(badge)}</span></button>`;
      }
      const children = (node.children || []).map((c) => nodeHtml(c, depth + 1)).join("");
      if (state.filter && !children) return "";
      const open = depth < 2 ? "open" : "";
      const id = "g" + Math.random().toString(36).slice(2, 9);
      return `<div class="tree-group">
        <button class="tree-row" data-toggle="${id}" style="padding-left:${6 + depth * 4}px">
          <span class="caret">▾</span><span class="t-ico">▸</span>
          <span class="t-name">${esc(node.name)}</span></button>
        <div class="tree-children" id="${id}" ${open ? "" : "hidden"}>${children}</div></div>`;
    };
    $("#tree").innerHTML = (d.tree.children || []).map((n) => nodeHtml(n)).join("") || `<div class="muted" style="padding:12px;font-size:12px">还没有笔记，点「＋ 导入」开始。</div>`;
    $$("#tree [data-path]").forEach((b) => b.onclick = () => openNote(b.dataset.path));
    $$("#tree [data-toggle]").forEach((b) => b.onclick = () => {
      const el = $("#" + b.dataset.toggle);
      el.hidden = !el.hidden;
      b.querySelector(".caret").textContent = el.hidden ? "▸" : "▾";
    });
  }

  async function refreshTree(keepCurrent = true) {
    state.treeData = await api("/api/tree");
    renderTree();
    if (keepCurrent && state.current) highlightCurrent();
  }
  function highlightCurrent() {
    $$("#tree [data-path]").forEach((b) => b.classList.toggle("active", b.dataset.path === state.current?.path));
  }

  /* ------------------------------------------------------------ 笔记 ---- */
  async function openNote(path, force = false) {
    if (state.dirty && !force && state.current?.path !== path) {
      if (!confirm("当前笔记有未保存的修改，确定离开吗？")) return;
    }
    const note = await api("/api/note?path=" + encodeURIComponent(path));
    state.current = note;
    state.dirty = false;
    state.draft = null;
    state.collapsedCode.clear();   // 折叠状态只属于当前这篇笔记
    if (state.config?.ui?.auto_save_draft !== false) {
      try {
        const d = localStorage.getItem("mdflow.draft." + path);
        if (d && d !== note.content) {
          state.draft = d;
          toast("发现这篇笔记的本地草稿，进入编辑模式即可恢复");
        }
      } catch { /* ignore */ }
    }
    $("#welcome").hidden = true;
    $("#preview").hidden = false;
    $("#float-edit").hidden = false;
    $("#crumb").innerHTML = `<span>${esc(note.path)}</span>`;
    $("#toc-meta").innerHTML = `类别：${esc(note.meta?.category || "未分类")}<br>字数：${note.content.length}<br>修改：${new Date(note.mtime * 1000).toLocaleString()}`;
    setMode(state.config?.ui?.default_mode || "preview");
    highlightCurrent();
    await renderPreview(note.content);
    try { localStorage.setItem("mdflow.last", path); } catch { /* ignore */ }
  }

  function setMode(mode) {
    if (!state.current) return;
    if (state.mode === "edit" && mode === "preview" && state.dirty) {
      // 切回预览时把编辑器内容同步进内存，不丢修改
      state.current.content = $("#editor").value;
      renderPreview(state.current.content);
    }
    state.mode = mode;
    const editing = mode === "edit";
    $("#preview").hidden = editing;
    $("#editor-wrap").hidden = !editing;
    $("#float-edit").hidden = editing;
    $("#btn-save").hidden = !editing;
    $$(".btn.mode").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
    if (editing) {
      $("#editor").value = state.draft !== null ? state.draft : state.current.content;
      updateEditorInfo();
      $("#editor").focus();
      if (state.draft !== null) { state.dirty = true; $("#save-state").textContent = "● 已恢复本地草稿"; }
    }
  }

  function updateEditorInfo() {
    const v = $("#editor").value;
    $("#editor-info").textContent = `${v.length} 字符 · ${v.split("\n").length} 行 · ${v.split(/\s+/).filter(Boolean).length} 词`;
  }

  function markDirty() {
    if (!state.current) return;
    const content = state.mode === "edit" ? $("#editor").value : state.current.content;
    if (!state.dirty) { state.dirty = true; $("#save-state").textContent = "● 未保存"; }
    state.draft = null;
    try { localStorage.setItem("mdflow.draft." + state.current.path, content); } catch { /* ignore */ }
  }

  async function saveNote() {
    if (!state.current) return;
    const content = $("#editor").value;
    try {
      const r = await api("/api/note", {
        method: "PUT", body: { path: state.current.path, content, sha256: state.current.sha256 },
      });
      state.current = r; state.dirty = false; state.draft = null;
      $("#save-state").textContent = "✓ 已保存 " + new Date().toLocaleTimeString();
      try { localStorage.removeItem("mdflow.draft." + r.path); } catch { /* ignore */ }
      await renderPreview(content);
      toast("已保存");
    } catch (e) {
      if (String(e.message).includes("内容冲突")) {
        toast("文件在别处被修改，请刷新后重试", true);
      } else toast("保存失败：" + e.message, true);
    }
  }

  async function createNote() {
    const path = prompt("新建笔记路径（相对数据目录，例如 随笔/2026-12-09.md）：", "随笔/未命名.md");
    if (!path) return;
    try {
      await api("/api/note", { method: "POST", body: { path, content: `# ${path.split("/").pop().replace(/\.md$/i, "")}\n\n` } });
      await refreshTree(false);
      await openNote(path);
      setMode("edit");
    } catch (e) { toast(e.message, true); }
  }

  async function deleteCurrent() {
    if (!state.current) return;
    if (!confirm(`确定删除「${state.current.path}」？此操作会从磁盘删除该文件。`)) return;
    const deleted = state.current.path;
    await api("/api/note?path=" + encodeURIComponent(deleted), { method: "DELETE" });
    state.current = null; state.dirty = false; state.draft = null; state.mode = "preview";
    state.selection = { text: "", start: -1, end: -1 }; state.lastSelection = "";
    $("#welcome").hidden = false;
    $("#preview").hidden = true; $("#preview").innerHTML = "";
    $("#editor-wrap").hidden = true; $("#editor").value = "";
    $("#float-edit").hidden = true; $("#btn-save").hidden = true;
    $("#save-state").textContent = ""; $("#editor-info").textContent = "—";
    $$(".btn.mode").forEach((b) => b.classList.toggle("active", b.dataset.mode === "preview"));
    $("#crumb").innerHTML = `<span class="muted">未打开笔记</span>`;
    $("#toc").innerHTML = `<div style="padding:12px" class="muted">本页没有标题</div>`;
    $("#toc-meta").innerHTML = "";
    try {
      localStorage.removeItem("mdflow.last");
      localStorage.removeItem("mdflow.draft." + deleted);
    } catch { /* ignore */ }
    await refreshTree(false);
    toast("已删除 " + deleted);
  }

  /* ------------------------------------------------- 编辑模式格式化 ---- */
  function editWrap(before, after, placeholder) {
    const ta = $("#editor");
    const s = ta.selectionStart, e = ta.selectionEnd;
    const sel = ta.value.slice(s, e) || placeholder;
    ta.value = ta.value.slice(0, s) + before + sel + after + ta.value.slice(e);
    ta.focus();
    ta.setSelectionRange(s + before.length, s + before.length + sel.length);
    markDirty(); updateEditorInfo();
  }

  function editLinePrefix(prefix, ordered = false) {
    const ta = $("#editor");
    const s = ta.selectionStart, e = ta.selectionEnd;
    const start = ta.value.lastIndexOf("\n", s - 1) + 1;
    const nl = ta.value.indexOf("\n", e);
    const end = nl < 0 ? ta.value.length : nl;
    const lines = ta.value.slice(start, end).split("\n");
    const hasPrefix = (l) => ordered ? /^\d+\.\s/.test(l) : l.startsWith(prefix);
    const strip = (l) => ordered ? l.replace(/^\d+\.\s/, "") : l.slice(prefix.length);
    const allHave = lines.every(hasPrefix);   // 整块已有前缀时再按一次即取消，可来回切换
    const out = lines.map((l, i) => {
      const bare = allHave ? strip(l) : l;
      return allHave ? bare : (ordered ? `${i + 1}. ` : prefix) + bare;
    }).join("\n");
    ta.value = ta.value.slice(0, start) + out + ta.value.slice(end);
    ta.focus();
    ta.setSelectionRange(start, start + out.length);
    markDirty(); updateEditorInfo();
  }

  function editLink() {
    const ta = $("#editor");
    const s = ta.selectionStart, e = ta.selectionEnd;
    const label = ta.value.slice(s, e) || "链接文字";
    const text = `[${label}](https://)`;
    ta.value = ta.value.slice(0, s) + text + ta.value.slice(e);
    ta.focus();
    const urlStart = s + label.length + 3;   // 把光标直接放进 URL 位置
    ta.setSelectionRange(urlStart, urlStart + "https://".length);
    markDirty(); updateEditorInfo();
  }

  /* ---------------------------------------------------------- 预览渲染 -- */
  function plainFallback(text) {
    return `<div class="doc-inner">` + esc(text).replace(/\n/g, "<br>") + `</div>`;
  }

  function mathDelimiters() {
    const mode = state.config?.render?.math_delimiters || "all";
    const dollars = [
      { left: "$$", right: "$$", display: true },
      { left: "$", right: "$", display: false },
    ];
    const brackets = [
      { left: "\\[", right: "\\]", display: true },
      { left: "\\(", right: "\\)", display: false },
    ];
    if (mode === "dollars") return dollars;
    if (mode === "brackets") return brackets;
    return brackets.concat(dollars);
  }

  async function renderPreview(text) {
    const box = $("#preview");
    await ensureLibs();
    const marked = state.libs.marked;
    let html;
    if (marked) {
      const raw = marked.parse(text, { gfm: true, breaks: false, headerIds: true, mangle: false });
      const allowScript = !!state.config?.render?.allow_inline_script;
      if (state.libs.purify && !allowScript) {
        const opts = { ADD_ATTR: ["target", "rel", "id", "class", "align", "type", "name",
          "value", "placeholder", "checked", "selected", "for", "disabled", "readonly",
          "rows", "cols", "min", "max", "step", "data-*"] };
        if (state.config?.render?.allow_html_forms !== false) {
          opts.ADD_TAGS = ["form", "input", "button", "select", "option", "textarea",
            "label", "fieldset", "legend", "details", "summary"];
        }
        html = state.libs.purify.sanitize(raw, opts);
      } else {
        html = raw; // 用户显式允许内嵌脚本（本地笔记，风险自负）
      }
    } else {
      html = plainFallback(text);
    }
    box.innerHTML = `<div class="doc-inner">${html}</div>`;
    enhancePreview(box);
  }

  async function enhancePreview(box) {
    const hljs = state.libs.hljs;
    // 1) 代码高亮（mermaid 留给下一步）
    if (hljs) {
      $$("pre code", box).forEach((el) => {
        if (el.classList.contains("language-mermaid")) return;
        const cls = Array.from(el.classList).find((c) => c.startsWith("language-"));
        const lang = cls ? cls.slice(9) : "";
        if (lang && hljs.getLanguage && !hljs.getLanguage(lang)) {
          // 未注册语言：仍尝试自动识别
          try { el.innerHTML = `<span class="hljs">${esc(el.textContent)}</span>`; return; } catch { /* ignore */ }
        }
        try { hljs.highlightElement(el); } catch { /* ignore */ }
      });
    }
    // 2) Mermaid
    const mermaidCodes = $$("pre code.language-mermaid", box);
    if (mermaidCodes.length && state.libs.mermaid) {
      const nodes = mermaidCodes.map((code) => {
        const div = document.createElement("div");
        div.className = "mermaid";
        div.textContent = code.textContent;
        const pre = code.closest("pre");
        pre.replaceWith(div);
        return div;
      });
      const m = state.libs.mermaid;
      const dark = (state.catalog.themes || []).find((t) => t.id === state.theme)?.mode === "dark";
      try {
        m.initialize({ startOnLoad: false, theme: dark ? "dark" : "default",
          securityLevel: "loose", flowchart: { htmlLabels: true } });
        if (m.run) await m.run({ nodes, suppressErrors: true });
        else m.init(undefined, nodes);
      } catch (e) {
        nodes.forEach((n) => { n.innerHTML = `<span class="mermaid-error">Mermaid 渲染失败：${esc(e.message)}</span>`; });
      }
    }
    // 3) KaTeX
    if (state.libs.autorender) {
      try {
        state.libs.autorender(box, {
          delimiters: mathDelimiters(), throwOnError: false,
          ignoredTags: ["script", "noscript", "style", "textarea", "pre", "code"],
        });
      } catch (e) { console.warn("[MdFlow] KaTeX:", e); }
    }
    // 4) 任务列表 / 外链 / TOC
    $$('li', box).forEach((li) => {
      if (/^\[[ xX]\]\s/.test(li.textContent)) {
        li.classList.add("task-list-item");
        const done = /^\[[xX]\]/.test(li.textContent);
        li.innerHTML = li.innerHTML.replace(/^\[[ xX]\]\s*/,
          `<input type="checkbox" disabled ${done ? "checked" : ""}> `);
      }
    });
    $$("a[href^=http]", box).forEach((a) => { a.target = "_blank"; a.rel = "noopener noreferrer"; });
    $$("form", box).forEach((f) => f.addEventListener("submit", (e) => {
      e.preventDefault(); toast("这是笔记内嵌表单的演示，未配置提交动作");
    }));
    setupCodeFolds(box);
    buildToc(box);
  }

  /* ------------------------------------------------------ 代码块折叠 ---- */
  // 只给渲染后的 <pre> 套一层容器并放一个小按钮，不改 Markdown 结构，
  // 也不用内联事件（DOMPurify 会清掉 on* 属性），一律走 #preview 上的事件委托。
  function setupCodeFolds(box) {
    $$("pre", box).filter((p) => !p.closest(".code-block")).forEach((pre, i) => {
      const code = $("code", pre);
      const cls = code ? Array.from(code.classList).find((c) => c.startsWith("language-")) : "";
      const lang = cls ? cls.slice(9) : "text";
      const lines = (code ? code.textContent : pre.textContent).replace(/\n$/, "").split("\n").length;
      const wrap = document.createElement("div");
      wrap.className = "code-block";
      wrap.dataset.codeIndex = String(i);
      pre.parentNode.insertBefore(wrap, pre);
      wrap.appendChild(pre);

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "code-fold-btn";
      btn.dataset.codeFold = String(i);
      btn.textContent = "折叠";
      wrap.appendChild(btn);

      const hint = document.createElement("div");
      hint.className = "code-fold-hint";
      hint.dataset.codeFold = String(i);
      hint.textContent = `已折叠 · ${lang} · ${lines} 行 · 点击展开`;
      wrap.appendChild(hint);

      if (state.collapsedCode.has(String(i))) wrap.classList.add("collapsed");
      syncCodeFold(wrap);
    });
  }

  function syncCodeFold(wrap) {
    const collapsed = wrap.classList.contains("collapsed");
    const btn = $(".code-fold-btn", wrap);
    if (btn) {
      btn.textContent = collapsed ? "展开" : "折叠";
      btn.setAttribute("aria-expanded", String(!collapsed));
    }
  }

  function slug(text, i) {
    return "h-" + i + "-" + text.toLowerCase().trim().replace(/[^\w\u4e00-\u9fff]+/g, "-").slice(0, 40);
  }
  function buildToc(box) {
    const heads = $$("h1,h2,h3,h4", box);
    const toc = $("#toc");
    toc.innerHTML = heads.length ? heads.map((h, i) => {
      h.id = slug(h.textContent, i);
      const lv = Number(h.tagName[1]);
      return `<a class="lv${lv}" href="#${h.id}" onclick="document.getElementById('${h.id}').scrollIntoView();return false;">${esc(h.textContent)}</a>`;
    }).join("") : `<div style="padding:12px" class="muted">本页没有标题</div>`;
  }

  /* ---------------------------------------------------- 文本选区 / 替换 -- */
  function snapshotSelection() {
    if (state.mode === "edit") {
      const ta = $("#editor");
      state.selection = { text: ta.value.slice(ta.selectionStart, ta.selectionEnd),
        start: ta.selectionStart, end: ta.selectionEnd };
    } else {
      const s = window.getSelection?.()?.toString?.() || "";
      state.selection = { text: s, start: -1, end: -1 };
    }
    state.lastSelection = state.selection.text;
    return state.selection;
  }

  function getSelectionText() {
    if (state.mode === "edit") {
      const ta = $("#editor");
      const s = ta.selectionStart, e = ta.selectionEnd;
      state.selection = { text: ta.value.slice(s, e), start: s, end: e };
    } else {
      const s = window.getSelection?.()?.toString?.() || state.lastSelection || "";
      state.selection = { text: s, start: -1, end: -1 };
    }
    return state.selection.text;
  }

  function sourceText(whole) {
    const sel = whole ? "" : getSelectionText();
    const content = state.mode === "edit" ? $("#editor").value : (state.current?.content || "");
    return { text: sel || content, selected: !!sel, whole: whole || !sel };
  }

  function applyResultText(result, mode) {
    if (!state.current) return;
    if (mode === "replace-selection" && state.selection.start >= 0 && state.mode === "edit") {
      const ta = $("#editor"), s = state.selection.start, e = state.selection.end;
      ta.value = ta.value.slice(0, s) + result + ta.value.slice(e);
      ta.focus(); ta.setSelectionRange(s, s + result.length);
      markDirty();
    } else if (mode === "replace-selection" && state.selection.text) {
      const content = state.current.content;
      const needle = state.selection.text;
      const i = content.indexOf(needle);
      if (i < 0) { toast("预览模式下未能在源码里定位选中文字，请改用「复制」或切到编辑模式", true); return; }
      if (content.lastIndexOf(needle) !== i) {
        toast("这段文字在笔记里出现多次，预览模式无法判断是哪一处；请按 Ctrl+E 进入源码编辑后再替换，或用「替换整篇」/「复制结果」。", true);
        return;
      }
      state.current.content = content.slice(0, i) + result + content.slice(i + needle.length);
      if (state.mode === "edit") $("#editor").value = state.current.content;
      renderPreview(state.current.content); markDirty();
    } else {
      state.current.content = result;
      if (state.mode === "edit") { $("#editor").value = result; updateEditorInfo(); }
      else renderPreview(result);
      markDirty();
    }
    toast("已应用到笔记（记得保存）");
  }

  /* ------------------------------------------------------------ 模态 ---- */
  function openModal(title, body, foot, wide = false) {
    $("#modal-title").textContent = title;
    $("#modal-body").innerHTML = body;
    $("#modal-foot").innerHTML = foot || "";
    $("#modal").classList.toggle("wide", wide);
    $("#modal-backdrop").hidden = false;
    state.modal = title;
  }
  function closeModal() {
    $("#modal-backdrop").hidden = true;
    state.modal = null;
    state.pendingPlan = null;
    state.uploadFiles = null;
  }

  /* ------------------------------------------------------------ 导入 ---- */
  function importDialog() {
    const imp = state.config.import || {};
    const cats = (state.treeData?.categories || []).map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
    const body = `
      <div class="callout">目录树会原样保留：<code>源目录/子目录/笔记.md</code> → <code>数据目录/目标路径/源目录名/子目录/笔记.md</code>。
      VNote 的 <code>vx_assets</code>、<code>vx_notebook</code> 与 LearnData 的 <code>.vuepress</code> 会自动忽略，只搬笔记文件。</div>
      <div class="tabs" id="imp-tabs">
        <button class="tab active" data-p="local">从本地路径导入</button>
        <button class="tab" data-p="upload">从浏览器选择文件 / 文件夹</button>
      </div>
      <div class="panel active" id="imp-local">
        <div class="field"><label>来源路径（单个 .md 文件，或一个目录）</label>
          <input type="text" id="imp-source" placeholder="F:\\package\\VNote-4.16.1-win64\\data  或  F:\\notes\\a.md" />
          <div class="hint">软件在本机运行，直接填绝对路径即可；会自动识别 VNote / LearnData / MdFlow 数据目录。</div></div>
        <label class="chk"><input type="checkbox" id="imp-recursive" checked /> 递归子目录</label>
        <label class="chk"><input type="checkbox" id="imp-keep" ${imp.keep_top_dir === false ? "" : "checked"} /> 保留原一级目录名（推荐，保证三者互迁）</label>
      </div>
      <div class="panel" id="imp-upload">
        <div class="field"><label>选择文件</label><input type="file" id="imp-files" multiple accept=".md,.markdown,.mdown,.txt" /></div>
        <div class="field"><label>或选择整个文件夹（保持相对目录结构）</label><input type="file" id="imp-dir" webkitdirectory directory /></div>
        <div class="hint" id="imp-upload-info">尚未选择文件</div>
      </div>
      <div class="field-row three">
        <div class="field"><label>存放到数据目录下的路径</label>
          <input type="text" id="imp-target" placeholder="留空 = 根目录" /><div class="hint">例如 notes/2026</div></div>
        <div class="field"><label>类别</label><input type="text" id="imp-category" list="imp-cats" placeholder="留空自动按一级目录推断" />
          <datalist id="imp-cats">${cats}</datalist></div>
        <div class="field"><label>同名文件</label><select id="imp-conflict">
          <option value="skip">跳过（最安全）</option><option value="overwrite">覆盖</option><option value="rename">自动改名（-1、-2…）</option>
        </select></div>
      </div>
      <div class="field"><label>忽略的目录名（逗号分隔）</label>
        <input type="text" id="imp-ignore" value="${esc((imp.ignore_dirs || []).join(", "))}" /></div>
      <div class="field"><button class="btn" id="imp-preview">① 预览将要导入的文件</button></div>
      <div id="imp-result"></div>`;
    const foot = `<span class="foot-note" id="imp-foot">先预览，再执行导入。</span>
      <button class="btn" data-close>取消</button>
      <button class="btn primary" id="imp-execute" disabled>② 确认导入</button>`;
    openModal("导入笔记", body, foot, true);

    $$("#imp-tabs .tab").forEach((t) => t.onclick = () => {
      $$("#imp-tabs .tab").forEach((x) => x.classList.toggle("active", x === t));
      $$(".panel", $("#modal-body")).forEach((p) => p.classList.toggle("active", p.id === "imp-" + t.dataset.p));
    });
    $("#modal-close").onclick = closeModal;
    $$("#modal-foot [data-close]").forEach((b) => b.onclick = closeModal);

    const readFiles = async (fileList, isDir) => {
      const arr = Array.from(fileList).filter((f) => /\.(md|markdown|mdown|txt)$/i.test(f.name));
      state.uploadFiles = [];
      for (const f of arr) {
        const rel = isDir ? (f.webkitRelativePath || f.name) : f.name;
        state.uploadFiles.push({ rel, content: await f.text() });
      }
      $("#imp-upload-info").textContent = `已选择 ${state.uploadFiles.length} 个笔记文件` +
        (arr.length ? "" : "（没有识别到 .md 文件）");
    };
    $("#imp-files").onchange = (e) => readFiles(e.target.files, false);
    $("#imp-dir").onchange = (e) => readFiles(e.target.files, true);

    $("#imp-preview").onclick = async () => {
      const payload = collectImportPayload();
      if (payload.files === null && !payload.source) { toast("请填写来源路径或选择文件", true); return; }
      $("#imp-result").innerHTML = `<span class="spinner"></span> 正在分析…`;
      try {
        const plan = await api("/api/import/preview", { method: "POST", body: payload });
        state.pendingPlan = plan;
        const labels = { vnote: "检测到 VNote 数据目录，将只导入 .md 并保持原目录树",
          learndata: "检测到 LearnData / VuePress 目录，将忽略 .vuepress 等配置目录",
          mdflow: "检测到 MdFlow 数据目录", directory: "普通目录", single: "单个文件", upload: "浏览器上传" };
        const rows = plan.items.slice(0, 300).map((i) =>
          `<div><span class="st-${i.status}">[${i.status}]</span> ${esc(i.src_rel || i.src)} → ${esc(i.dst)} <span class="muted">(${esc(i.category || "—")})</span></div>`).join("");
        $("#imp-result").innerHTML = `
          <div class="callout">${esc(labels[plan.detected] || plan.detected)}</div>
          <div class="field"><label>共 ${plan.total} 个文件：新增 ${plan.counts.new} · 跳过 ${plan.counts.skip} · 覆盖 ${plan.counts.overwrite} · 改名 ${plan.counts.renamed}</label>
            <div class="import-list">${rows || "<div>没有可导入的笔记文件</div>"}</div></div>`;
        $("#imp-foot").textContent = `目标目录：${plan.target || "数据目录根"}`;
        $("#imp-execute").disabled = plan.total === 0;
      } catch (e) { $("#imp-result").innerHTML = `<div class="callout warn">${esc(e.message)}</div>`; }
    };
    $("#imp-execute").onclick = async () => {
      if (!state.pendingPlan) return;
      const btn = $("#imp-execute"); btn.disabled = true; btn.textContent = "导入中…";
      try {
        const r = await api("/api/import", { method: "POST", body: { plan: state.pendingPlan } });
        state.treeData = r.tree; renderTree();
        toast(`导入完成：新增 ${r.result.stat.created} · 覆盖 ${r.result.stat.overwritten} · 跳过 ${r.result.stat.skipped}` +
          (r.result.errors.length ? ` · 失败 ${r.result.stat.failed}` : ""));
        if (r.result.errors.length) console.warn(r.result.errors);
        closeModal();
      } catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = "② 确认导入"; }
    };
  }

  function collectImportPayload() {
    const ignore = $("#imp-ignore").value.split(/[,，]/).map((s) => s.trim()).filter(Boolean);
    const p = {
      source: $("#imp-source").value.trim(),
      target: $("#imp-target").value.trim(),
      category: $("#imp-category").value.trim(),
      category_mode: $("#imp-category").value.trim() ? "fixed" : "auto",
      recursive: $("#imp-recursive").checked,
      keep_top_dir: $("#imp-keep").checked,
      conflict: $("#imp-conflict").value,
      ignore_dirs: ignore.length ? ignore : undefined,
    };
    // 浏览器上传模式优先
    if (state.uploadFiles && state.uploadFiles.length) p.files = state.uploadFiles;
    return p;
  }

  /* ------------------------------------------------------------ 设置 ---- */
  function settingsDialog(tab = "general") {
    const c = state.config;
    const r = c.render || {}, t = c.translate || {}, l = c.llm || {}, s = c.server || {}, u = c.ui || {};
    const px = (c.network || {}).proxy || {};
    const provRows = (t.providers || {});
    const transInputs = (state.catalog.translate || []).map((p) => {
      const conf = provRows[p.id] || {};
      return `<div class="field-row"><div class="field"><label>${esc(p.name)} · endpoint</label>
          <input type="text" data-t-endpoint="${p.id}" value="${esc(conf.endpoint || p.endpoint || "")}" /></div>
        <div class="field"><label>API Key${p.need_key ? "（必填）" : "（可选）"}</label>
          <input type="password" data-t-key="${p.id}" value="${esc(conf.api_key || "")}"
            placeholder="${esc(p.need_key ? "未配置 · 格式见下方说明" : "可留空")}" />
          <div class="hint">${esc(p.hint)}</div></div></div>`;
    }).join("");
    const profileOpts = Object.entries(l.profiles || {}).map(([id, p]) =>
      `<option value="${esc(id)}" ${id === (l.active_profile || "ollama") ? "selected" : ""}>${esc(p.name || id)}（${esc(p.model || "")}）${p.need_key ? " · 需 Key" : ""}</option>`).join("");
    const presets = (state.catalog.llm_presets || []).map((p) =>
      `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("");

    const body = `
      <div class="tabs" id="set-tabs">
        ${[["general", "常规"], ["theme", "主题"], ["render", "渲染"], ["translate", "翻译"],
           ["llm", "AI / LLM"], ["import", "导入兼容"], ["about", "关于"]]
          .map(([id, n]) => `<button class="tab ${id === tab ? "active" : ""}" data-p="${id}">${n}</button>`).join("")}
      </div>
      <div class="panel ${tab === "general" ? "active" : ""}" id="set-general">
        <div class="field"><label>笔记数据目录（留空 = 项目下 data/）</label>
          <input type="text" id="set-vault" value="${esc(c.vault || "")}" placeholder="F:\\notes\\data" />
          <div class="hint">改成你的 VNote data 或 LearnData src 路径，即可直接读写同一批笔记；修改后服务端会立即切换。</div></div>
        <div class="field-row three">
          <div class="field"><label>监听地址</label><input type="text" id="set-host" value="${esc(s.host || "127.0.0.1")}" /></div>
          <div class="field"><label>端口</label><input type="number" id="set-port" value="${esc(s.port || 8765)}" /></div>
          <div class="field"><label>访问令牌（可选）</label><input type="password" id="set-token" value="********" /></div>
        </div>
        <div class="field-row three">
          <div class="field"><label>HTTP 代理</label>
            <label class="chk"><input type="checkbox" id="set-proxy-on" ${px.enabled ? "checked" : ""} /> 启用代理</label>
            <div class="hint">Clash / V2Ray 等本地代理；Ollama 等 127.0.0.1 本机服务永远直连。</div></div>
          <div class="field"><label>代理 IP</label><input type="text" id="set-proxy-host" value="${esc(px.host || "127.0.0.1")}" placeholder="127.0.0.1" /></div>
          <div class="field"><label>代理端口</label><input type="number" id="set-proxy-port" value="${esc(px.port || 7890)}" placeholder="7890" /></div>
        </div>
        <div class="field-row three">
          <div class="field"><label>正文字号</label><input type="number" id="set-font" value="${esc(u.font_size || 16)}" /></div>
          <div class="field"><label>侧栏宽度 (px)</label><input type="number" id="set-side" value="${esc(u.sidebar_width || 272)}" /></div>
          <div class="field"><label>打开笔记时</label><select id="set-mode">
            <option value="preview" ${u.default_mode !== "edit" ? "selected" : ""}>预览阅读（默认）</option>
            <option value="edit" ${u.default_mode === "edit" ? "selected" : ""}>源码编辑</option></select></div>
        </div>
        <label class="chk"><input type="checkbox" id="set-browser" ${s.open_browser === false ? "" : "checked"} /> 启动时打开浏览器</label>
        <label class="chk"><input type="checkbox" id="set-draft" ${u.auto_save_draft === false ? "" : "checked"} /> 编辑内容自动存本地草稿</label>
      </div>
      <div class="panel ${tab === "theme" ? "active" : ""}" id="set-theme">
        <div class="field"><label>界面主题（${(state.catalog.themes || []).length} 套，切换即时生效）</label>
          <select id="set-theme-select">${(state.catalog.themes || []).map((x) =>
            `<option value="${esc(x.id)}" ${x.id === state.theme ? "selected" : ""}>${esc(x.name)}（${x.mode === "dark" ? "暗色" : "亮色"}）</option>`).join("")}</select></div>
        <div class="callout">主题、字号、侧栏宽度等都会写入 <code>config.json</code>，下次启动自动载入。</div>
      </div>
      <div class="panel ${tab === "render" ? "active" : ""}" id="set-render">
        <div class="field-row">
          <div class="field"><label>渲染资源来源</label><select id="set-source">
            <option value="auto" ${r.source !== "cdn" && r.source !== "local" ? "selected" : ""}>自动（本地优先，缺失回退 CDN）</option>
            <option value="cdn" ${r.source === "cdn" ? "selected" : ""}>仅 CDN</option>
            <option value="local" ${r.source === "local" ? "selected" : ""}>仅本地 vendor</option></select>
            <div class="hint">离线使用可运行 <code>python scripts/fetch_vendor.py</code> 把渲染库下载到 web/vendor/。</div></div>
          <div class="field"><label>数学公式分隔符</label><select id="set-math">
            <option value="all" ${r.math_delimiters !== "dollars" && r.math_delimiters !== "brackets" ? "selected" : ""}>全部（$…$ 与 \\(…\\) 都支持）</option>
            <option value="dollars" ${r.math_delimiters === "dollars" ? "selected" : ""}>仅 $…$ / $$…$$</option>
            <option value="brackets" ${r.math_delimiters === "brackets" ? "selected" : ""}>仅 \\(…\\) / \\[…\\]</option></select></div>
        </div>
        <div class="field"><label>Mermaid 图表主题</label><select id="set-mermaid">
          <option value="default" ${r.mermaid_theme !== "dark" ? "selected" : ""}>跟随界面明暗</option>
          <option value="dark" ${r.mermaid_theme === "dark" ? "selected" : ""}>强制暗色</option></select></div>
        <label class="chk"><input type="checkbox" id="set-forms" ${r.allow_html_forms === false ? "" : "checked"} /> 允许 HTML 内嵌表单等标签</label>
        <label class="chk"><input type="checkbox" id="set-script" ${r.allow_inline_script ? "checked" : ""} /> 允许内嵌脚本（不安全，仅本地可信笔记）</label>
        <div class="callout warn">默认会清除 <code>&lt;script&gt;</code> 与 <code>on*</code> 事件属性；勾选「允许内嵌脚本」后不再做清理，请只打开自己写的笔记。</div>
      </div>
      <div class="panel ${tab === "translate" ? "active" : ""}" id="set-translate">
        <div class="field-row three">
          <div class="field"><label>默认翻译服务</label><select id="set-t-provider">
            ${(state.catalog.translate || []).map((p) => `<option value="${esc(p.id)}" ${t.default_provider === p.id ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select></div>
          <div class="field"><label>源语言</label><select id="set-t-source">${langOptions(t.source_lang || "auto", true)}</select></div>
          <div class="field"><label>目标语言</label><select id="set-t-target">${langOptions(t.target_lang && t.target_lang !== "auto" ? t.target_lang : "zh-CN")}</select></div>
        </div>
        <div class="field"><label>超时（秒）</label><input type="number" id="set-t-timeout" value="${esc(t.timeout || 20)}" /></div>
        ${transInputs}
        <div class="callout">内置 ${(state.catalog.translate || []).length} 个翻译源：免费的 MyMemory / Google gtx / LibreTranslate / Lingva，
          国内的百度翻译、有道智云、彩云小译，以及 DeepL、微软 Azure 与自定义 HTTP 接口。
          需凭证的服务把复合 Key 填在对应「API Key」里（格式见输入框下方提示），签名由后端自动计算。
          翻译由本机后端代理发出，浏览器不受 CORS 限制；长文本会自动分块。</div>
      </div>
      <div class="panel ${tab === "llm" ? "active" : ""}" id="set-llm">
        <div class="field-row">
          <div class="field"><label>当前配置</label><select id="set-l-profile">${profileOpts}</select></div>
          <div class="field"><label>一键填入预设</label><select id="set-l-preset"><option value="">选择服务…</option>${presets}</select></div>
        </div>
        <div class="field-row three">
          <div class="field"><label>配置 ID</label><input type="text" id="set-l-id" value="${esc(l.active_profile || "ollama")}" /></div>
          <div class="field"><label>名称</label><input type="text" id="set-l-name" /></div>
          <div class="field"><label>接口类型</label><select id="set-l-type">
            <option value="openai">OpenAI 兼容（含所有本地服务）</option>
            <option value="anthropic">Anthropic 兼容</option></select></div>
        </div>
        <div class="field-row">
          <div class="field"><label>API 地址 (base_url)</label><input type="text" id="set-l-base" /></div>
          <div class="field"><label>模型名</label><input type="text" id="set-l-model" /></div>
        </div>
        <div class="field-row three">
          <div class="field"><label>API Key（本地服务可留空）</label><input type="password" id="set-l-key" value="********" /></div>
          <div class="field"><label>temperature</label><input type="number" step="0.1" id="set-l-temp" value="0.3" /></div>
          <div class="field"><label>超时（秒）</label><input type="number" id="set-l-timeout" value="${esc(l.timeout || 120)}" /></div>
        </div>
        <div class="field"><label>自定义指令（「自定义指令」动作使用）</label>
          <textarea id="set-l-custom" placeholder="例如：把这段内容整理成 FAQ 格式">${esc(l.custom_instruction || "")}</textarea></div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">
          <button class="btn" id="set-l-test">测试连接</button>
          <button class="btn" id="set-l-save">保存 / 新增此配置</button>
          <button class="btn danger" id="set-l-del">删除此配置</button>
        </div>
        <div class="callout">「当前配置」下拉可直接选到 ${Object.keys(l.profiles || {}).length} 个内置配置：
          <b>阿里云百炼（通义千问）、腾讯混元、百度千帆（文心）、火山方舟（豆包）、硅基流动</b>，
          以及 DeepSeek / Kimi / 智谱 / OpenAI 与 Ollama 等本地服务。云配置选中后填好 API Key 并保存即可使用；
          也可用「一键填入预设」快速新建。它们都提供 OpenAI 兼容的 /chat/completions。
          Key 保存在本机 config.json，不会上传到任何第三方。</div>
      </div>
      <div class="panel ${tab === "import" ? "active" : ""}" id="set-import">
        <div class="field"><label>导入时忽略的目录名（逗号分隔）</label>
          <input type="text" id="set-i-ignore" value="${esc((c.import?.ignore_dirs || []).join(", "))}" /></div>
        <div class="field-row three">
          <div class="field"><label>笔记扩展名</label><input type="text" id="set-i-ext" value="${esc((c.import?.extensions || []).join(", "))}" /></div>
          <div class="field"><label>默认冲突策略</label><select id="set-i-conflict">
            ${["skip", "overwrite", "rename"].map((x) => `<option value="${x}" ${c.import?.conflict === x ? "selected" : ""}>${x}</option>`).join("")}</select></div>
          <div class="field"><label>类别推断</label><select id="set-i-cat">
            <option value="auto" ${c.import?.category_mode !== "fixed" ? "selected" : ""}>按一级目录自动</option>
            <option value="fixed" ${c.import?.category_mode === "fixed" ? "selected" : ""}>导入向导里手填</option></select></div>
        </div>
        <div class="field"><label>中文路径 → 英文缩写映射表（每行 原名字=新名字，可留空）</label>
          <textarea id="set-i-map" placeholder="下载工具=download\n网址导航=nav">${esc(Object.entries(c.import?.path_map || {}).map(([k, v]) => `${k}=${v}`).join("\n"))}</textarea>
          <div class="hint">默认留空即直接保留中文路径（VuePress / VitePress 均支持中文目录）。托管环境不支持中文 URL 时再填。</div></div>
        <label class="chk"><input type="checkbox" id="set-i-keep" ${c.import?.keep_top_dir === false ? "" : "checked"} /> 目录导入保留原一级目录名</label>
        <label class="chk"><input type="checkbox" id="set-i-strip" ${c.import?.strip_space_in_filename ? "checked" : ""} /> 去掉文件名首尾空格</label>
      </div>
      <div class="panel ${tab === "about" ? "active" : ""}" id="set-about">
        <div class="callout"><b>MdFlow 1.0.0 · 墨流笔记</b><br>
        笔记就是 .md 文件，目录就是分类树；与 VNote、LearnData 直接互迁。<br>
        Python 标准库后端 + 原生 HTML/CSS/JS 前端，零第三方依赖。</div>
        <div class="field"><label>数据目录</label><input type="text" readonly value="${esc(state.treeData?.path || "")}" /></div>
        <div class="field"><label>配置文件</label><input type="text" readonly value="${esc(state.metaPath)}" /></div>
        <div style="display:flex;gap:8px;margin-bottom:12px"><button class="btn" id="set-backup">下载全部笔记 zip</button>
          <button class="btn" id="set-examples">载入示例笔记</button>
          <button class="btn" id="set-help">⌨ 快捷键（F1）</button></div>
        ${shortcutTableHtml()}
      </div>`;
    const foot = `<span class="foot-note">修改后点「保存设置」；服务地址/端口变更需重启程序。</span>
      <button class="btn" data-close>关闭</button><button class="btn primary" id="set-save">保存设置</button>`;
    openModal("设置", body, foot, true);
    $$("#set-tabs .tab").forEach((b) => b.onclick = () => {
      $$("#set-tabs .tab").forEach((x) => x.classList.toggle("active", x === b));
      $$(".panel", $("#modal-body")).forEach((p) => p.classList.toggle("active", p.id === "set-" + b.dataset.p));
    });
    $("#modal-close").onclick = closeModal;
    $$("#modal-foot [data-close]").forEach((b) => b.onclick = closeModal);

    // 主题即时预览
    $("#set-theme-select").onchange = (e) => applyTheme(e.target.value, false);

    // LLM 表单
    const loadProfile = (id) => {
      const p = (l.profiles || {})[id] || {};
      $("#set-l-id").value = id; $("#set-l-name").value = p.name || id;
      $("#set-l-type").value = p.type || "openai"; $("#set-l-base").value = p.base_url || "";
      $("#set-l-model").value = p.model || ""; $("#set-l-temp").value = p.temperature ?? 0.3;
      $("#set-l-key").value = "********";
      $("#set-l-profile").value = id;
    };
    loadProfile(l.active_profile || Object.keys(l.profiles || {})[0] || "ollama");
    $("#set-l-profile").onchange = (e) => loadProfile(e.target.value);
    $("#set-l-preset").onchange = (e) => {
      const p = (state.catalog.llm_presets || []).find((x) => x.id === e.target.value);
      if (!p) return;
      const id = p.id === "custom" ? "custom" : p.id;
      $("#set-l-id").value = id; $("#set-l-name").value = p.name;
      $("#set-l-base").value = p.base_url; $("#set-l-model").value = p.model;
      $("#set-l-type").value = "openai"; $("#set-l-key").value = "";
      toast(`已填入 ${p.name}：${p.hint}`);
    };
    const collectProfile = () => {
      const id = $("#set-l-id").value.trim();
      const old = state.config.llm?.profiles?.[id] || {};
      return {
        name: $("#set-l-name").value.trim() || id,
        type: $("#set-l-type").value,
        base_url: $("#set-l-base").value.trim(),
        model: $("#set-l-model").value.trim(),
        api_key: $("#set-l-key").value,
        temperature: Number($("#set-l-temp").value || 0.3),
        need_key: old.need_key === true,   // 编辑预设时别把「需 Key」标记弄丢
      };
    };
    $("#set-l-test").onclick = async () => {
      const btn = $("#set-l-test"); btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> 测试中`;
      try {
        const r = await api("/api/llm/test", { method: "POST", body: {
          profile: "__inline__", inline_profile: collectProfile(), timeout: 25 } });
        toast(`连接成功：${r.reply || "OK"}`);
      } catch (e) { toast("连接失败：" + e.message, true); }
      btn.disabled = false; btn.textContent = "测试连接";
    };
    $("#set-l-save").onclick = () => {
      const id = $("#set-l-id").value.trim();
      if (!id) { toast("请填配置 ID", true); return; }
      const p = collectProfile();
      state.config.llm = state.config.llm || {};
      state.config.llm.profiles = state.config.llm.profiles || {};
      state.config.llm.profiles[id] = p;
      state.config.llm.active_profile = id;
      toast("已暂存，点「保存设置」写入配置文件");
    };
    $("#set-l-del").onclick = () => {
      const id = $("#set-l-id").value.trim();
      if (!id || Object.keys(state.config.llm?.profiles || {}).length <= 1) { toast("至少保留一个配置", true); return; }
      delete state.config.llm.profiles[id];
      const first = Object.keys(state.config.llm.profiles)[0];
      state.config.llm.active_profile = first; loadProfile(first);
      toast("已暂存删除，点「保存设置」生效");
    };
    $("#set-help").onclick = shortcutHelpDialog;
    $("#set-backup").onclick = () => window.location.href = "/api/backup";
    $("#set-examples").onclick = async () => {
      try { const r = await api("/api/examples", { method: "POST" }); state.treeData = r.tree; renderTree();
        toast(`已载入 ${r.installed} 篇示例笔记`); } catch (e) { toast(e.message, true); }
    };

    $("#set-save").onclick = async () => {
      const map = {};
      $("#set-i-map").value.split("\n").forEach((line) => {
        const i = line.indexOf("=");
        if (i > 0) map[line.slice(0, i).trim()] = line.slice(i + 1).trim();
      });
      const cfg = {
        vault: $("#set-vault").value.trim(),
        server: { host: $("#set-host").value.trim() || "127.0.0.1",
          port: Number($("#set-port").value || 8765), token: $("#set-token").value,
          open_browser: $("#set-browser").checked },
        network: { proxy: {
          enabled: $("#set-proxy-on").checked,
          host: $("#set-proxy-host").value.trim() || "127.0.0.1",
          port: Number($("#set-proxy-port").value || 7890),
        } },
        ui: { theme: $("#set-theme-select").value, font_size: Number($("#set-font").value || 16),
          sidebar_width: Number($("#set-side").value || 272),
          default_mode: $("#set-mode").value, auto_save_draft: $("#set-draft").checked },
        render: { source: $("#set-source").value, math_delimiters: $("#set-math").value,
          mermaid_theme: $("#set-mermaid").value, allow_html_forms: $("#set-forms").checked,
          allow_inline_script: $("#set-script").checked },
        translate: { default_provider: $("#set-t-provider").value,
          source_lang: $("#set-t-source").value.trim(), target_lang: $("#set-t-target").value.trim(),
          timeout: Number($("#set-t-timeout").value || 20), providers: {} },
        llm: { active_profile: state.config.llm?.active_profile || "ollama",
          timeout: Number($("#set-l-timeout").value || 120),
          custom_instruction: $("#set-l-custom").value,
          profiles: state.config.llm?.profiles || {} },
        import: { ignore_dirs: $("#set-i-ignore").value.split(/[,，]/).map((x) => x.trim()).filter(Boolean),
          extensions: $("#set-i-ext").value.split(/[,，]/).map((x) => x.trim()).filter(Boolean),
          conflict: $("#set-i-conflict").value, category_mode: $("#set-i-cat").value,
          keep_top_dir: $("#set-i-keep").checked, strip_space_in_filename: $("#set-i-strip").checked,
          path_map: map },
      };
      (state.catalog.translate || []).forEach((p) => {
        cfg.translate.providers[p.id] = {
          endpoint: $(`[data-t-endpoint="${p.id}"]`).value.trim(),
          api_key: $(`[data-t-key="${p.id}"]`).value,
        };
      });
      try {
        const r = await api("/api/config", { method: "PUT", body: cfg });
        // 访问令牌变更：PUT 用旧令牌通过校验，成功后才把新令牌写进浏览器
        const tok = $("#set-token").value;
        if (tok !== "********") {
          try {
            if (tok.trim()) localStorage.setItem("mdflow.token", tok.trim());
            else localStorage.removeItem("mdflow.token");
          } catch { /* ignore */ }
        }
        state.config = r.config;
        applyUiConfig();
        applyTheme(r.config.ui.theme, false);
        await refreshTree();
        closeModal();
        toast("设置已保存到 config.json");
      } catch (e) { toast("保存失败：" + e.message, true); }
    };
  }

  function applyUiConfig() {
    const u = state.config.ui || {};
    document.body.style.setProperty("--font-size", (u.font_size || 16) + "px");
    document.body.style.setProperty("--sidebar-width", (u.sidebar_width || 272) + "px");
    $("#toc-panel").classList.toggle("collapsed", !u.show_toc);
  }

  /* --------------------------------------------------- 翻译 / AI 面板 -- */
  function serviceDialog(kind) {
    const isAI = kind === "ai";
    const t = state.config.translate || {}, l = state.config.llm || {};
    const providers = isAI
      ? Object.entries(l.profiles || {}).map(([id, p]) => `<option value="${esc(id)}">${esc(p.name || id)}</option>`).join("")
      : (state.catalog.translate || []).map((p) => `<option value="${esc(p.id)}" ${t.default_provider === p.id ? "selected" : ""}>${esc(p.name)}</option>`).join("");
    const actions = (state.catalog.actions || []).map((a) =>
      `<option value="${esc(a.id)}" title="${esc(a.desc)}">${esc(a.name)} — ${esc(a.desc)}</option>`).join("");
    const body = `
      <div class="callout">默认处理<b>选中的文字</b>；没有选中内容时处理<b>整篇笔记</b>，也可以在「处理范围」里临时切换。结果不会自动写回，需你确认替换或复制。</div>
      <div class="field-row three">
        <div class="field"><label>${isAI ? "LLM 配置" : "翻译服务"}</label><select id="svc-provider">${providers}</select></div>
        ${isAI ? `<div class="field"><label>动作</label><select id="svc-action">${actions}</select></div>
                  <div class="field"><label>处理范围</label><select id="svc-scope">
                    <option value="selection">选中内容</option><option value="whole">整篇笔记</option></select></div>`
                : `<div class="field"><label>源语言</label><select id="svc-source">${langOptions(t.source_lang || "auto", true)}</select></div>
                   <div class="field"><label>目标语言</label><select id="svc-target">${langOptions(t.target_lang && t.target_lang !== "auto" ? t.target_lang : "zh-CN")}</select></div>`}
      </div>
      ${isAI ? "" : `<div class="field"><label>处理范围</label>
        <select id="svc-scope"><option value="selection">选中内容</option>
          <option value="whole">整篇笔记</option></select>
        <div class="hint">没有选中文字时会自动用整篇笔记；这里可临时改成整篇，或重新选中文字后切回。</div></div>`}
      ${isAI ? `<div class="field" id="svc-custom-wrap" hidden><label>自定义指令</label>
        <textarea id="svc-custom" placeholder="说明你希望怎么处理这段 Markdown">${esc(l.custom_instruction || "")}</textarea></div>` : ""}
      <div class="field"><label>待处理内容</label><textarea id="svc-source-text" class="result-text" style="min-height:120px"></textarea></div>
      <button class="btn primary" id="svc-run">${isAI ? "✦ 调用 LLM" : "文/A 开始翻译"}</button>
      <div class="field" style="margin-top:14px"><label>结果（可编辑）</label>
        <textarea id="svc-result" class="result-text" placeholder="结果会显示在这里"></textarea></div>`;
    const foot = `<span class="foot-note" id="svc-note">请先在设置里配置好服务。</span>
      <button class="btn" data-close>关闭</button>
      <button class="btn" id="svc-copy" disabled>复制结果</button>
      <button class="btn" id="svc-saveas" disabled>另存为新笔记</button>
      <button class="btn" id="svc-replace" disabled>替换选中内容</button>
      <button class="btn primary" id="svc-replace-all" disabled>替换整篇</button>`;
    openModal(isAI ? "AI 处理笔记" : "翻译笔记", body, foot, true);
    $("#modal-close").onclick = closeModal;
    $$("#modal-foot [data-close]").forEach((b) => b.onclick = closeModal);

    const src = sourceText(false);
    $("#svc-source-text").value = src.text;
    $("#svc-note").textContent = src.whole ? "当前没有选中内容，将处理整篇笔记" : `已选中 ${src.text.length} 个字符`;
    // 翻译与 AI 共用「处理范围」下拉：可临时从「选中内容」切到「整篇笔记」
    const wholeText = () => state.mode === "edit" ? $("#editor").value : (state.current?.content || "");
    const scope = $("#svc-scope");
    scope.value = src.whole ? "whole" : "selection";
    scope.onchange = () => {
      const whole = scope.value === "whole";
      $("#svc-source-text").value = whole
        ? wholeText()
        : (getSelectionText() || state.lastSelection || "");
      if (whole) state.selection = { text: "", start: -1, end: -1 };
      $("#svc-note").textContent = whole ? "将处理整篇笔记" : "将处理选中的内容";
    };
    if (isAI) {
      const action = $("#svc-action");
      action.value = "portable";
      action.onchange = () => { $("#svc-custom-wrap").hidden = action.value !== "custom"; };
    }
    $("#svc-run").onclick = async () => {
      const btn = $("#svc-run"); const old = btn.textContent;
      btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> 处理中…`;
      $("#svc-note").textContent = "请求中，请稍候（本地模型或长文本可能较慢）";
      try {
        let r;
        if (isAI) {
          r = await api("/api/llm", { method: "POST", body: {
            profile: $("#svc-provider").value, action: $("#svc-action").value,
            instruction: $("#svc-custom")?.value || "", text: $("#svc-source-text").value,
            scope: $("#svc-scope").value,
          } });
        } else {
          r = await api("/api/translate", { method: "POST", body: {
            provider: $("#svc-provider").value, source: $("#svc-source").value,
            target: $("#svc-target").value, text: $("#svc-source-text").value,
          } });
        }
        $("#svc-result").value = r.text;
        ["#svc-copy", "#svc-saveas", "#svc-replace", "#svc-replace-all"].forEach((s) => $(s).disabled = false);
        $("#svc-note").textContent = `${isAI ? r.action_name : r.provider} · 输入 ${r.characters} 字符` +
          (r.chunks ? ` · 分 ${r.chunks} 块` : "");
      } catch (e) { $("#svc-note").textContent = "失败：" + e.message; toast(e.message, true); }
      btn.disabled = false; btn.textContent = old;
    };
    $("#svc-copy").onclick = async () => {
      try { await navigator.clipboard.writeText($("#svc-result").value); toast("已复制"); }
      catch { $("#svc-result").select(); document.execCommand("copy"); toast("已复制"); }
    };
    $("#svc-replace").onclick = () => applyResultText($("#svc-result").value, "replace-selection");
    $("#svc-replace-all").onclick = () => applyResultText($("#svc-result").value, "replace-all");
    $("#svc-saveas").onclick = async () => {
      if (!state.current) return;
      const base = state.current.path.replace(/\.md$/i, "") + (isAI ? "-ai" : "-译文") + ".md";
      const path = prompt("新笔记路径：", base);
      if (!path) return;
      try {
        await api("/api/note", { method: "POST", body: { path, content: $("#svc-result").value } });
        await refreshTree(false); toast("已另存为 " + path);
      } catch (e) { toast(e.message, true); }
    };
  }

  /* ------------------------------------------------------------ 搜索 ---- */
  let searchTimer = null;
  function bindSearch() {
    const input = $("#global-search"), box = $("#search-results");
    input.oninput = () => {
      clearTimeout(searchTimer);
      const q = input.value.trim();
      if (!q) { box.hidden = true; return; }
      searchTimer = setTimeout(async () => {
        try {
          const r = await api("/api/search?q=" + encodeURIComponent(q));
          box.innerHTML = r.hits.length ? r.hits.map((h) =>
            `<button class="search-item" data-path="${esc(h.path)}"><b>${esc(h.name)}</b><small>${esc(h.snippet)}</small></button>`).join("")
            : `<div style="padding:10px" class="muted">没有匹配结果</div>`;
          box.hidden = false;
          $$(".search-item", box).forEach((b) => b.onclick = async () => {
            box.hidden = true; input.value = ""; await openNote(b.dataset.path);
          });
        } catch (e) { toast(e.message, true); }
      }, 220);
    };
    input.onblur = () => setTimeout(() => { box.hidden = true; }, 200);
  }

  /* ------------------------------------------------------------ 事件 ---- */
  function bindEvents() {
    $("#theme-select").onchange = (e) => applyTheme(e.target.value);
    $("#btn-refresh").onclick = () => refreshTree().then(() => toast("已刷新"));
    $("#btn-import").onclick = importDialog;
    $("#welcome-import").onclick = importDialog;
    $("#btn-settings").onclick = () => settingsDialog();
    $("#btn-new").onclick = createNote;
    $("#btn-backup").onclick = () => { window.location.href = "/api/backup"; toast("正在生成备份 zip"); };
    $("#btn-examples").onclick = $("#welcome-examples").onclick = async () => {
      try { const r = await api("/api/examples", { method: "POST" });
        state.treeData = r.tree; renderTree(); toast(`已载入 ${r.installed} 篇示例笔记`); }
      catch (e) { toast(e.message, true); }
    };
    $("#mode-preview").onclick = () => setMode("preview");
    $("#mode-edit").onclick = () => setMode("edit");
    $("#btn-chart").onclick = () => {
      if (!state.current) { toast("请先打开一篇笔记", true); return; }
      setMode("edit");
      const ta = $("#editor");
      const tpl = "\n```mermaid\nflowchart TB\n    A[开始] --> B{判断}\n    B -->|是| C[结束]\n    B -->|否| D[重试] --> B\n```\n";
      const pos = ta.selectionStart;
      ta.value = ta.value.slice(0, pos) + tpl + ta.value.slice(pos);
      ta.focus(); ta.setSelectionRange(pos + tpl.length, pos + tpl.length);
      markDirty(); updateEditorInfo();
    };
    $("#btn-save").onclick = saveNote;
    $("#btn-delete").onclick = deleteCurrent;
    $("#btn-export").onclick = () => {
      if (!state.current) return;
      window.location.href = "/api/export?path=" + encodeURIComponent(state.current.path);
    };
    const snap = () => snapshotSelection();
    $("#btn-translate").addEventListener("mousedown", snap);
    $("#btn-ai").addEventListener("mousedown", snap);
    $("#btn-translate").onclick = () => state.current ? serviceDialog("translate") : toast("请先打开一篇笔记", true);
    $("#btn-ai").onclick = () => state.current ? serviceDialog("ai") : toast("请先打开一篇笔记", true);
    $("#btn-toc-close").onclick = () => $("#toc-panel").classList.add("collapsed");
    $("#float-edit").onclick = () => setMode("edit");
    $("#preview").ondblclick = () => setMode("edit");
    $("#preview").addEventListener("click", (e) => {
      const hit = e.target.closest("[data-code-fold]");
      if (!hit || !$("#preview").contains(hit)) return;
      const wrap = hit.closest(".code-block");
      if (!wrap) return;
      e.preventDefault(); e.stopPropagation();
      const collapsed = wrap.classList.toggle("collapsed");
      if (collapsed) state.collapsedCode.add(wrap.dataset.codeIndex);
      else state.collapsedCode.delete(wrap.dataset.codeIndex);
      syncCodeFold(wrap);
    });
    $("#editor").oninput = () => { updateEditorInfo(); markDirty(); };
    $("#editor").onkeydown = (e) => {
      const ctrl = e.ctrlKey || e.metaKey;
      if (e.key === "Tab") {
        e.preventDefault();
        const ta = e.target, s = ta.selectionStart;
        ta.value = ta.value.slice(0, s) + "  " + ta.value.slice(ta.selectionEnd);
        ta.setSelectionRange(s + 2, s + 2); markDirty(); updateEditorInfo();
        return;
      }
      if (!ctrl) return;
      const k = e.key.toLowerCase();
      const handled = () => { e.preventDefault(); e.stopPropagation(); };
      if (k === "b") { handled(); editWrap("**", "**", "粗体文字"); }
      else if (k === "i") { handled(); editWrap("*", "*", "斜体文字"); }
      else if (k === "`") { handled(); editWrap("`", "`", "代码"); }
      else if (e.shiftKey && k === "k") { handled(); editLink(); }
      else if (e.shiftKey && (k === "7" || e.code === "Digit7")) { handled(); editLinePrefix("", true); }
      else if (e.shiftKey && (k === "8" || e.code === "Digit8")) { handled(); editLinePrefix("- "); }
      else if (e.shiftKey && (k === "9" || e.code === "Digit9")) { handled(); editLinePrefix("> "); }
      else if (e.key === "Enter") {
        // Ctrl+Enter：保存并回到预览（保存失败时留在编辑态，不丢内容）
        handled();
        saveNote().then(() => { if (!state.dirty) setMode("preview"); });
      }
    };
    $("#category-filter").onchange = (e) => { state.filter = e.target.value; renderTree(); };
    // 兜底：即便弹窗是从非标准路径显示的，右上角 X 也一定能关掉它
    $("#modal-close").onclick = closeModal;
    $("#modal-backdrop").onclick = (e) => { if (e.target.id === "modal-backdrop") closeModal(); };
    bindSearch();
    document.addEventListener("keydown", (e) => {
      const ctrl = e.ctrlKey || e.metaKey;
      const k = e.key.toLowerCase();
      const bd = $("#modal-backdrop");
      const modalVisible = !bd.hidden || getComputedStyle(bd).display !== "none";
      const inEditor = e.target === $("#editor");
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName || "") || e.target.isContentEditable;

      if (e.key === "Escape") {
        // 弹窗可见时优先关闭；否则收起搜索结果
        if (modalVisible || state.modal) closeModal();
        else $("#search-results").hidden = true;
        return;
      }
      if (e.key === "F1" || (ctrl && (k === "/" || e.code === "Slash"))) {
        e.preventDefault(); shortcutHelpDialog(); return;
      }
      // 弹窗打开时，其余全局快捷键一律让位，避免在设置面板里误触新建/导入
      if (modalVisible) return;
      // 输入框里只放行编辑器自己的快捷键与 Ctrl+K 聚焦搜索
      if (typing && !inEditor && !(ctrl && k === "k")) return;

      if (ctrl && k === "s") { e.preventDefault(); state.mode === "edit" ? saveNote() : toast("当前是预览模式"); }
      else if (ctrl && k === "e") { e.preventDefault(); if (state.current) setMode(state.mode === "edit" ? "preview" : "edit"); }
      else if (ctrl && k === "p") { e.preventDefault(); if (state.current) setMode("preview"); }
      else if (ctrl && k === "k") { e.preventDefault(); $("#global-search").focus(); }
      else if (ctrl && k === ",") { e.preventDefault(); settingsDialog(); }
      else if (e.altKey && k === "n") { e.preventDefault(); createNote(); }
      else if (e.altKey && k === "i") { e.preventDefault(); importDialog(); }
    });
    window.addEventListener("beforeunload", (e) => { if (state.dirty) { e.preventDefault(); e.returnValue = ""; } });
  }

  /* -------------------------------------------------------------- init -- */
  async function init() {
    bindEvents();
    try {
      const info = await api("/api/config");
      state.config = info.config;
      state.metaPath = info.path;
      state.catalog = (await api("/api/catalog"));
      try { state.assets = await api("/api/assets"); } catch { state.assets = {}; }
      if (state.config.render?.source === "local") {
        // 严格离线模式：禁用样式表的 CDN onerror 回退，确保断网也不偷连外网
        ["#hljs-light", "#hljs-dark", "#katex-css"].forEach((s) => { $(s).onerror = null; });
      }
      fillThemes();
      applyUiConfig();
      applyTheme(state.config.ui?.theme || "xuanzhi", false);
      await refreshTree(false);
      let last = null;
      try { last = localStorage.getItem("mdflow.last"); } catch { /* ignore */ }
      if (last && (state.treeData.notes || []).some((n) => n.path === last)) {
        try { await openNote(last); } catch { /* 文件可能被移走 */ }
      }
      if (!state.assets?.has_local) console.info("[MdFlow] 使用 CDN 渲染资源；离线可运行 python scripts/fetch_vendor.py");
    } catch (e) {
      toast("初始化失败：" + e.message, true);
      console.error(e);
    }
  }
  document.addEventListener("DOMContentLoaded", init);
})();
