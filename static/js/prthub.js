/* PRTHub — small progressive enhancements on top of server-rendered HTML + HTMX. */
(function () {
  "use strict";
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const announce = (msg) => {
    const live = $("#live");
    if (!live) return;
    live.textContent = "";
    window.setTimeout(() => { live.textContent = msg; }, 30);
  };
  const t = (key, fallback) => (document.body.dataset[key] || fallback);

  /* ---------- copy ---------- */
  function substitute(text, scope) {
    const values = readVars(scope);
    return text.replace(/\{\{\s*([A-Za-z_][\w.\-]*)\s*\}\}/g, (m, name) =>
      Object.prototype.hasOwnProperty.call(values, name) && values[name] !== "" ? values[name] : m);
  }
  function sourceText(el) {
    if (!el) return "";
    if (el.tagName === "TEMPLATE") return el.content.textContent;
    if ("value" in el && el.tagName !== "BUTTON") return el.value;
    return el.textContent;
  }
  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (e) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.className = "visually-hidden";
      document.body.appendChild(ta);
      ta.select();
      let ok = false;
      try { ok = document.execCommand("copy"); } catch (e2) { ok = false; }
      ta.remove();
      return ok;
    }
  }
  document.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-copy]");
    if (!btn) return;
    ev.preventDefault();
    let text = sourceText(document.getElementById(btn.dataset.copy));
    if (btn.dataset.copyVars !== undefined) text = substitute(text, btn.dataset.copyVars);
    const src = btn.dataset.copy;
    const copyEv = {
      placement: src === "assembled" || src === "shared-all" ? "composer" : src === "fused" ? "fused" : btn.closest("article, .card") ? "card" : "detail",
      mode: src === "assembled" || src === "shared-all" ? "composition" : src === "fused" ? "ai_result"
        : btn.dataset.copyVars !== undefined ? "values" : "template",
      content: (src.match(/-([a-z0-9]+)$/) || [])[1] || undefined,
    };
    emit("copy_attempt", copyEv);
    const ok = await copyText(text);
    emit(ok ? "copy_succeeded" : "copy_failed", copyEv);
    const label = btn.querySelector(".label") || btn;
    const old = label.textContent;
    label.textContent = ok ? t("copied", "Copied") : t("copyFailed", "Copy failed");
    btn.classList.toggle("ok", ok);
    announce(label.textContent);
    window.setTimeout(() => { label.textContent = old; btn.classList.remove("ok"); }, 1600);
  });

  /* ---------- usage analytics (R13 schema v1: allowlisted names and fields; never text, queries or URLs) ---------- */
  const EVQ = "prthub:evq";
  let navId = "";
  const uid = () => (window.crypto && crypto.randomUUID ? crypto.randomUUID() : Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("")).replace(/-/g, "");
  const optedOut = () => navigator.globalPrivacyControl === true || navigator.doNotTrack === "1" || /(?:^|; )prt_optout=1/.test(document.cookie);
  const loadQ = () => { try { return JSON.parse(localStorage.getItem(EVQ) || "[]"); } catch (e) { return []; } };
  const saveQ = (q) => { try { localStorage.setItem(EVQ, JSON.stringify(q.slice(-200))); } catch (e) { /* full */ } };
  let flushTimer;
  function emit(name, props) {
    if (optedOut()) return;
    const clean = {};
    Object.keys(props || {}).forEach((k) => { if (props[k] !== undefined && props[k] !== "") clean[k] = props[k]; });
    const q = loadQ();
    q.push({ id: uid(), name: name, ts: Date.now(), nav: navId || undefined, props: clean });
    saveQ(q);
    clearTimeout(flushTimer);
    flushTimer = setTimeout(flush, 800);
  }
  function flush() {
    const batch = loadQ().slice(0, 25);
    if (!batch.length || optedOut()) return;
    fetch("/api/v1/events", { method: "POST", credentials: "same-origin", keepalive: true,
      headers: { "content-type": "application/json" }, body: JSON.stringify({ events: batch }) })
      .then((r) => {
        if (r.ok || r.status === 400 || r.status === 403) {
          const sent = new Set(batch.map((e) => e.id));
          saveQ(loadQ().filter((e) => !sent.has(e.id)));
        }
      }).catch(() => { /* keep for the next page */ });
  }
  let pv = { since: 0, total: 0 };
  function engagement() {
    if (pv.since) { pv.total += Date.now() - pv.since; pv.since = 0; }
    if (pv.total >= 1000) emit("page_engagement", { ms: Math.min(pv.total, 1800000) });
    pv.total = 0;
  }
  function pageView(first) {
    if (optedOut() || document.querySelector("[data-pv-skip]")) return;
    engagement();
    navId = uid();
    const props = { path: location.pathname };
    if (first) {
      try {
        const r = document.referrer ? new URL(document.referrer) : null;
        if (r && r.host !== location.host) props.ref = r.host;
      } catch (e) { /* ignore */ }
      const sp = new URLSearchParams(location.search);
      ["utm_source", "utm_medium", "utm_campaign"].forEach((k) => { if (sp.get(k)) props[k] = sp.get(k); });
    }
    emit("page_view", props);
    pv = { since: document.visibilityState === "visible" ? Date.now() : 0, total: 0 };
  }
  function beacon() {
    const q = loadQ();
    if (q.length && navigator.sendBeacon) navigator.sendBeacon("/api/v1/events", new Blob([JSON.stringify({ events: q.slice(0, 25) })], { type: "application/json" }));
  }
  if (document.body && !document.body.dataset.noPv) {
    pageView(true);
    flush();
  }
  document.addEventListener("htmx:pushedIntoHistory", () => pageView(false));   // a committed list URL
  document.addEventListener("htmx:historyRestore", () => pageView(false));      // Back/Forward into an HTMX page
  window.addEventListener("pageshow", (e) => { if (e.persisted) pageView(false); });  // back-forward cache
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") pv.since = Date.now();
    else { engagement(); beacon(); }
  });
  window.addEventListener("pagehide", beacon);
  window.prthubEmit = emit;

  /* ---------- per-use variable values: browser-local only, never submitted ---------- */
  function varsKey(scope) { return "prthub:vars:" + (scope || "default"); }
  function readVars(scope) {
    try { return JSON.parse(window.localStorage.getItem(varsKey(scope)) || "{}"); } catch (e) { return {}; }
  }
  function writeVars(scope, values) { window.localStorage.setItem(varsKey(scope), JSON.stringify(values)); }
  function renderVarPreview(scope) {
    $$(`[data-var-preview="${scope}"]`).forEach((out) => {
      const src = document.getElementById(out.dataset.varSource);
      out.textContent = substitute(sourceText(src), scope);
    });
  }
  function initVars(root) {
    $$("input[data-var]", root).forEach((input) => {
      const scope = input.dataset.varScope;
      const values = readVars(scope);
      if (values[input.dataset.var] !== undefined && input.value === "") input.value = values[input.dataset.var];
      if (!input.dataset.bound) {
        input.dataset.bound = "1";
        input.addEventListener("input", () => {
          const v = readVars(scope);
          v[input.dataset.var] = input.value;
          writeVars(scope, v);
          renderVarPreview(scope);
        });
      }
      renderVarPreview(scope);
    });
  }
  document.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-clear-vars]");
    if (!b) return;
    window.localStorage.removeItem(varsKey(b.dataset.clearVars));
    $$(`input[data-var-scope="${b.dataset.clearVars}"]`).forEach((i) => { i.value = ""; });
    renderVarPreview(b.dataset.clearVars);
  });

  /* ---------- library filters: one form, last request wins ---------- */
  function filtersForm() { return $("#filters"); }
  function fire(form) {
    const page = form.querySelector("input[name=page]");
    if (page) page.value = "";
    if (window.htmx) window.htmx.trigger(form, "prthub:query"); else form.submit();
  }
  let composing = false;
  let timer = null;
  document.addEventListener("compositionstart", (ev) => {
    if (ev.target.matches("#filters input[name=q]")) composing = true;
  });
  document.addEventListener("compositionend", (ev) => {
    if (!ev.target.matches("#filters input[name=q]")) return;
    composing = false;
    typed(ev.target);
  });
  function typed(input) {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => {
      fire(filtersForm());
      if (window.htmx) window.htmx.trigger(input, "prthub:suggest");
    }, 250);
  }
  document.addEventListener("input", (ev) => {
    if (!ev.target.matches("#filters input[name=q]")) return;
    if (composing || ev.isComposing) return; // never query incomplete IME characters
    typed(ev.target);
  });
  document.addEventListener("change", (ev) => {
    if (ev.target.matches("#filters select")) fire(filtersForm());
  });
  document.addEventListener("submit", (ev) => {
    if (ev.target.id === "filters" && window.htmx) {
      ev.preventDefault();
      window.clearTimeout(timer);
      fire(ev.target);
    }
  });

  function setHidden(form, name, values) {
    $$(`input[type=hidden][name="${name}"]`, form).forEach((i) => i.remove());
    values.forEach((v) => {
      const i = document.createElement("input");
      i.type = "hidden"; i.name = name; i.value = v;
      form.appendChild(i);
    });
  }
  document.addEventListener("click", (ev) => {
    const form = filtersForm();
    const cat = ev.target.closest("a[data-cat]");
    if (cat && form && !ev.metaKey && !ev.ctrlKey && !ev.shiftKey) {
      ev.preventDefault();
      setHidden(form, "cat", cat.dataset.cat ? [cat.dataset.cat] : []);
      $$("#tree a[aria-current]").forEach((a) => a.removeAttribute("aria-current"));
      if (cat.closest("#tree")) cat.setAttribute("aria-current", "true");
      closeDrawer();
      fire(form);
      return;
    }
    const tag = ev.target.closest("a[data-tag]");
    if (tag && form && !ev.metaKey && !ev.ctrlKey) {
      ev.preventDefault();
      const cur = $$('input[type=hidden][name="tag"]', form).map((i) => i.value);
      if (!cur.includes(tag.dataset.tag)) cur.push(tag.dataset.tag);
      setHidden(form, "tag", cur);
      fire(form);
      return;
    }
    const rm = ev.target.closest("[data-remove-filter]");
    if (rm && form) {
      ev.preventDefault();
      const [name, value] = rm.dataset.removeFilter.split(":");
      const cur = $$(`input[type=hidden][name="${name}"]`, form).map((i) => i.value).filter((v) => v !== value);
      setHidden(form, name, cur);
      if (name === "cat") $$("#tree a[aria-current]").forEach((a) => a.removeAttribute("aria-current"));
      fire(form);
    }
  });

  /* ---------- category tree: remember expanded nodes, drawer on narrow screens ---------- */
  const TREE_KEY = "prthub:tree-open";
  function restoreTree() {
    let open = [];
    try { open = JSON.parse(window.sessionStorage.getItem(TREE_KEY) || "[]"); } catch (e) { open = []; }
    open.forEach((id) => { const d = document.getElementById("node-" + id); if (d) d.open = true; });
  }
  document.addEventListener("toggle", (ev) => {
    if (!ev.target.matches || !ev.target.matches("#tree details")) return;
    const ids = $$("#tree details[open]").map((d) => d.id.replace("node-", ""));
    window.sessionStorage.setItem(TREE_KEY, JSON.stringify(ids));
  }, true);
  function closeDrawer() {
    const aside = $("#tree-drawer");
    if (aside && aside.classList.contains("open")) {
      aside.classList.toggle("open", false);
      $$("[data-drawer-toggle]").forEach((b) => b.setAttribute("aria-expanded", "false"));
      const opener = $$("[data-drawer-toggle]").find((b) => b.offsetParent !== null && !aside.contains(b));
      if (opener) opener.focus();
    }
  }
  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-drawer-toggle]");
    if (!btn) return;
    const aside = $("#tree-drawer");
    const open = !aside.classList.contains("open");
    aside.classList.toggle("open", open);
    $$("[data-drawer-toggle]").forEach((b) => b.setAttribute("aria-expanded", String(open)));
    if (open) { const first = aside.querySelector("a, summary, button"); if (first) first.focus(); }
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") closeDrawer();
  });

  /* ---------- scroll position when returning from a detail page ---------- */
  const scrollKey = () => "prthub:scroll:" + location.pathname + location.search;
  document.addEventListener("click", (ev) => {
    const a = ev.target.closest("a.card-link");
    if (a) window.sessionStorage.setItem(scrollKey(), String(window.scrollY));
  });
  function restoreScroll() {
    const y = window.sessionStorage.getItem(scrollKey());
    if (y !== null) {
      window.sessionStorage.removeItem(scrollKey());
      window.requestAnimationFrame(() => window.scrollTo(0, parseInt(y, 10) || 0));
    }
  }
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";

  /* ---------- quick preview dialog ---------- */
  document.addEventListener("htmx:afterSwap", (ev) => {
    if (ev.detail.target && ev.detail.target.id === "preview-body") {
      const dlg = $("#preview");
      if (dlg && !dlg.open) dlg.showModal();
      initVars(dlg);
    }
    if (ev.detail.target && ev.detail.target.id === "results") {
      const status = $("#results-status");
      if (status) announce(status.textContent.trim());
    }
    initVars(ev.detail.target);
  });
  document.addEventListener("click", (ev) => {
    if (ev.target.closest("[data-close-dialog]")) { const d = ev.target.closest("dialog"); if (d) d.close(); }
  });

  /* ---------- clipboard side panel: insert at the cursor ---------- */
  document.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-insert]");
    if (!b) return;
    const target = document.getElementById(b.dataset.insertInto || "prompt-body") || document.getElementById("own-text");
    const src = document.getElementById(b.dataset.insert);
    if (!target || !src) return;
    const text = sourceText(src);
    const start = target.selectionStart ?? target.value.length;
    const end = target.selectionEnd ?? target.value.length;
    target.value = target.value.slice(0, start) + text + target.value.slice(end);
    target.selectionStart = target.selectionEnd = start + text.length;
    target.focus();
    target.dispatchEvent(new Event("input", { bubbles: true }));
    announce(t("inserted", "Inserted"));
    if (target.id === "fused" || target.id === "own-text") emit("composer_insert", { placement: "composer" });
  });
  document.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-save-selection]");
    if (!b) return;
    const ta = document.getElementById(b.dataset.saveSelection);
    const field = document.getElementById(b.dataset.field);
    if (!ta || !field) return;
    const sel = ta.value.slice(ta.selectionStart, ta.selectionEnd);
    field.value = sel || ta.value;
  });

  /* ---------- tabs (New / Import) ---------- */
  document.addEventListener("keydown", (ev) => {
    const tab = ev.target.closest('[role="tab"]');
    if (!tab || !["ArrowLeft", "ArrowRight"].includes(ev.key)) return;
    const tabs = $$('[role="tab"]', tab.parentElement);
    const rtl = document.dir === "rtl";
    let i = tabs.indexOf(tab) + ((ev.key === "ArrowRight") !== rtl ? 1 : -1);
    i = (i + tabs.length) % tabs.length;
    tabs[i].focus();
  });

  /* ---------- language switch: submit as soon as a language is chosen ---------- */
  document.addEventListener("change", (ev) => {
    const sel = ev.target.closest("select[data-autosubmit]");
    if (sel && sel.form) { sel.disabled = false; sel.form.submit(); }
  });

  /* ---------- PJAX progress bar + focus management for boosted navigation ---------- */
  let barTimer = null;
  document.addEventListener("htmx:beforeRequest", (ev) => {
    if (!ev.detail.boosted) return;
    window.clearTimeout(barTimer);
    barTimer = window.setTimeout(() => document.body.classList.add("navigating"), 120);
  });
  const endNav = () => { window.clearTimeout(barTimer); document.body.classList.remove("navigating"); };
  document.addEventListener("htmx:afterRequest", (ev) => { if (ev.detail.boosted) endNav(); });
  document.addEventListener("htmx:responseError", endNav);
  document.addEventListener("htmx:sendError", endNav);
  document.addEventListener("htmx:afterSettle", (ev) => {
    if (!ev.detail.boosted) return;
    const main = $("#main");
    if (main) main.focus({ preventScroll: true });
    restoreTree();
    initVars(document);
    announce(document.title);
  });
  /* warm the next page when the pointer rests on a boosted link */
  const warmed = new Set();
  document.addEventListener("pointerover", (ev) => {
    const a = ev.target.closest && ev.target.closest("a[href^='/']");
    if (!a || !a.closest("[hx-boost]") || warmed.has(a.href) || a.origin !== location.origin) return;
    warmed.add(a.href);
    const l = document.createElement("link");
    l.rel = "prefetch"; l.href = a.href; document.head.appendChild(l);
  }, { passive: true });

  function init() {
    restoreTree();
    restoreScroll();
    initVars(document);
  }
  document.addEventListener("DOMContentLoaded", init);
  document.addEventListener("htmx:historyRestore", () => { restoreTree(); restoreScroll(); initVars(document); });
  document.addEventListener("htmx:configRequest", (ev) => {
    const token = document.querySelector("meta[name=csrf-token]");
    if (token) ev.detail.headers["X-CSRFToken"] = token.content;
  });
})();
