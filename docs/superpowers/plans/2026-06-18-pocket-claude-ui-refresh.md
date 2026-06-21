# Pocket Claude UI/UX Refresh — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Re-skin Pocket Claude's web front-end to the warm "Claude Warm" light theme and make the layout fluidly responsive (sidebar + wide column on desktop, drawer + full-bleed on phone), with no change to any backend behavior.

**Architecture:** Pure front-end refresh of `pocket/web/`. The layout reflows by *container width* using CSS container queries on the app root. The markdown renderer is extracted into its own testable file. The only backend touch is one additive `StaticFiles` mount so self-hosted fonts are served. The validated visual reference is `.superpowers/mockups/direction-a-v2.html`.

**Tech Stack:** Vanilla HTML/CSS/JS (no build step, no Node), FastAPI static routes, PWA service worker, self-hosted woff2 fonts (Inter + Fraunces).

## Global Constraints

These apply to **every** task:

- **Preserve every DOM `id` that `app.js` queries.** The new `index.html` MUST still contain all of these ids or the app breaks:
  `chat`, `quick`, `composer`, `prompt`, `send-btn`, `stop-btn`, `attach-btn`, `file-input`, `attach-row`, `menu-btn`, `proj-btn`, `proj-name`, `proj-branch`, `proj-select`, `browse-btn`, `conv-list`, `new-chat`, `audit-btn`, `push-btn`, `digest-btn`, `logout-btn`, `drawer`, `scrim`, `modal-scrim`, `modal`, `modal-title`, `modal-body`, `modal-close`, `ctx-fg`, `ctx-bg`, `ctx-pct`.
  (`toast` and `fb` are created dynamically by JS — do not add them to markup.)
- **Preserve every CSS classname `app.js` generates at runtime.** `styles.css` MUST style all of: `msg`, `msg user`, `msg assistant`, `bubble`, `bubble streaming`, `msg-imgs`, `notice`, `notice blocked`, `notice compact`, `thinking`, `tool`, `tool bash|edit|write|read|grep|glob`, `tool open`, `tool err`, `tool-head`, `tname`, `tsum`, `tchev`, `tool-body`, `label`, `diff-add`, `diff-del`, `empty`, `big`, `chip`, `conv-item`, `conv-item active`, `ct`, `cx`, `attach-chip`, `x`, `fb-path`, `fb-list`, `fb-row`, `fb-up`, `fb-git`, `fb-empty`, `fb-use`, `audit-row`, `ad`, `ad deny`, `toast`.
- **No change to the WebSocket/API contract**, event types, or `state` shape in `app.js`. Only rendering/markup/styling and the additive helpers described here change.
- **The context ring is driven by JS:** `updateCtx` sets `#ctx-fg`'s `strokeDashoffset` (0–100) and its `stroke` to `var(--accent)`, `var(--warn)`, or `var(--err)`. The warm palette therefore MUST define `--warn` and `--err`, and `#ctx-fg` MUST use `stroke-dasharray:100 100; stroke-dashoffset:100`.
- **Light theme only. No dark mode.**
- **Fonts are self-hosted; no runtime external requests.**
- **Deploy = restart the user service:** `systemctl --user restart claude-pocket.service` (no auto-reload). The service worker is network-first, so a normal reload picks up new CSS/JS once the cache version is bumped.
- **Local visual preview** of static files uses a Python server on the Tailscale interface (the real data-backed app must be previewed via the live service on `:8443`):
  `python3 -m http.server 7691 --bind 100.88.31.72 --directory /home/ibrahim/projects/remote-claude/pocket/web`
  then open `http://claude-box.your-tailnet.ts.net:7691/<file>` on phone/PC (network commands need `dangerouslyDisableSandbox: true`).
- This repo is **not** a git repository, so there are no commit steps. Each task ends with a verification checkpoint instead.

---

## File Structure

| File | Responsibility | Action |
|---|---|---|
| `pocket/web/fonts/*.woff2` | Self-hosted Inter + Fraunces | **Create** |
| `pocket/server/app.py` | Add `/fonts` static mount (only backend change) | Modify (~line 97) |
| `pocket/web/md.js` | Markdown→safe-HTML renderer (`window.PocketMd.formatMd`) | **Create** |
| `pocket/web/__mdtest.html` | Browser test harness for `md.js` (dev-only; not served by prod) | **Create** |
| `pocket/web/index.html` | Responsive app shell markup (all ids preserved) | Rewrite |
| `pocket/web/styles.css` | Warm theme + fluid layout + all component/dynamic styles | Rewrite |
| `pocket/web/app.js` | Use `PocketMd.formatMd`; wire `#main-title`; code-copy delegation; empty-state copy | Modify |
| `pocket/web/login.html` | Warm restyle | Rewrite |
| `pocket/web/manifest.webmanifest` | Warm colors; orientation `any` | Modify |
| `pocket/web/sw.js` | Cache bump → `pocket-v4`; precache fonts + `md.js` | Modify |

---

## Task 1: Self-host fonts + serve them

**Files:**
- Create: `pocket/web/fonts/inter-400.woff2`, `inter-500.woff2`, `inter-600.woff2`, `inter-700.woff2`, `fraunces-500.woff2`, `fraunces-600.woff2`
- Modify: `pocket/server/app.py` (after the `/icons` mount, ~line 98)

**Interfaces:**
- Produces: font files reachable at `/fonts/<name>.woff2`; the CSS `@font-face` rules in Task 4 consume these exact paths.

- [ ] **Step 1: Download the woff2 files** (network — set `dangerouslyDisableSandbox: true`)

```bash
cd /home/ibrahim/projects/remote-claude/pocket/web && mkdir -p fonts && cd fonts
base=https://cdn.jsdelivr.net/fontsource/fonts
curl -fsSL "$base/inter@latest/latin-400-normal.woff2"   -o inter-400.woff2
curl -fsSL "$base/inter@latest/latin-500-normal.woff2"   -o inter-500.woff2
curl -fsSL "$base/inter@latest/latin-600-normal.woff2"   -o inter-600.woff2
curl -fsSL "$base/inter@latest/latin-700-normal.woff2"   -o inter-700.woff2
curl -fsSL "$base/fraunces@latest/latin-500-normal.woff2" -o fraunces-500.woff2
curl -fsSL "$base/fraunces@latest/latin-600-normal.woff2" -o fraunces-600.woff2
```

