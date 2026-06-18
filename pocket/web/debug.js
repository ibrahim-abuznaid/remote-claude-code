/* Pocket Claude — debug snapshot capture. Exposes window.PocketDebug.
   Captures the rendered chat DOM, a ring buffer of client log/error/WebSocket
   events, environment + state, and POSTs them to /api/debug/snapshot so a
   reported bug can be inspected exactly as it appeared on the device. */
(() => {
  "use strict";
  const RING = 200;            // max log entries kept
  const AUTO_DEBOUNCE = 30000; // ms between auto-fired snapshots
  const ring = [];
  let getContext = () => ({});
  let lastAuto = 0;

  function log(kind, level, msg) {
    try {
      ring.push({ t: Date.now(), kind, level, msg: String(msg).slice(0, 1000) });
      if (ring.length > RING) ring.shift();
    } catch {}
  }

  function env() {
    const sw = navigator.serviceWorker;
    let display = "browser";
    try { if (matchMedia("(display-mode: standalone)").matches) display = "standalone"; } catch {}
    return {
      userAgent: navigator.userAgent,
      viewportW: window.innerWidth, viewportH: window.innerHeight,
      devicePixelRatio: window.devicePixelRatio,
      online: navigator.onLine, displayMode: display,
      swController: !!(sw && sw.controller), url: location.href,
    };
  }

  async function snapshot(opts = {}) {
    let ctx;
    try { ctx = getContext() || {}; } catch (e) { ctx = { error: String(e) }; }
    const convId = ctx.convId;
    if (!convId) return null; // nothing to attach a snapshot to
    let dom;
    try { dom = document.getElementById("chat").outerHTML; }
    catch (e) { dom = "<!-- dom capture failed: " + e + " -->"; }
    const payload = {
      conv_id: convId,
      client: {
        dom, log: ring.slice(), env: env(), state: ctx,
        note: opts.note || "", screenshotPath: opts.screenshotPath || null,
        auto: !!opts.auto, reason: opts.reason || "",
      },
    };
    try {
      const r = await fetch("/api/debug/snapshot", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!r.ok) throw new Error("HTTP " + r.status);
      return (await r.json()).folder ?? null;
    } catch (e) {
      log("snapshot", "error", "POST failed: " + e);
      return null;
    }
  }

  function autoSnapshot(reason) {
    const t = Date.now();
    if (t - lastAuto < AUTO_DEBOUNCE) return;
    lastAuto = t;
    snapshot({ auto: true, reason });
  }

  function wsEvent(type, detail) {
    const level = (type === "error" || type === "abnormal") ? "error" : "info";
    log("ws", level, "ws " + type + (detail != null ? " " + detail : ""));
    if (type === "abnormal") autoSnapshot("ws abnormal close " + detail);
  }

  function init(ctxFn) {
    if (typeof ctxFn === "function") getContext = ctxFn;

    try {
      ["log", "warn", "error"].forEach((lvl) => {
        const orig = console[lvl].bind(console);
        console[lvl] = (...args) => {
          log("console", lvl, args.map((a) => {
            try { return typeof a === "string" ? a : JSON.stringify(a); } catch { return String(a); }
          }).join(" "));
          orig(...args);
        };
      });

      window.addEventListener("error", (e) => {
        log("window", "error", (e.message || "error") + " @ " + (e.filename || "") + ":" + (e.lineno || ""));
        autoSnapshot("window.onerror");
      });
      window.addEventListener("unhandledrejection", (e) => {
        const r = e.reason;
        log("window", "error", "unhandledrejection: " + ((r && r.message) || r));
        autoSnapshot("unhandledrejection");
      });
    } catch {}

    log("init", "info", "PocketDebug ready");
  }

  window.PocketDebug = { init, log, snapshot, wsEvent };
})();
