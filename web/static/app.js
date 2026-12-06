// ==========================================================================
// DCE-001 UI · shared JS
// Tiny utilities: api helpers, SSE subscriber, toast, doctor status.
// ==========================================================================

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

// ----- API -----
async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "content-type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`HTTP ${res.status}: ${text}`);
  }
  return res.json();
}

// ----- SSE -----
function subscribeSSE(url, onEvent) {
  const es = new EventSource(url);
  es.addEventListener("log", (e) => onEvent({ type: "log", data: e.data }));
  es.addEventListener("done", (e) => {
    onEvent({ type: "done", data: safeParse(e.data) });
    es.close();
  });
  es.addEventListener("error", (e) => {
    // EventSource auto-reconnects; only close on real failure
    if (es.readyState === EventSource.CLOSED) {
      onEvent({ type: "error", data: "connection closed" });
    }
  });
  return es;
}

function safeParse(s) {
  try { return JSON.parse(s); } catch { return s; }
}

// ----- Doctor status -----
async function refreshDoctor() {
  const el = $("#doctor-status");
  if (!el) return;
  try {
    const data = await api("/api/doctor");
    const cls =
      data.ok ? "doctor-dot doctor-ok" :
      data.exit_code === 0 ? "doctor-dot doctor-ok" :
      "doctor-dot doctor-warn";
    el.className = cls;
    el.title = data.ok ? "环境就绪" : "环境检查未通过,点击查看";
    el.dataset.output = data.output || "";
    el.dataset.lines = JSON.stringify(data.lines || []);
  } catch (e) {
    el.className = "doctor-dot doctor-bad";
    el.title = "无法连接服务器: " + e.message;
  }
}

// ----- Toast (tiny) -----
function toast(msg, kind = "info") {
  const host = $("#toast-host") || (() => {
    const h = document.createElement("div");
    h.id = "toast-host";
    h.className = "fixed bottom-6 right-6 z-50 flex flex-col gap-2";
    document.body.appendChild(h);
    return h;
  })();
  const color = {
    info: "border-white/10 bg-bg-surface text-fg-primary",
    ok: "border-success/40 bg-success/10 text-success",
    err: "border-danger/40 bg-danger/10 text-danger",
  }[kind] || "border-white/10 bg-bg-surface text-fg-primary";
  const el = document.createElement("div");
  el.className = `max-w-sm rounded-md border px-4 py-2.5 text-sm font-mono ${color}`;
  el.textContent = msg;
  host.appendChild(el);
  setTimeout(() => {
    el.style.transition = "opacity .3s";
    el.style.opacity = "0";
    setTimeout(() => el.remove(), 300);
  }, 3000);
}

// ----- Log line classification -----
function classifyLogLine(line) {
  const l = line.toLowerCase();
  if (/\b(error|err|exception|traceback|fail)\b/.test(l)) return "err";
  if (/\b(warn|warning)\b/.test(l)) return "warn";
  if (/✓|success|ok|done|complete|finished/.test(l)) return "ok";
  if (/^→|^\$|\[.*\]/.test(line)) return "accent";
  if (line.length < 4) return "muted";
  return "dim";
}

// ----- Markdown rendering (marked via CDN) -----
async function renderMarkdown(text) {
  if (!window.marked) {
    await new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "https://cdn.jsdelivr.net/npm/marked@13.0.3/marked.min.js";
      s.onload = resolve;
      s.onerror = reject;
      document.head.appendChild(s);
    });
  }
  return window.marked.parse(text, { breaks: true, gfm: true });
}

// ----- Format helpers -----
function fmtTime(ms) {
  return new Date(ms * 1000).toISOString().replace("T", " ").slice(0, 19);
}
function fmtSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}
function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
}

// Expose
window.DCE = { $, $$, api, subscribeSSE, refreshDoctor, toast, classifyLogLine, renderMarkdown, fmtTime, fmtSize, esc };