- [ ] **Step 2: Verify all six files downloaded and are real woff2**

Run: `cd /home/ibrahim/projects/remote-claude/pocket/web/fonts && ls -l *.woff2 && file *.woff2`
Expected: 6 files, each non-trivial size (10KB–200KB), `file` reports "Web Open Font Format (Version 2)". If any is tiny/HTML, the URL failed — fix before continuing.

- [ ] **Step 3: Add the `/fonts` static mount to `app.py`**

In `pocket/server/app.py`, immediately after the existing icons mount block:

```python
if (WEB / "icons").exists():
    app.mount("/icons", StaticFiles(directory=WEB / "icons"), name="icons")

if (WEB / "fonts").exists():
    app.mount("/fonts", StaticFiles(directory=WEB / "fonts"), name="fonts")
```

- [ ] **Step 4: Restart the service and verify a font is served**

Run (network — `dangerouslyDisableSandbox: true`):
```bash
systemctl --user restart claude-pocket.service && sleep 1
curl -s -o /dev/null -w "%{http_code} %{content_type}\n" http://127.0.0.1:7682/fonts/inter-400.woff2
```
Expected: `200 font/woff2` (or `200 application/octet-stream`). A `404` means the mount didn't take — recheck Step 3.

---

## Task 2: Extract + upgrade the markdown renderer

**Files:**
- Create: `pocket/web/md.js`
- Create: `pocket/web/__mdtest.html`
- Modify: `pocket/web/app.js` (remove inline `formatMd`; call `PocketMd.formatMd`; add code-copy delegation)
- Modify: `pocket/web/index.html` — covered in Task 3 (load `md.js` before `app.js`)

**Interfaces:**
- Produces: `window.PocketMd.formatMd(raw: string): string` — escape-safe HTML. Emits: `<h1..h3>`, `<ul>/<ol>/<li>`, `<blockquote>`, `<p>`, `<strong>`, `<em>`, inline `<code>`, sanitized `<a target="_blank" rel="noopener">`, and fenced code as
  `<div class="code"><div class="code-bar"><span class="code-lang">LANG</span><button class="code-copy" type="button">Copy</button></div><pre>…</pre></div>`.
- Consumes: nothing.

- [ ] **Step 1: Write the test harness (failing — `md.js` doesn't exist yet)**

Create `pocket/web/__mdtest.html`:

```html
<!DOCTYPE html><html><head><meta charset="utf-8"><title>md.js tests</title>
<style>body{font:14px monospace;padding:16px}.p{color:#0a0}.f{color:#c00}</style></head>
<body><h1 id="sum"></h1><div id="out"></div>
<script src="/md.js"></script>
<script>
  const F = window.PocketMd.formatMd;
  const cases = [
    ["escapes html", "<script>x", s => s.includes("&lt;script&gt;") && !s.includes("<script>x")],
    ["bold", "a **b** c", s => s.includes("<strong>b</strong>")],
    ["italic", "a *b* c", s => s.includes("<em>b</em>")],
    ["inline code", "use `npm i`", s => s.includes("<code>npm i</code>")],
    ["h2", "## Title", s => /<h2>Title<\/h2>/.test(s)],
    ["ul", "- one\n- two", s => s.includes("<ul>") && (s.match(/<li>/g)||[]).length===2],
    ["ol", "1. a\n2. b", s => s.includes("<ol>")],
    ["link", "[x](https://e.com)", s => s.includes('href="https://e.com"') && s.includes('target="_blank"')],
    ["link js scheme blocked", "[x](javascript:alert(1))", s => !s.toLowerCase().includes("javascript:")],
    ["fenced code + copy btn", "```js\nlet a=1\n```", s => s.includes('class="code-copy"') && s.includes("let a=1")],
    ["fenced code escapes", "```\n<b>\n```", s => s.includes("&lt;b&gt;")],
  ];
  let pass=0; const out=document.getElementById("out");
  for (const [name,input,check] of cases){
    let ok=false, res=""; try{res=F(input); ok=check(res);}catch(e){res=String(e);}
    if(ok)pass++;
    out.innerHTML += `<div class="${ok?'p':'f'}">${ok?'PASS':'FAIL'} — ${name}</div>`;
    if(!ok) out.innerHTML += `<pre>${res.replace(/</g,'&lt;')}</pre>`;
  }
  const sum=document.getElementById("sum");
  sum.textContent = `${pass}/${cases.length} PASS`;
  sum.className = pass===cases.length ? "p":"f";
</script></body></html>
```

- [ ] **Step 2: Run it to confirm it fails**

Serve and open (network — `dangerouslyDisableSandbox: true`):
```bash
python3 -m http.server 7691 --bind 100.88.31.72 --directory /home/ibrahim/projects/remote-claude/pocket/web
```
Open `http://claude-box.your-tailnet.ts.net:7691/__mdtest.html`.
Expected: page errors / "0/11 PASS" (because `/md.js` 404s). **Human checkpoint: confirm it is NOT all-pass yet.**

- [ ] **Step 3: Implement `md.js`**

Create `pocket/web/md.js`:

```javascript
/* Pocket Claude — markdown → safe HTML. Exposes window.PocketMd.formatMd */
(() => {
  "use strict";
  const esc = (s) => s.replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const safeHref = (url) => {
    const u = url.trim();
    if (/^(https?:|mailto:|\/|#|\.)/i.test(u)) return u;
    return "#";
  };

  // inline: operates on already-escaped text
  function inline(t) {
    return t
      .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g,
        (_, txt, url) => `<a href="${esc(safeHref(url))}" target="_blank" rel="noopener">${txt}</a>`)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
  }

  // block parser for a non-code segment (already escaped)
  function blocks(text) {
    const lines = text.split("\n");
    let html = "", i = 0;
    const flushList = (tag, items) =>
      `<${tag}>${items.map((x) => `<li>${inline(x)}</li>`).join("")}</${tag}>`;
    while (i < lines.length) {
      const line = lines[i];
      let m;
      if ((m = line.match(/^(#{1,6})\s+(.*)$/))) {
        const lvl = Math.min(m[1].length, 3);
        html += `<h${lvl}>${inline(m[2])}</h${lvl}>`; i++; continue;
      }
      if (/^\s*>\s?/.test(line)) {
        const buf = [];
        while (i < lines.length && /^\s*>\s?/.test(lines[i])) { buf.push(lines[i].replace(/^\s*>\s?/, "")); i++; }
        html += `<blockquote>${inline(buf.join("<br>"))}</blockquote>`; continue;
      }
      if (/^\s*[-*+]\s+/.test(line)) {
        const buf = [];
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) { buf.push(lines[i].replace(/^\s*[-*+]\s+/, "")); i++; }
        html += flushList("ul", buf); continue;
      }
      if (/^\s*\d+\.\s+/.test(line)) {
        const buf = [];
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) { buf.push(lines[i].replace(/^\s*\d+\.\s+/, "")); i++; }
        html += flushList("ol", buf); continue;
      }
      if (line.trim() === "") { html += "\n"; i++; continue; }
      // paragraph: gather consecutive plain lines
      const buf = [];
      while (i < lines.length && lines[i].trim() !== "" &&
             !/^(#{1,6}\s|\s*[-*+]\s|\s*\d+\.\s|\s*>\s?)/.test(lines[i])) { buf.push(lines[i]); i++; }
      html += `<p>${inline(buf.join("<br>"))}</p>`;
    }
    return html;
  }

  function formatMd(raw) {
    const parts = String(raw).split(/```/);
    let out = "";
    parts.forEach((p, idx) => {
      if (idx % 2 === 1) {
        const nl = p.indexOf("\n");
        const lang = nl >= 0 ? p.slice(0, nl).trim() : "";
        const body = nl >= 0 ? p.slice(nl + 1) : p;
        out += `<div class="code"><div class="code-bar"><span class="code-lang">${esc(lang)}</span>` +
               `<button class="code-copy" type="button">Copy</button></div>` +
               `<pre>${esc(body.replace(/\n$/, ""))}</pre></div>`;
      } else {
        out += blocks(esc(p));
      }
    });
    return out;
  }

  window.PocketMd = { formatMd };
})();
```

- [ ] **Step 4: Re-run the harness — confirm all pass**

Reload `http://claude-box.your-tailnet.ts.net:7691/__mdtest.html`.
Expected: **"11/11 PASS"** in green. **Human checkpoint required.** If any fail, fix `md.js` and reload.

