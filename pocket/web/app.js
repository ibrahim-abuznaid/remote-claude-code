/* Pocket Claude — client */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const api = async (path, opts = {}) => {
    const r = await fetch(path, { credentials: "same-origin", ...opts });
    if (r.status === 401) { location.href = "/login"; throw new Error("unauth"); }
    if (!r.ok) {
      const detail = (await r.json().catch(() => ({}))).detail || r.statusText;
      if (window.PocketDebug) PocketDebug.log("api", "error", path + " → " + r.status + " " + detail);
      throw new Error(detail);
    }
    return r.headers.get("content-type")?.includes("json") ? r.json() : r;
  };

  const QUICK = [
    "What changed since the last commit?",
    "Summarize this project",
    "Run the tests and report results",
    "What should I work on next?",
  ];

  const state = {
    projects: [], project: null, convs: [], convId: null,
    ws: null, running: false, attachments: [], turn: null, model: null,
  };

  // ---------- model picker ----------
  const MODELS = [
    { id: null, label: "Default", sub: "account default" },
    { id: "opus", label: "Opus", sub: "most capable" },
    { id: "sonnet", label: "Sonnet", sub: "balanced" },
    { id: "haiku", label: "Haiku", sub: "fastest" },
  ];
  const modelShort = (id) =>
    id ? id.charAt(0).toUpperCase() + id.slice(1) : "Auto";

  // ---------- utilities ----------
  const esc = (s) => s.replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const elem = (tag, cls, html) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html != null) e.innerHTML = html;
    return e;
  };

  let toastTimer;
  function toast(msg) {
    let t = $("toast"); if (!t) { t = elem("div", "toast"); t.id = "toast"; document.body.appendChild(t); }
    t.textContent = msg; t.style.display = "block";
    clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.style.display = "none"), 2600);
  }

  const chat = $("chat");
  chat.addEventListener("click", (e) => {
    const btn = e.target.closest(".code-copy");
    if (!btn) return;
    const pre = btn.closest(".code")?.querySelector("pre");
    if (!pre) return;
    navigator.clipboard?.writeText(pre.textContent).then(() => {
      btn.textContent = "Copied"; toast("Copied to clipboard");
      setTimeout(() => (btn.textContent = "Copy"), 1500);
    }).catch(() => toast("Copy failed"));
  });
  const atBottom = () => chat.scrollHeight - chat.scrollTop - chat.clientHeight < 120;
  function scrollDown(force) { if (force || atBottom()) chat.scrollTop = chat.scrollHeight; }

  // ---------- tool cards ----------
  const TOOL_CLASS = { Bash: "bash", Edit: "edit", Write: "write", MultiEdit: "edit",
    Read: "read", Grep: "grep", Glob: "glob" };

  function toolSummary(name, input) {
    input = input || {};
    if (name === "Bash") return input.command || "";
    if (name === "Read" || name === "Edit" || name === "Write" || name === "MultiEdit")
      return input.file_path || "";
    if (name === "Grep") return input.pattern || "";
    if (name === "Glob") return input.pattern || "";
    if (name === "TodoWrite") return "update todos";
    try { return JSON.stringify(input).slice(0, 80); } catch { return ""; }
  }

  function toolBodyHtml(name, input) {
    input = input || {};
    let h = "";
    if (name === "Bash") {
      h += `<div class="label">command</div><pre>${esc(input.command || "")}</pre>`;
    } else if (name === "Edit") {
      h += `<div class="label">${esc(input.file_path || "")}</div><pre>`;
      h += `<span class="diff-del">- ${esc((input.old_string || "").slice(0, 1200))}</span>\n`;
      h += `<span class="diff-add">+ ${esc((input.new_string || "").slice(0, 1200))}</span></pre>`;
    } else if (name === "Write") {
      h += `<div class="label">${esc(input.file_path || "")}</div><pre>${esc((input.content || "").slice(0, 1600))}</pre>`;
    } else {
      h += `<div class="label">input</div><pre>${esc(JSON.stringify(input, null, 1).slice(0, 1400))}</pre>`;
    }
    return h;
  }

  function addToolCard(parent, ev) {
    const cls = TOOL_CLASS[ev.name] || "";
    const card = elem("div", `tool ${cls}`);
    const head = elem("div", "tool-head",
      `<span class="tname">${esc(ev.name)}</span><span class="tsum">${esc(toolSummary(ev.name, ev.input))}</span><span class="tchev">▸</span>`);
    const body = elem("div", "tool-body", toolBodyHtml(ev.name, ev.input));
    head.addEventListener("click", () => card.classList.toggle("open"));
    card.appendChild(head); card.appendChild(body);
    parent.appendChild(card);
    return card;
  }

  function fillToolResult(card, ev) {
    if (!card) return;
    if (ev.is_error) card.classList.add("err");
    const body = card.querySelector(".tool-body");
    const out = elem("div");
    out.innerHTML = `<div class="label">${ev.is_error ? "error" : "result"}</div><pre>${esc((ev.content || "").slice(0, 4000))}</pre>`;
    body.appendChild(out);
  }

  // ---------- message rendering ----------
  function userBubble(text, images) {
    const m = elem("div", "msg user");
    if (images && images.length) {
      const row = elem("div", "msg-imgs");
      images.forEach((u) => { const i = elem("img"); i.src = u; row.appendChild(i); });
      m.appendChild(row);
    }
    if (text) m.appendChild(elem("div", "bubble", esc(text)));
    chat.appendChild(m); scrollDown(true);
  }

  function notice(text, kind) {
    if (window.PocketDebug) PocketDebug.log("notice", kind === "blocked" ? "error" : "info", text);
    chat.appendChild(elem("div", `notice ${kind || ""}`, esc(text)));
    scrollDown();
  }

  // a fresh assistant turn container holding text bubble + tool cards in order
  function newTurn() {
    const wrap = elem("div", "msg assistant");
    chat.appendChild(wrap);
    return { wrap, bubble: null, raw: "", tools: {}, lastBlock: null };
  }
  function ensureTurn() { if (!state.turn) state.turn = newTurn(); return state.turn; }
  function ensureBubble(t) {
    if (!t.bubble) { t.bubble = elem("div", "bubble streaming"); t.wrap.appendChild(t.bubble); }
    return t.bubble;
  }

  function handleEvent(ev) {
    switch (ev.type) {
      case "text": {
        const t = ensureTurn(); const b = ensureBubble(t);
        t.raw += ev.delta; b.innerHTML = PocketMd.formatMd(t.raw); b.classList.add("streaming");
        scrollDown(); break;
      }
      case "thinking": {
        const t = ensureTurn();
        if (!t.think) {
          const card = elem("div", "think");
          const head = elem("div", "think-head",
            `<span class="tname">Thinking</span><span class="tchev">▸</span>`);
          const body = elem("div", "think-body");
          head.addEventListener("click", () => card.classList.toggle("open"));
          card.appendChild(head); card.appendChild(body);
          t.wrap.appendChild(card); t.think = body;
        }
        t.think.textContent += ev.delta; scrollDown(); break;
      }
      case "tool_use": {
        const t = ensureTurn();
        if (t.bubble) t.bubble.classList.remove("streaming");
        t.tools[ev.id] = addToolCard(t.wrap, ev); scrollDown(); break;
      }
      case "tool_result": {
        const t = ensureTurn(); fillToolResult(t.tools[ev.tool_use_id], ev); scrollDown(); break;
      }
      case "blocked": notice(`⛔ ${ev.reason}`, "blocked"); break;
      case "compact": notice("📦 context auto-compacted", "compact"); break;
      case "context": updateCtx(ev); break;
      case "title": updateConvTitle(state.convId, ev.title); break;
      case "result": break;
      case "status":
        if (ev.state === "running") setRunning(true);
        else setRunning(false);
        if (ev.state === "stopped") notice("■ stopped", "");
        if (ev.state === "error") {/* error event already shown */}
        break;
      case "error": notice(`⚠️ ${ev.message}`, "blocked"); break;
      case "done":
        if (state.turn && state.turn.bubble) state.turn.bubble.classList.remove("streaming");
        state.turn = null; setRunning(false); loadConvs(); break;
    }
  }

  // ---------- context meter ----------
  function updateCtx(ev) {
    const pct = Math.max(0, Math.min(100, Math.round(ev.percentage || 0)));
    $("ctx-fg").style.strokeDashoffset = String(100 - pct);
    $("ctx-pct").textContent = pct + "%";
    const fg = $("ctx-fg");
    fg.style.stroke = pct > 85 ? "var(--err)" : pct > 65 ? "var(--warn)" : "var(--accent)";
  }

  // ---------- running state ----------
  function setRunning(on) {
    state.running = on;
    $("send-btn").hidden = on; $("stop-btn").hidden = !on;
  }

  // ---------- websocket ----------
  function wsUrl(id) {
    return `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/${id}`;
  }
  function connectWs(id) {
    if (state.ws) { try { state.ws.close(); } catch {} state.ws = null; }
    const ws = new WebSocket(wsUrl(id));
    state.ws = ws;
    ws.onopen = () => { if (window.PocketDebug) PocketDebug.wsEvent("open"); if (state.turn) { /* reconnect: rebuild from server */ state.turn.wrap.remove(); state.turn = null; } };
    ws.onmessage = (e) => { try { handleEvent(JSON.parse(e.data)); } catch (err) { if (window.PocketDebug) PocketDebug.log("ws", "error", "bad event: " + err); } };
    ws.onerror = () => { if (window.PocketDebug) PocketDebug.wsEvent("error"); };
    ws.onclose = (ev) => {
      const abnormal = ev.code !== 1000 && ev.code !== 1001;
      if (window.PocketDebug) PocketDebug.wsEvent(abnormal ? "abnormal" : "close", ev.code);
      if (state.convId === id && !document.hidden) setTimeout(() => { if (state.convId === id) connectWs(id); }, 1500);
    };
  }

  // ---------- conversations ----------
  async function loadConvs() {
    const { conversations } = await api(`/api/conversations?project=${encodeURIComponent(state.project.path)}`);
    state.convs = conversations;
    renderConvList();
  }
  function renderConvList() {
    const ul = $("conv-list"); ul.innerHTML = "";
    state.convs.forEach((c) => {
      const li = elem("li", "conv-item" + (c.id === state.convId ? " active" : ""));
      const badgeHtml = c.source === "a2a"
        ? `<span class="conv-badge">🔗 A2A</span>`
        : "";
      li.innerHTML = `<span class="ct">${esc(c.title || "New chat")}</span>${badgeHtml}<span class="cx">✕</span>`;
      if (c.source === "a2a" && c.caller) {
        li.querySelector(".conv-badge").setAttribute("title", c.caller);
      }
      li.querySelector(".ct").addEventListener("click", () => { openConv(c.id); closeDrawer(); });
      li.querySelector(".cx").addEventListener("click", async (e) => {
        e.stopPropagation();
        await api(`/api/conversations/${c.id}`, { method: "DELETE" });
        if (c.id === state.convId) { state.convId = null; }
        await loadConvs();
        if (!state.convId) newConv();
      });
      ul.appendChild(li);
    });
  }
  function updateConvTitle(id, title) {
    const c = state.convs.find((x) => x.id === id); if (c) { c.title = title; renderConvList(); }
    if (id === state.convId) setMainTitle(title);
  }

  async function openConv(id) {
    state.convId = id; state.turn = null; chat.innerHTML = "";
    const { conversation, messages, active } = await api(`/api/conversations/${id}/messages`);
    setMainTitle(conversation && conversation.title);
    state.model = (conversation && conversation.model) || null;
    setModelChip();
    messages.forEach((m) => {
      if (m.role === "user") userBubble(m.content, (m.meta && m.meta.images) || []);
      else if (m.role === "assistant") renderHistoryAssistant(m);
    });
    renderQuick();
    renderConvList();
    setRunning(active);
    connectWs(id);
    scrollDown(true);
  }

  function renderHistoryAssistant(m) {
    const t = newTurn();
    if (m.content) { t.bubble = elem("div", "bubble", PocketMd.formatMd(m.content)); t.wrap.appendChild(t.bubble); }
    const events = (m.meta && m.meta.events) || [];
    const tools = {};
    events.forEach((ev) => {
      if (ev.type === "tool_use") tools[ev.id] = addToolCard(t.wrap, ev);
      else if (ev.type === "tool_result") fillToolResult(tools[ev.tool_use_id], ev);
      else if (ev.type === "compact") t.wrap.appendChild(elem("div", "notice compact", "📦 context auto-compacted"));
    });
  }

  async function newConv() {
    const { conversation } = await api("/api/conversations", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_path: state.project.path }),
    });
    await loadConvs();
    openConv(conversation.id);
  }

  function renderQuick() {
    const q = $("quick"); q.innerHTML = "";
    const hasMsgs = chat.querySelector(".msg");
    if (hasMsgs) return;
    chat.appendChild(elem("div", "empty",
      `<span class="big">◐</span><div class="empty-h">What are we building?</div>` +
      `<div class="empty-sub">Claude runs autonomously in <b>${esc(state.project.name)}</b>.</div>`));
    QUICK.forEach((text) => {
      const c = elem("button", "chip", esc(text));
      c.addEventListener("click", () => { $("prompt").value = text; send(); });
      q.appendChild(c);
    });
  }

  // ---------- projects ----------
  function fillProjectSelect() {
    const sel = $("proj-select"); sel.innerHTML = "";
    state.projects.forEach((p) => {
      const o = elem("option"); o.value = p.path;
      o.textContent = p.name + (p.branch ? ` (${p.branch})` : "");
      sel.appendChild(o);
    });
    if (state.project) sel.value = state.project.path;
  }
  async function loadProjects() {
    const { projects } = await api("/api/projects");
    state.projects = projects;
    if (!state.project) state.project = projects[0];
    fillProjectSelect();
    $("proj-select").onchange = (e) => switchProject(e.target.value);
    setProjectBar();
  }

  // ---------- folder browser ----------
  async function openFolderBrowser(start) {
    openModal("📁 Open folder", '<div id="fb"></div>');
    await renderBrowser(start);
  }
  async function renderBrowser(path) {
    const data = await api(`/api/browse${path ? `?path=${encodeURIComponent(path)}` : ""}`);
    const fb = $("fb"); if (!fb) return;
    fb.innerHTML = "";
    fb.appendChild(elem("div", "fb-path", esc(data.path)));
    const list = elem("div", "fb-list");
    if (data.parent) {
      const up = elem("div", "fb-row fb-up", "⬆&nbsp;&nbsp; ..");
      up.addEventListener("click", () => renderBrowser(data.parent));
      list.appendChild(up);
    }
    data.dirs.forEach((d) => {
      const row = elem("div", "fb-row",
        `📁 ${esc(d.name)} ${d.is_git ? '<span class="fb-git">git</span>' : ""}`);
      row.addEventListener("click", () => renderBrowser(d.path));
      list.appendChild(row);
    });
    if (!data.dirs.length) list.appendChild(elem("div", "fb-empty", "(no subfolders here)"));
    fb.appendChild(list);
    const use = elem("button", "fb-use", "✓ Use this folder");
    use.addEventListener("click", () => selectFolder(data.path));
    fb.appendChild(use);
  }
  async function selectFolder(path) {
    const r = await api("/api/projects/select", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    });
    state.projects = r.projects;
    state.project = r.projects.find((p) => p.path === r.selected) || state.project;
    fillProjectSelect();
    setProjectBar();
    $("modal-scrim").hidden = true;
    state.convId = null;
    await loadConvs();
    if (state.convs.length) openConv(state.convs[0].id); else newConv();
    toast("Project → " + state.project.name);
  }
  // ---------- files view ----------
  const filesState = { dir: null, file: null, loaded: "", dirty: false };

  function fmtSize(n) {
    if (n == null) return "";
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
    return (n / 1048576).toFixed(1) + " MB";
  }
  function setDirty(d) { filesState.dirty = d; $("files-dirty").hidden = !d; }
  function confirmDiscard() { return !filesState.dirty || confirm("Discard unsaved changes?"); }

  async function openFiles() {
    closeDrawer();
    $("files-view").hidden = false;
    showFileList();
    try {
      await renderFilesDir(state.project ? state.project.path : null);
    } catch (e) {
      toast("Could not open files: " + e.message);
    }
  }
  function closeFiles() { if (confirmDiscard()) { setDirty(false); $("files-view").hidden = true; } }
  function showFileList() {
    $("files-editor").hidden = true;
    $("files-list").hidden = false;
    filesState.file = null;
    // called only after a discard guard or before any file is loaded
    setDirty(false);
  }

  async function renderFilesDir(path) {
    const data = await api(`/api/files/list${path ? `?path=${encodeURIComponent(path)}` : ""}`);
    filesState.dir = data.path;
    $("files-crumb").textContent = data.path;
    const list = $("files-list");
    list.innerHTML = "";
    if (data.parent) {
      const up = elem("div", "files-row files-up", "⬆&nbsp;&nbsp; ..");
      up.addEventListener("click", () => renderFilesDir(data.parent));
      list.appendChild(up);
    }
    data.entries.forEach((e) => {
      const icon = e.is_dir ? "📁" : e.kind === "image" ? "🖼" : e.kind === "binary" ? "▢" : "📄";
      const meta = e.is_dir
        ? (e.is_git ? '<span class="files-git">git</span>' : "")
        : `<span class="files-size">${fmtSize(e.size)}</span>`;
      const row = elem("div", "files-row", `${icon}&nbsp; ${esc(e.name)} ${meta}`);
      row.addEventListener("click", () => (e.is_dir ? renderFilesDir(e.path) : openFile(e.path)));
      list.appendChild(row);
    });
    if (!data.entries.length) list.appendChild(elem("div", "files-empty", "(empty)"));
  }

  async function openFile(path) {
    const data = await api(`/api/files/read?path=${encodeURIComponent(path)}`);
    filesState.file = data.path;
    $("files-list").hidden = true;
    $("files-editor").hidden = false;
    $("files-edpath").textContent = data.path;
    $("files-edsize").textContent = fmtSize(data.size);
    const body = $("files-edbody");
    body.innerHTML = "";
    const url = `/api/files/raw?path=${encodeURIComponent(data.path)}`;
    if (data.editable) {
      const ta = elem("textarea", "files-code");
      ta.value = data.content;
      filesState.loaded = data.content;
      const onChange = () => setDirty(ta.value !== filesState.loaded);
      ta.addEventListener("input", onChange);
      ta.addEventListener("keydown", (ev) => {
        if (ev.key === "Tab") {
          ev.preventDefault();
          const s = ta.selectionStart, en = ta.selectionEnd;
          ta.value = ta.value.slice(0, s) + "\t" + ta.value.slice(en);
          ta.selectionStart = ta.selectionEnd = s + 1;
          onChange();
        }
      });
      body.appendChild(ta);
      $("files-save").hidden = false;
      setDirty(false);
    } else {
      $("files-save").hidden = true;
      if (data.reason === "image") {
        const img = elem("img", "files-img"); img.src = url; img.alt = data.path;
        body.appendChild(img);
      } else {
        const why = data.reason === "too_large"
          ? `Too large to edit (${fmtSize(data.size)}).`
          : "Binary file — not editable.";
        body.appendChild(elem("div", "files-notice", esc(why)));
        const dl = elem("a", "files-dl", "⬇ Download");
        dl.href = url; dl.setAttribute("download", "");
        body.appendChild(dl);
      }
    }
  }

  async function saveFile() {
    const ta = $("files-edbody").querySelector("textarea");
    if (!ta || !filesState.file) return;
    try {
      const r = await api("/api/files/save", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: filesState.file, content: ta.value }),
      });
      filesState.loaded = ta.value;
      setDirty(false);
      $("files-edsize").textContent = fmtSize(r.bytes);
      toast("Saved · .bak written");
    } catch (e) {
      toast("Save failed: " + e.message);
    }
  }

  function setMainTitle(title) {
    const el = $("main-title"); if (!el) return;
    el.innerHTML = `<span class="t">${esc(title || "New chat")}</span>` +
      `<span class="s">${state.project ? esc((state.project.branch ? "⎇ " + state.project.branch + " · " : "") + state.project.name) : ""}</span>`;
  }
  function setProjectBar() {
    $("proj-name").textContent = state.project.name;
    $("proj-branch").textContent = state.project.branch || "";
    setMainTitle((state.convs.find((c) => c.id === state.convId) || {}).title);
  }
  async function switchProject(path) {
    state.project = state.projects.find((p) => p.path === path) || state.project;
    setProjectBar();
    state.convId = null;
    await loadConvs();
    if (state.convs.length) openConv(state.convs[0].id); else newConv();
    closeDrawer();
  }

  // ---------- sending ----------
  async function send() {
    const ta = $("prompt"); const text = ta.value.trim();
    if ((!text && !state.attachments.length) || state.running || !state.convId) return;
    const imgs = state.attachments.slice();
    ta.value = ""; autoGrow();
    const paths = imgs.map((a) => a.path);
    const urls = imgs.map((a) => a.url);
    state.attachments = []; renderAttachments();
    $("quick").innerHTML = ""; const emp = chat.querySelector(".empty"); if (emp) emp.remove();
    userBubble(text, urls);
    state.turn = null; setRunning(true);
    const payload = JSON.stringify({ type: "user", text, images: paths });
    if (state.ws && state.ws.readyState === 1) state.ws.send(payload);
    else { connectWs(state.convId); setTimeout(() => state.ws.send(payload), 400); }
  }

  // ---------- attachments ----------
  function renderAttachments() {
    const row = $("attach-row"); row.innerHTML = "";
    state.attachments.forEach((a, i) => {
      const c = elem("div", "attach-chip", `<img src="${a.url}"/><span class="x">✕</span>`);
      c.querySelector(".x").addEventListener("click", () => { state.attachments.splice(i, 1); renderAttachments(); });
      row.appendChild(c);
    });
  }
  async function uploadFile(file) {
    const fd = new FormData(); fd.append("file", file);
    const res = await api("/api/upload", { method: "POST", body: fd });
    state.attachments.push(res); renderAttachments(); toast("Image attached");
  }

  // ---------- push ----------
  function urlB64ToUint8(b64) {
    const pad = "=".repeat((4 - (b64.length % 4)) % 4);
    const s = (b64 + pad).replace(/-/g, "+").replace(/_/g, "/");
    const raw = atob(s); return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
  }
  async function enablePush() {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) return toast("Push not supported here");
    const reg = await navigator.serviceWorker.ready;
    const perm = await Notification.requestPermission();
    if (perm !== "granted") return toast("Notifications denied");
    const { key } = await api("/api/vapid-public-key");
    const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlB64ToUint8(key) });
    await api("/api/push/subscribe", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subscription: sub.toJSON() }),
    });
    $("push-btn").classList.add("on"); $("push-btn").textContent = "🔔 Notifications on · test";
    $("push-btn").onclick = () => api("/api/push/test", { method: "POST" }).then(() => toast("Test sent"));
    toast("Notifications enabled");
  }

  // ---------- modal ----------
  function openModal(title, html) {
    $("modal-title").textContent = title; $("modal-body").innerHTML = html;
    $("modal-scrim").hidden = false;
  }
  $("modal-close").onclick = () => ($("modal-scrim").hidden = true);
  $("modal-scrim").addEventListener("click", (e) => { if (e.target.id === "modal-scrim") $("modal-scrim").hidden = true; });

  async function showAudit() {
    const { audit } = await api("/api/audit");
    const rows = audit.map((a) => {
      const d = new Date(a.created_at * 1000).toLocaleTimeString();
      const inp = esc((a.tool_input || "").slice(0, 90));
      return `<div class="audit-row"><span class="ad ${a.decision === "deny" ? "deny" : ""}">${a.decision}</span><span>${esc(a.tool_name || "")} · ${inp}<br><small style="color:var(--faint)">${d}${a.reason ? " · " + esc(a.reason) : ""}</small></span></div>`;
    }).join("") || "<i style='color:var(--faint)'>No tool calls yet.</i>";
    openModal("🛡 Audit log", rows);
  }
  async function showDigest() {
    const { digest } = await api(`/api/digest?project=${encodeURIComponent(state.project.path)}`);
    openModal("🗺 Project context (injected)", `<pre>${esc(digest)}</pre>`);
  }
  function showDebugModal() {
    openModal("🐛 Save debug snapshot",
      `<p style="color:var(--muted);margin:0 0 10px">Captures the current screen, logs, transcript and server state into a folder on the box for Claude to inspect.</p>` +
      `<textarea id="dbg-note" placeholder="What looks wrong? (optional)" style="width:100%;min-height:64px;margin-bottom:10px"></textarea>` +
      `<input type="file" id="dbg-shot" accept="image/*" style="margin-bottom:10px"/>` +
      `<button class="fb-use" id="dbg-save">✓ Save snapshot</button>`);
    let shotPath = null;
    $("dbg-shot").addEventListener("change", async (e) => {
      const f = e.target.files[0]; if (!f) return;
      try { const res = await api("/api/upload", { method: "POST", body: (() => { const fd = new FormData(); fd.append("file", f); return fd; })() }); shotPath = res.path; toast("Screenshot attached"); }
      catch { toast("Upload failed"); }
    });
    $("dbg-save").addEventListener("click", async () => {
      const note = $("dbg-note").value.trim();
      let folder = null;
      try { if (window.PocketDebug) folder = await PocketDebug.snapshot({ note, screenshotPath: shotPath }); } catch {}
      $("modal-scrim").hidden = true;
      toast(folder ? "Saved: " + folder : "Snapshot failed");
    });
  }

  // ---------- search ----------
  // Escape HTML first, then wrap case-insensitive matches of `query` in <mark>.
  // Operating on the already-escaped string keeps user content safe; the only
  // raw HTML we ever inject is our own <mark> tags.
  function highlight(text, query) {
    const safe = esc(text);
    if (!query) return safe;
    const needle = query.toLowerCase();
    let out = "", i = 0;
    const lower = safe.toLowerCase();
    while (i < safe.length) {
      const at = lower.indexOf(needle, i);
      if (at < 0) { out += safe.slice(i); break; }
      out += safe.slice(i, at) + "<mark>" + safe.slice(at, at + needle.length) + "</mark>";
      i = at + needle.length;
    }
    return out;
  }

  function relTime(sec) {
    const diff = Date.now() / 1000 - sec;
    if (diff < 60) return "just now";
    if (diff < 3600) return Math.floor(diff / 60) + "m ago";
    if (diff < 86400) return Math.floor(diff / 3600) + "h ago";
    if (diff < 604800) return Math.floor(diff / 86400) + "d ago";
    return new Date(sec * 1000).toLocaleDateString();
  }

  function showSearch() {
    openModal("🔍 Search chats",
      `<input id="search-input" class="search-input" placeholder="Search all conversations…" autocomplete="off">` +
      `<div id="search-results"></div>`);
    const input = $("search-input");
    const results = $("search-results");
    let timer;
    input.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => runSearch(input.value.trim(), results), 200);
    });
    input.focus();
  }

  async function runSearch(query, results) {
    if (!query) { results.innerHTML = ""; return; }
    let data;
    try { data = await api(`/api/search?q=${encodeURIComponent(query)}`); }
    catch { return; }
    const rows = data.results || [];
    if (!rows.length) {
      results.innerHTML = `<div class="sr-none">No matches.</div>`;
      return;
    }
    results.innerHTML = "";
    rows.forEach((r) => {
      const proj = (r.project_path || "").split("/").filter(Boolean).pop() || "";
      const row = elem("div", "search-result",
        `<div class="sr-title">${esc(r.title || "New chat")}</div>` +
        `<div class="sr-snip">${highlight(r.snippet || "", query)}</div>` +
        `<div class="sr-meta">${esc(proj)} · ${esc(relTime(r.created_at))}</div>`);
      row.addEventListener("click", () => {
        openConv(r.conversation_id);
        $("modal-scrim").hidden = true;
        closeDrawer();
      });
      results.appendChild(row);
    });
  }

  // ---------- export ----------
  function exportChat() {
    if (!state.convId) { toast("Open a conversation first"); return; }
    const a = document.createElement("a");
    a.href = `/api/conversations/${state.convId}/export`;
    a.setAttribute("download", "");
    document.body.appendChild(a); a.click(); a.remove();
    toast("Exporting…");
  }

  // ---------- model chip + picker ----------
  function setModelChip() {
    const el = $("model-label"); if (!el) return;
    el.textContent = modelShort(state.model);
    $("model-btn").classList.toggle("on", !!state.model);
  }

  function showModelPicker() {
    if (!state.convId) { toast("Open a chat first"); return; }
    const html = MODELS.map((m) =>
      `<div class="model-opt${(m.id || null) === state.model ? " active" : ""}" data-model="${m.id == null ? "" : m.id}">` +
      `<span class="mo-label">${esc(m.label)}</span>` +
      `<span class="mo-sub">${esc(m.sub)}</span></div>`).join("");
    openModal("🧠 Model for this chat", html);
    $("modal-body").querySelectorAll(".model-opt").forEach((row) => {
      row.addEventListener("click", async () => {
        const raw = row.getAttribute("data-model");
        const id = raw || null;
        const m = MODELS.find((x) => (x.id || null) === id) || MODELS[0];
        try {
          await api(`/api/conversations/${state.convId}/model`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ model: id }),
          });
        } catch { toast("Could not set model"); return; }
        state.model = id;
        setModelChip();
        $("modal-scrim").hidden = true;
        toast("Model → " + m.label);
      });
    });
  }

  // ---------- drawer ----------
  const drawer = $("drawer"), scrim = $("scrim");
  function openDrawer() { drawer.classList.add("open"); scrim.hidden = false; }
  function closeDrawer() { drawer.classList.remove("open"); scrim.hidden = true; }
  $("menu-btn").onclick = openDrawer;
  $("proj-btn").onclick = openDrawer;
  scrim.onclick = closeDrawer;
  $("new-chat").onclick = () => { newConv(); closeDrawer(); };
  $("files-btn").onclick = openFiles;
  $("export-btn").onclick = () => { exportChat(); closeDrawer(); };
  $("files-close").addEventListener("click", closeFiles);
  $("files-edclose").addEventListener("click", () => { if (confirmDiscard()) showFileList(); });
  $("files-save").addEventListener("click", saveFile);
  window.addEventListener("beforeunload", (e) => { if (filesState.dirty) { e.preventDefault(); e.returnValue = ""; } });
  $("browse-btn").onclick = () => { closeDrawer(); openFolderBrowser(); };
  $("search-btn").onclick = () => { showSearch(); closeDrawer(); };
  $("audit-btn").onclick = () => { showAudit(); closeDrawer(); };
  $("digest-btn").onclick = () => { showDigest(); closeDrawer(); };
  $("debug-btn").onclick = () => { showDebugModal(); closeDrawer(); };
  $("push-btn").onclick = enablePush;
  $("model-btn").onclick = showModelPicker;
  $("logout-btn").onclick = async () => { await api("/api/logout", { method: "POST" }); location.href = "/login"; };

  // ---------- composer wiring ----------
  const ta = $("prompt");
  function autoGrow() { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 140) + "px"; }
  ta.addEventListener("input", autoGrow);
  ta.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !matchMedia("(pointer: coarse)").matches) { e.preventDefault(); send(); }
  });
  $("composer").addEventListener("submit", (e) => { e.preventDefault(); send(); });
  $("stop-btn").onclick = () => { if (state.ws && state.ws.readyState === 1) state.ws.send(JSON.stringify({ type: "stop" })); };
  $("attach-btn").onclick = () => $("file-input").click();
  $("file-input").addEventListener("change", (e) => {
    [...e.target.files].forEach(uploadFile); e.target.value = "";
  });

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && state.convId && (!state.ws || state.ws.readyState > 1)) connectWs(state.convId);
  });

  // ---------- boot ----------
  async function boot() {
    if (window.PocketDebug) PocketDebug.init(() => ({
      convId: state.convId,
      project: state.project ? { path: state.project.path, name: state.project.name, branch: state.project.branch } : null,
      running: state.running,
      wsState: state.ws ? state.ws.readyState : null,
      attachments: state.attachments.length,
      turnInProgress: !!state.turn,
    }));
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
    await api("/api/me");
    await loadProjects();
    await loadConvs();
    const params = new URLSearchParams(location.search);
    const want = parseInt(params.get("c") || "", 10);
    if (want && state.convs.find((c) => c.id === want)) openConv(want);
    else if (state.convs.length) openConv(state.convs[0].id);
    else newConv();
  }
  boot().catch((e) => console.error(e));
})();
