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