- [ ] **Step 5: Rewire `app.js` to use `PocketMd.formatMd`**

In `pocket/web/app.js`, **delete** the inline `formatMd` function (lines ~28–45) and replace the three call sites:
- `b.innerHTML = formatMd(t.raw);` → `b.innerHTML = PocketMd.formatMd(t.raw);`
- `t.bubble = elem("div", "bubble", formatMd(m.content));` → `... PocketMd.formatMd(m.content));`

(There are two `formatMd(` references remaining after deleting the definition; both become `PocketMd.formatMd(`.)

- [ ] **Step 6: Add the code-copy click delegation in `app.js`**

In `app.js`, just after `const chat = $("chat");` (~line 61), add:

```javascript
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
```

- [ ] **Step 7: Verify (deferred to Task 7 integration)**

`app.js` now depends on `md.js` being loaded first — that `<script>` order is set in Task 3. No standalone run here; the renderer itself is proven by Step 4. Mark done once Steps 1–6 are complete.

---

## Task 3: New responsive `index.html` shell

**Files:**
- Rewrite: `pocket/web/index.html`

**Interfaces:**
- Consumes: `md.js` (loaded before `app.js`), `styles.css` (Task 4), `app.js`.
- Produces: a `#main-title` element (new) that `app.js` will populate in Task 5; an `#app` container with `.shell` wrapping `aside#drawer`, `#scrim`, and `.main`.

- [ ] **Step 1: Replace `index.html` with the new shell**

Write `pocket/web/index.html` exactly:

```html
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, viewport-fit=cover" />
<meta name="theme-color" content="#F4EFE7" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-status-bar-style" content="default" />
<meta name="apple-mobile-web-app-title" content="Pocket Claude" />
<title>Pocket Claude</title>
<link rel="manifest" href="/manifest.webmanifest" />
<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png" />
<link rel="stylesheet" href="/styles.css" />
</head>
<body>
<div id="app">
  <div class="shell">
    <!-- sidebar / drawer (same element on both layouts) -->
    <div class="scrim" id="scrim" hidden></div>
    <aside class="drawer" id="drawer">
      <div class="drawer-head"><span class="brand"><span class="brand-mark">◐</span> Pocket Claude</span></div>
      <button class="new-chat" id="new-chat">＋ New chat</button>
      <div class="drawer-section">
        <div class="drawer-label">Project</div>
        <select id="proj-select" class="select"></select>
        <button class="row-btn" id="browse-btn">📁 Open another folder…</button>
      </div>
      <div class="drawer-section grow">
        <div class="drawer-label">Conversations</div>
        <ul class="conv-list" id="conv-list"></ul>
      </div>
      <div class="drawer-section drawer-foot">
        <button class="row-btn" id="audit-btn">🛡 Audit log</button>
        <button class="row-btn" id="push-btn">🔔 Enable notifications</button>
        <button class="row-btn" id="digest-btn">🗺 View project context</button>
        <button class="row-btn danger" id="logout-btn">⎋ Sign out</button>
      </div>
    </aside>

    <!-- main column -->
    <div class="main">
      <header class="topbar">
        <button class="icon-btn only-mobile" id="menu-btn" aria-label="Menu">☰</button>
        <button class="proj-pill only-mobile" id="proj-btn">
          <span class="proj-name" id="proj-name">…</span>
          <span class="proj-branch" id="proj-branch"></span>
        </button>
        <div class="main-title only-desktop" id="main-title"></div>
        <div class="ctx-meter" id="ctx-meter" title="Context window usage">
          <svg viewBox="0 0 36 36" class="ctx-ring"><circle class="ctx-bg" id="ctx-bg" cx="18" cy="18" r="15.9"/>
            <circle class="ctx-fg" id="ctx-fg" cx="18" cy="18" r="15.9"/></svg>
          <span class="ctx-pct" id="ctx-pct">–</span>
        </div>
      </header>

      <main class="chat" id="chat"></main>
      <div class="quick" id="quick"></div>

      <form class="composer" id="composer">
        <div class="attach-row" id="attach-row"></div>
        <div class="composer-main">
          <button type="button" class="icon-btn" id="attach-btn" aria-label="Attach image">📎</button>
          <input type="file" id="file-input" accept="image/*" hidden />
          <textarea id="prompt" rows="1" placeholder="Message Claude…" enterkeyhint="send"></textarea>
          <button type="submit" class="send-btn" id="send-btn" aria-label="Send">➤</button>
          <button type="button" class="stop-btn" id="stop-btn" aria-label="Stop" hidden>■</button>
        </div>
      </form>
    </div>
  </div>

  <!-- modal (audit / digest / folder browser) -->
  <div class="modal-scrim" id="modal-scrim" hidden>
    <div class="modal" id="modal">
      <div class="modal-head"><span id="modal-title">…</span>
        <button class="icon-btn" id="modal-close">✕</button></div>
      <div class="modal-body" id="modal-body"></div>
    </div>
  </div>
</div>
<script src="/md.js"></script>
<script src="/app.js"></script>
</body>
</html>
```

- [ ] **Step 2: Verify every required id is present**

Run:
```bash
cd /home/ibrahim/projects/remote-claude/pocket/web
for id in chat quick composer prompt send-btn stop-btn attach-btn file-input attach-row \
  menu-btn proj-btn proj-name proj-branch proj-select browse-btn conv-list new-chat \
  audit-btn push-btn digest-btn logout-btn drawer scrim modal-scrim modal modal-title \
  modal-body modal-close ctx-fg ctx-bg ctx-pct main-title; do
  grep -q "id=\"$id\"" index.html || echo "MISSING: $id"; done; echo "id check done"
```
Expected: only `id check done` prints (no `MISSING:` lines). Also confirm `md.js` loads before `app.js` in the file.

---

## Task 4: New `styles.css` — warm theme + fluid layout + all components

**Files:**
- Rewrite: `pocket/web/styles.css`

**Interfaces:**
- Consumes: `/fonts/*.woff2` (Task 1), the markup ids/classes from Task 3, and every runtime classname listed in Global Constraints.
- Produces: the full visual system.

> **Source of truth for the base theme + layout:** port the `<style>` block from `.superpowers/mockups/direction-a-v2.html` (the approved mockup) — the `:root` tokens, `@container (min-width:860px)` layout, sidebar/topbar/chat/bubble/tool/composer rules. Then adapt selectors to the real markup and append the additional rules below. The sections below are the **complete, authoritative** spec for everything NOT already in the mockup.

- [ ] **Step 1: Write the token + font + base header of `styles.css`**

Start `styles.css` with:

```css
/* fonts (self-hosted, no external requests) */
@font-face{font-family:"Inter";src:url("/fonts/inter-400.woff2") format("woff2");font-weight:400;font-display:swap}
@font-face{font-family:"Inter";src:url("/fonts/inter-500.woff2") format("woff2");font-weight:500;font-display:swap}
@font-face{font-family:"Inter";src:url("/fonts/inter-600.woff2") format("woff2");font-weight:600;font-display:swap}
@font-face{font-family:"Inter";src:url("/fonts/inter-700.woff2") format("woff2");font-weight:700;font-display:swap}
@font-face{font-family:"Fraunces";src:url("/fonts/fraunces-500.woff2") format("woff2");font-weight:500;font-display:swap}
@font-face{font-family:"Fraunces";src:url("/fonts/fraunces-600.woff2") format("woff2");font-weight:600;font-display:swap}

:root{
  --bg:#F4EFE7; --surface:#FFFFFF; --surface2:#FBF7F1;
  --text:#26211B; --muted:#7C7264; --faint:#A89C8B; --line:#E8DECE; --line2:#DCCFBB;
  --accent:#D97757; --accent-deep:#C25E3F; --accent-ink:#FFFFFF;
  --warn:#C2873F; --err:#C2503F;
  --user-bg:#D97757; --user-text:#FFF7F2;
  --asst-bg:#FFFFFF; --asst-line:#EBE2D4;
  --tool-bg:#FBF6EF;
  --serif:"Fraunces",Georgia,"Times New Roman",serif;
  --sans:"Inter",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,system-ui,sans-serif;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace;
  --bubble-r:20px;
  --shadow:0 1px 2px rgba(80,60,40,.06),0 6px 18px rgba(120,90,50,.05);
  --shadow-lg:0 24px 60px rgba(120,90,50,.18);
  --safe-b:env(safe-area-inset-bottom,0px); --safe-t:env(safe-area-inset-top,0px);
}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;height:100%}
body{background:radial-gradient(120% 55% at 95% -8%,#F9E9DE 0%,transparent 52%),var(--bg);
  color:var(--text);font-family:var(--sans);-webkit-font-smoothing:antialiased;overscroll-behavior-y:none}
button{font-family:inherit;color:inherit;cursor:pointer}
.icon-btn{background:transparent;border:0;font-size:19px;line-height:1;padding:8px;border-radius:10px;color:var(--text);opacity:.8}
.icon-btn:active{background:var(--surface2)}
.brand{font-family:var(--serif);font-weight:600;font-size:19px;display:flex;align-items:center;gap:9px}
.brand-mark{color:var(--accent)}
```

- [ ] **Step 2: Add the app shell + fluid layout (container queries)**

Append:

```css
#app{height:100dvh;container-type:inline-size;overflow:hidden}
.shell{height:100%;position:relative;display:block}

/* drawer (mobile default: off-canvas) */
.scrim{position:absolute;inset:0;background:rgba(40,33,27,.42);z-index:20}
.scrim[hidden]{display:none}
.drawer{position:absolute;top:0;left:0;bottom:0;width:86%;max-width:320px;z-index:30;
  background:var(--surface2);border-right:1px solid var(--line);transform:translateX(-105%);
  transition:transform .25s ease;display:flex;flex-direction:column;
  padding:calc(var(--safe-t) + 16px) 14px calc(var(--safe-b) + 14px)}
.drawer.open{transform:none}
.drawer-head{margin:2px 4px 16px}
.new-chat{background:var(--accent);color:var(--accent-ink);border:0;border-radius:12px;padding:12px;
  font-weight:700;font-size:14.5px;width:100%;box-shadow:0 4px 14px rgba(217,119,87,.32)}
.drawer-section{margin-bottom:16px}
.drawer-section.grow{flex:1;min-height:0;overflow-y:auto}
.drawer-section.drawer-foot{border-top:1px solid var(--line);padding-top:8px}
.drawer-label{font-size:10.5px;text-transform:uppercase;letter-spacing:.6px;color:var(--faint);margin:6px 4px 8px;font-weight:700}
.select{width:100%;background:var(--surface);border:1px solid var(--line);border-radius:10px;color:var(--text);padding:10px 12px;font-size:13.5px}
.row-btn{display:block;width:100%;text-align:left;background:transparent;border:0;color:var(--muted);padding:10px;font-size:13.5px;border-radius:9px}
.row-btn:active,.row-btn:hover{background:var(--surface);color:var(--text)}
.row-btn.danger{color:var(--err)}
.row-btn.on{color:var(--accent-deep)}

/* main column */
.main{height:100%;display:flex;flex-direction:column;min-width:0}
.topbar{display:flex;align-items:center;gap:10px;padding:calc(var(--safe-t) + 10px) 14px 10px;
  border-bottom:1px solid var(--line);background:rgba(244,239,231,.8);backdrop-filter:blur(12px);position:sticky;top:0;z-index:5}
.only-desktop{display:none}
.proj-pill{flex:1;min-width:0;display:flex;flex-direction:column;align-items:flex-start;gap:1px;
  background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:6px 12px;text-align:left;box-shadow:var(--shadow)}
.proj-name{font-weight:650;font-size:14px;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.proj-branch{font-size:11px;color:var(--accent-deep);font-weight:600}.proj-branch:empty{display:none}
.main-title{flex:1;min-width:0}
.main-title .t{font-family:var(--serif);font-size:16px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.main-title .s{font-size:12px;color:var(--accent-deep);font-weight:600}

/* context ring (driven by app.js: strokeDashoffset 0..100 + stroke var) */
.ctx-meter{position:relative;width:38px;height:38px;display:grid;place-items:center;flex:0 0 auto}
.ctx-ring{width:38px;height:38px;transform:rotate(-90deg)}
.ctx-bg{fill:none;stroke:var(--line);stroke-width:3.2}
.ctx-fg{fill:none;stroke:var(--accent);stroke-width:3.2;stroke-linecap:round;
  stroke-dasharray:100 100;stroke-dashoffset:100;transition:stroke-dashoffset .5s ease,stroke .3s}
.ctx-pct{position:absolute;font-size:9.5px;font-weight:700;color:var(--muted)}

/* DESKTOP — driven by the app's own width */
@container (min-width:860px){
  .shell{display:flex}
  .scrim{display:none}
  .drawer{position:static;transform:none;width:288px;max-width:none}
  .main{flex:1}
  .only-mobile{display:none}
  .only-desktop{display:flex;flex-direction:column}
  .topbar{padding:15px 28px}
  .chat{padding:32px 28px}
  .chat .msg{align-self:initial}
  .chat-col,.quick,.composer{max-width:64rem;margin-inline:auto}
  .composer{width:100%}
}
```

> Note: messages currently align via `.msg.user{align-self:flex-end}`. On desktop the centered column is achieved by capping `.chat`'s inner content. To center the column, the simplest robust approach is to keep messages full-flow and cap `.chat` padding with `margin-inline:auto` on a max-width. Because messages are appended directly to `#chat`, set on desktop: `.chat{display:flex;flex-direction:column}` and wrap is not needed — instead cap width by giving `#chat` a max-width and centering: replace the `.chat-col` rule above with `@container (min-width:860px){ .chat{align-items:stretch} .chat>*{max-width:64rem;width:100%;margin-inline:auto} }`. Use this `.chat>*` form (no markup change needed).

- [ ] **Step 2b: Apply the desktop column-centering fix**

Replace the `.chat-col,.quick,.composer{…}` line inside the `@container` block with:

```css
  .chat>*{max-width:64rem;width:100%;margin-inline:auto}
  .quick{max-width:64rem;margin-inline:auto;padding-left:0;padding-right:0}
  .composer{max-width:64rem;margin-inline:auto}
```

- [ ] **Step 3: Add chat, message, thinking, tool, notice, quick, composer styles**

Append (these style both authored markup and the runtime classnames from `app.js`):

```css
.chat{flex:1;overflow-y:auto;padding:18px 14px 8px;display:flex;flex-direction:column;gap:15px;-webkit-overflow-scrolling:touch}
.msg{max-width:84%;display:flex;flex-direction:column;gap:6px;animation:rise .35s ease both}
@keyframes rise{from{opacity:0;transform:translateY(7px)}to{opacity:1;transform:none}}
.msg.user{align-self:flex-end;align-items:flex-end}
.msg.assistant{align-self:flex-start;align-items:stretch;max-width:94%}
.bubble{padding:11px 15px;border-radius:var(--bubble-r);font-size:15.5px;line-height:1.55;word-break:break-word;box-shadow:var(--shadow)}
.user .bubble{background:var(--user-bg);color:var(--user-text);border:1px solid var(--user-bg);border-bottom-right-radius:7px;white-space:pre-wrap}
.assistant .bubble{background:var(--asst-bg);color:var(--text);border:1px solid var(--asst-line);border-bottom-left-radius:7px}
.bubble.streaming::after{content:'▍';color:var(--accent);animation:blink 1s steps(2) infinite}
@keyframes blink{50%{opacity:0}}
.bubble strong{font-weight:700}.bubble em{font-style:italic}
.bubble h1,.bubble h2,.bubble h3{font-family:var(--serif);font-weight:600;margin:10px 0 6px;line-height:1.25}
.bubble h1{font-size:20px}.bubble h2{font-size:18px}.bubble h3{font-size:16px}
.bubble p{margin:6px 0}.bubble p:first-child{margin-top:0}.bubble p:last-child{margin-bottom:0}
.bubble ul,.bubble ol{margin:6px 0;padding-left:20px}.bubble li{margin:3px 0}
.bubble blockquote{margin:8px 0;padding:2px 12px;border-left:3px solid var(--line2);color:var(--muted)}
.bubble a{color:var(--accent-deep);text-decoration:underline}
.bubble code{font-family:var(--mono);font-size:13px;background:rgba(217,119,87,.14);color:var(--accent-deep);padding:1px 6px;border-radius:6px}
.code{margin:8px 0;border:1px solid var(--line);border-radius:10px;overflow:hidden;background:var(--surface2)}
.code-bar{display:flex;align-items:center;justify-content:space-between;padding:5px 10px;border-bottom:1px solid var(--line);font-family:var(--mono);font-size:11px;color:var(--faint)}
.code-copy{border:1px solid var(--line);background:var(--surface);color:var(--muted);border-radius:7px;padding:3px 10px;font-size:11px}
.code-copy:active{background:var(--surface2)}
.code pre{margin:0;padding:11px;white-space:pre-wrap;word-break:break-word;font-family:var(--mono);font-size:12.5px;color:var(--text);max-height:360px;overflow:auto}
.msg-imgs{display:flex;gap:6px;flex-wrap:wrap}
.msg-imgs img{max-width:130px;max-height:130px;border-radius:12px;border:1px solid var(--line2)}

.thinking{font-family:var(--mono);font-size:12px;color:var(--faint);font-style:italic;border-left:2px solid var(--line2);padding-left:8px;white-space:pre-wrap}

/* tool cards */
.tool{border:1px solid var(--line);border-left:3px solid #B5754F;border-radius:12px;background:var(--tool-bg);overflow:hidden;font-family:var(--mono);font-size:12.5px;box-shadow:var(--shadow)}
.tool.bash{border-left-color:#B5754F}
.tool.edit,.tool.write{border-left-color:var(--warn)}
.tool.read,.tool.grep,.tool.glob{border-left-color:#7C9A6E}
.tool.err{border-left-color:var(--err)}
.tool-head{display:flex;align-items:center;gap:9px;padding:10px 12px;user-select:none;cursor:pointer}
.tool-head .tname{color:var(--accent-deep);font-weight:700}
.tool-head .tsum{color:var(--muted);flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tool-head .tchev{color:var(--faint);transition:transform .18s}
.tool.open .tchev{transform:rotate(90deg)}
.tool-body{display:none;padding:0 12px 11px;border-top:1px solid var(--line)}
.tool.open .tool-body{display:block}
.tool-body pre{margin:8px 0 0;white-space:pre-wrap;word-break:break-word;color:var(--text);max-height:340px;overflow:auto;font-size:12px}
.tool-body .label{color:var(--faint);margin-top:8px;font-size:10.5px;text-transform:uppercase;letter-spacing:.5px}
.diff-add{color:#5C8A3A}.diff-del{color:#C2503F}

/* notices */
.notice{align-self:center;font-size:11px;color:var(--muted);background:var(--surface);border:1px solid var(--line);border-radius:20px;padding:4px 13px;box-shadow:var(--shadow)}
.notice.blocked{color:var(--err);border-color:#E8C7BD;background:#FBEDE9}
.notice.compact{color:var(--accent-deep)}

/* quick chips */
.quick{display:flex;gap:8px;overflow-x:auto;padding:2px 14px 8px;scrollbar-width:none}
.quick::-webkit-scrollbar{display:none}
.quick:empty{display:none}
.chip{white-space:nowrap;background:var(--surface);border:1px solid var(--line);border-radius:20px;padding:8px 14px;font-size:13px;color:var(--text);box-shadow:var(--shadow)}
.chip:active{background:var(--surface2)}

/* empty state */
.empty{margin:auto;text-align:center;color:var(--muted);font-size:14px;padding:30px;line-height:1.6}
.empty .big{font-size:40px;color:var(--accent);display:block;margin-bottom:12px}
.empty .empty-h{font-family:var(--serif);font-weight:600;font-size:24px;color:var(--text);margin-bottom:6px}
.empty .empty-sub{color:var(--muted)}

/* composer */
.composer{border-top:1px solid var(--line);background:rgba(244,239,231,.9);backdrop-filter:blur(12px);
  padding:9px 12px calc(var(--safe-b) + 10px)}
.attach-row{display:flex;gap:6px;flex-wrap:wrap}.attach-row:empty{display:none}
.attach-chip{position:relative;width:54px;height:54px;border-radius:12px;overflow:hidden;border:1px solid var(--line2);margin-bottom:6px}
.attach-chip img{width:100%;height:100%;object-fit:cover}
.attach-chip .x{position:absolute;top:0;right:0;background:rgba(0,0,0,.55);color:#fff;font-size:12px;width:18px;height:18px;display:grid;place-items:center;border-bottom-left-radius:8px}
.composer-main{display:flex;align-items:center;gap:8px;background:var(--surface);border:1px solid var(--line);border-radius:24px;padding:4px 6px 4px 6px;box-shadow:var(--shadow)}
#prompt{flex:1;resize:none;background:transparent;border:0;color:var(--text);padding:9px 6px;font-size:16px;line-height:1.4;max-height:140px;outline:none;font-family:inherit}
.send-btn,.stop-btn{width:42px;height:42px;border-radius:50%;border:0;font-size:17px;flex:0 0 auto;display:grid;place-items:center}
.send-btn{background:var(--accent);color:var(--accent-ink);box-shadow:0 4px 14px rgba(217,119,87,.4);transition:transform .12s}
.send-btn:active{transform:scale(.9)}.send-btn:disabled{opacity:.4}
.stop-btn{background:var(--err);color:#fff;animation:pulse 1.4s infinite}
@keyframes pulse{0%,100%{box-shadow:0 0 0 0 rgba(194,80,63,.5)}50%{box-shadow:0 0 0 7px rgba(194,80,63,0)}}
```

- [ ] **Step 4: Add modal, folder browser, audit, toast styles**

Append:

```css
.modal-scrim{position:fixed;inset:0;background:rgba(40,33,27,.45);z-index:40;display:grid;place-items:center;padding:18px}
.modal-scrim[hidden]{display:none}
.modal{width:100%;max-width:600px;max-height:82dvh;background:var(--surface);border:1px solid var(--line);border-radius:18px;display:flex;flex-direction:column;overflow:hidden;box-shadow:var(--shadow-lg)}
.modal-head{display:flex;align-items:center;justify-content:space-between;padding:14px 16px;border-bottom:1px solid var(--line);font-weight:650}
.modal-body{padding:14px 16px;overflow:auto;font-size:13px}
.modal-body pre{white-space:pre-wrap;word-break:break-word;font-family:var(--mono);color:var(--text);margin:0}
.audit-row{display:grid;grid-template-columns:auto 1fr;gap:8px;padding:7px 0;border-bottom:1px solid var(--line);font-family:var(--mono);font-size:12px}
.audit-row .ad{color:#5C8A3A}.audit-row .ad.deny{color:var(--err)}
.fb-path{font-family:var(--mono);font-size:12px;color:var(--accent-deep);word-break:break-all;margin-bottom:10px}
.fb-list{max-height:48vh;overflow:auto;border:1px solid var(--line);border-radius:10px;background:var(--surface2)}
.fb-row{display:flex;align-items:center;gap:8px;padding:12px;border-bottom:1px solid var(--line);font-size:14.5px}
.fb-row:last-child{border-bottom:0}.fb-row:active{background:var(--surface)}
.fb-up{color:var(--muted)}
.fb-git{margin-left:auto;font-family:var(--mono);font-size:10px;color:var(--accent-deep);border:1px solid var(--line2);border-radius:6px;padding:1px 6px}
.fb-empty{padding:14px;color:var(--faint);font-size:13px}
.fb-use{margin-top:12px;width:100%;background:var(--accent);color:var(--accent-ink);border:0;border-radius:12px;padding:13px;font-weight:700;font-size:15px}
.toast{position:fixed;left:50%;bottom:calc(var(--safe-b) + 84px);transform:translateX(-50%);background:var(--text);color:#fff;padding:10px 16px;border-radius:22px;font-size:13px;z-index:60;box-shadow:var(--shadow-lg);max-width:90%}

/* login */
.login-body{display:grid;place-items:center;min-height:100dvh;padding:24px}
.login-card{width:100%;max-width:360px;background:var(--surface);border:1px solid var(--line);border-radius:22px;padding:32px 26px;box-shadow:var(--shadow-lg)}
.login-sub{color:var(--muted);margin:10px 0 22px;font-size:14px}
#login-form{display:flex;flex-direction:column;gap:12px}
#pw{background:var(--surface2);border:1px solid var(--line2);border-radius:12px;color:var(--text);padding:14px 16px;font-size:16px;outline:none}
#pw:focus{border-color:var(--accent)}
#login-btn{background:var(--accent);color:var(--accent-ink);border:0;border-radius:12px;padding:14px;font-weight:700;font-size:16px}
#login-btn:disabled{opacity:.6}
.login-err{color:var(--err);font-size:13px;min-height:18px;text-align:center}

/* reduced motion */
@media (prefers-reduced-motion: reduce){
  *,*::after{animation:none!important;transition:none!important}
}
```

- [ ] **Step 5: Verify the stylesheet defines every runtime classname**

Run:
```bash
cd /home/ibrahim/projects/remote-claude/pocket/web
for c in "msg" "bubble" "msg-imgs" "notice" "thinking" "tool-head" "tname" "tsum" "tchev" \
  "tool-body" "diff-add" "diff-del" "empty" "chip" "conv-item" "attach-chip" "fb-path" \
  "fb-list" "fb-row" "fb-git" "fb-use" "audit-row" "toast" "ctx-fg" "code-copy"; do
  grep -q "\.$c" styles.css || echo "UNSTYLED: $c"; done; echo "class check done"
```
Expected: only `class check done` (no `UNSTYLED:`). Note `conv-item`/`conv-list` styling: add the rule below if the check flags `conv-item`.

- [ ] **Step 6: Add conversation-list item styles (referenced by `renderConvList`)**

Append:

```css
.conv-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:3px}
.conv-item{display:flex;align-items:center;gap:8px;padding:10px 12px;border-radius:10px;font-size:13.5px;color:var(--text);border:1px solid transparent}
.conv-item:hover{background:var(--surface)}
.conv-item.active{background:var(--surface);border-color:var(--line);font-weight:600}
.conv-item .ct{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.conv-item .cx{color:var(--faint);font-size:15px;padding:2px 4px}
```

Re-run Step 5; expect `class check done` clean.

---

## Task 5: `app.js` — desktop title + warm empty state

**Files:**
- Modify: `pocket/web/app.js`

**Interfaces:**
- Consumes: `#main-title` (Task 3). Produces: title text on desktop, updated when conversation opens/renames/switches.

- [ ] **Step 1: Add a `setMainTitle` helper**

In `app.js`, near `setProjectBar` (~line 349), add:

```javascript
  function setMainTitle(title) {
    const el = $("main-title"); if (!el) return;
    el.innerHTML = `<span class="t">${esc(title || "New chat")}</span>` +
      `<span class="s">${state.project ? esc((state.project.branch ? "⎇ " + state.project.branch + " · " : "") + state.project.name) : ""}</span>`;
  }
```

- [ ] **Step 2: Call it where the active conversation/title changes**

- In `openConv(id)`, after `const { conversation, messages, active } = await api(...)`, add:
  `setMainTitle(conversation && conversation.title);`
- In `updateConvTitle(id, title)`, after updating the conv list, add:
  `if (id === state.convId) setMainTitle(title);`
- In `setProjectBar()`, add at the end:
  `setMainTitle((state.convs.find((c) => c.id === state.convId) || {}).title);`

- [ ] **Step 3: Update the empty-state markup to the warm Fraunces version**

In `renderQuick()`, replace the `chat.appendChild(elem("div","empty", …))` call with:

```javascript
    chat.appendChild(elem("div", "empty",
      `<span class="big">◐</span><div class="empty-h">What are we building?</div>` +
      `<div class="empty-sub">Claude runs autonomously in <b>${esc(state.project.name)}</b>.</div>`));
```

- [ ] **Step 4: Verify no syntax errors / stray `formatMd`**

Run:
```bash
cd /home/ibrahim/projects/remote-claude/pocket/web
grep -n "formatMd" app.js   # expect ONLY PocketMd.formatMd references, no bare definition
grep -c "setMainTitle" app.js  # expect >= 4
```
Expected: every `formatMd` is `PocketMd.formatMd`; `setMainTitle` appears 4+ times. (No JS linter on this box — full behavior is verified in Task 7.)

---

## Task 6: Restyle `login.html`

**Files:**
- Rewrite: `pocket/web/login.html`

- [ ] **Step 1: Replace `login.html`**

The page already pulls `/styles.css` (which now defines `.login-*` from Task 4). Only the `theme-color` and font wordmark need updating:

```html
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="theme-color" content="#F4EFE7" />
<title>Pocket Claude · Sign in</title>
<link rel="manifest" href="/manifest.webmanifest" />
<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png" />
<link rel="stylesheet" href="/styles.css" />
</head>
<body class="login-body">
  <main class="login-card">
    <div class="brand"><span class="brand-mark">◐</span> Pocket&nbsp;Claude</div>
    <p class="login-sub">Your machine's Claude Code, in your pocket.</p>
    <form id="login-form">
      <input id="pw" type="password" inputmode="text" autocomplete="current-password"
             placeholder="Password" autofocus />
      <button type="submit" id="login-btn">Unlock</button>
      <div id="login-err" class="login-err" role="alert"></div>
    </form>
  </main>
  <script>
    const form = document.getElementById('login-form');
    const err = document.getElementById('login-err');
    const btn = document.getElementById('login-btn');
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      err.textContent = '';
      btn.disabled = true; btn.textContent = 'Unlocking…';
      const body = new FormData();
      body.append('password', document.getElementById('pw').value);
      try {
        const r = await fetch('/api/login', { method: 'POST', body });
        if (r.ok) { location.href = '/'; return; }
        const j = await r.json().catch(() => ({}));
        err.textContent = j.detail || 'Sign in failed';
      } catch (_) { err.textContent = 'Network error'; }
      btn.disabled = false; btn.textContent = 'Unlock';
    });
  </script>
</body>
</html>
```

- [ ] **Step 2: Verify the login form still has its ids**

Run: `cd /home/ibrahim/projects/remote-claude/pocket/web && for id in login-form pw login-btn login-err; do grep -q "id=\"$id\"" login.html || echo "MISSING $id"; done; echo ok`
Expected: `ok` with no MISSING lines.

---

## Task 7: PWA metadata, service-worker bump, integrated deploy & visual verification

**Files:**
- Modify: `pocket/web/manifest.webmanifest`
- Modify: `pocket/web/sw.js`

**Interfaces:**
- Consumes: every prior task. Produces: the shipped, reloadable app.

- [ ] **Step 1: Update the manifest colors + orientation**

In `pocket/web/manifest.webmanifest`, change:
- `"background_color": "#0b0f14"` → `"#F4EFE7"`
- `"theme_color": "#0b0f14"` → `"#F4EFE7"`
- `"orientation": "portrait"` → `"orientation": "any"`

- [ ] **Step 2: Bump the service-worker cache and precache fonts + md.js**

In `pocket/web/sw.js`:
- `const CACHE = "pocket-v3";` → `const CACHE = "pocket-v4";`
- Replace the `SHELL` array with:

```javascript
const SHELL = ["/", "/app.js", "/md.js", "/styles.css", "/manifest.webmanifest",
  "/icons/icon-192.png", "/icons/icon-512.png",
  "/fonts/inter-400.woff2", "/fonts/inter-500.woff2", "/fonts/inter-600.woff2",
  "/fonts/inter-700.woff2", "/fonts/fraunces-500.woff2", "/fonts/fraunces-600.woff2"];
```

- [ ] **Step 3: Deploy**

Run (network — `dangerouslyDisableSandbox: true`):
```bash
systemctl --user restart claude-pocket.service && sleep 1 && systemctl --user is-active claude-pocket.service
```
Expected: `active`.

- [ ] **Step 4: Automated smoke checks**

Run (network — `dangerouslyDisableSandbox: true`):
```bash
for p in / /login /styles.css /app.js /md.js /manifest.webmanifest /sw.js /fonts/fraunces-600.woff2; do
  printf "%-28s " "$p"; curl -s -o /dev/null -w "%{http_code} %{content_type}\n" "http://127.0.0.1:7682$p"; done
```
Expected: `/` may be `200` (logged-in cookie) or a redirect to `/login`; all assets `200`. `pocket-v4` should appear: `grep CACHE pocket/web/sw.js`.

- [ ] **Step 5: Human visual verification (REQUIRED checkpoint)**

Ask Ibrahim to open `https://claude-box.your-tailnet.ts.net:8443` and confirm on **both phone and PC** (hard-reload once to clear the old service worker — or in dev tools, Application → Service Workers → Update):

  - [ ] Warm light theme everywhere; Fraunces headings/brand visible (not Times).
  - [ ] **Phone:** drawer opens via ☰, slides + scrim; chat full-bleed; composer pill; send→stop morph while running.
  - [ ] **PC:** persistent sidebar; conversation title in top bar; chat centered ~64rem; resizing the window reflows between layouts live.
  - [ ] A real assistant reply renders rich markdown (headings, lists, links) and a code block with a working **Copy** button.
  - [ ] Tool cards expand/collapse; Edit/Write show red/green diff lines; context ring fills and shifts color.
  - [ ] Audit log, project context, folder browser modals look correct; login page matches.

- [ ] **Step 6: Clean up the dev test harness**

Once verified, remove the markdown test page so it isn't left in the web root:
`rm /home/ibrahim/projects/remote-claude/pocket/web/__mdtest.html`
(Optionally also stop any leftover preview server: `pkill -f "http.server 7691"`.)

---

## Self-Review

**Spec coverage** (against `docs/superpowers/specs/2026-06-18-pocket-claude-ui-refresh-design.md`):

- §3 Warm palette + tokens → Task 4 Step 1 (incl. `--warn`/`--err` required by `app.js`). ✓
- §3 Fonts (Fraunces+Inter, self-hosted, no external) → Task 1 (files) + Task 4 `@font-face`. ✓
- §4 Fluid container-query layout, 860px, sidebar+64rem column / drawer+full → Task 3 (markup) + Task 4 Steps 2/2b. ✓
- §5 Components: top bar, ring, bubbles, markdown+copy, tool cards+diff, thinking, streaming, empty state, composer, drawer/modals, login → Tasks 2–6. ✓
- §6 Micro-interactions: rise-in, send→stop, drawer slide, ring color → Task 4; auto-scroll already in `app.js` (unchanged). *Swipe-to-close drawer and "jump to latest" pill were in the spec's polish list but are deferred* — see Gaps.
- §7 Accessibility: reduced-motion → Task 4 Step 4; focus/contrast inherent in palette. ✓
- §8 Manifest/theme-color/SW cache bump + `/fonts` mount → Task 1 Step 3, Task 7. ✓

**Gaps / deliberate deferrals (note for the executor):**
- **Swipe-to-close drawer** and the **"↓ jump to latest" pill** from the spec's polish list are NOT in these tasks (the tap-scrim close and existing `scrollDown` auto-scroll cover the core behavior). If desired, add as a follow-up task; flagged here so it's not a silent omission.

**Placeholder scan:** No TBD/TODO; every code step contains complete code. ✓
**Type/name consistency:** `PocketMd.formatMd` (Task 2) used in Task 2 Step 5; `#main-title` created (Task 3) and populated by `setMainTitle` (Task 5); `.code-copy` emitted by `md.js` (Task 2) styled in Task 4 and handled in Task 2 Step 6; ring ids `ctx-fg/ctx-bg/ctx-pct` consistent across Task 3/4 and existing `updateCtx`. ✓
