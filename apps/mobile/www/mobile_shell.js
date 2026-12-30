/* Phase 19B Mobile Companion Shell (Capacitor Android-first, iOS-ready)
 * Strictly DOM-safe text rendering, zero CDN, offline-first.
 */
(function () {
  "use strict";

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clickNav(viewName) {
    const btn = document.querySelector('.rail-item[data-view="' + viewName + '"]');
    if (btn) btn.click();
  }

  async function toggleQuickCache() {
    const btn = document.getElementById("mobCacheToggleBtn");
    try {
      const resp = await fetch("/nadia/ui/learned-memory");
      if (!resp.ok) return;
      const d = await resp.json();
      const next = d.web_cache_enabled === false;
      await fetch("/nadia/ui/prefs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ web_cache_enabled: next }),
      });
      if (btn) btn.textContent = next ? "Cache: On" : "Cache: Off";
    } catch (_err) {
      if (btn) btn.textContent = "Offline";
    }
  }

  function mountMobileBar() {
    if (document.getElementById("nadiaMobileBottomBar")) return;
    const isSmall = window.innerWidth <= 960;
    const isNative =
      Boolean(window.Capacitor && typeof window.Capacitor.isNativePlatform === "function" && window.Capacitor.isNativePlatform());
    if (!isSmall && !isNative) return;

    const bar = el("nav", "nadia-mobile-bottom-bar");
    bar.id = "nadiaMobileBottomBar";
    bar.setAttribute("aria-label", "Mobile navigation");
    bar.style.cssText =
      "position:fixed;left:0;right:0;bottom:0;z-index:45;display:flex;justify-content:space-around;" +
      "align-items:center;padding:8px 6px;background:var(--panel);border-top:1px solid var(--border);gap:4px;";

    const makeTab = (label, onClick) => {
      const b = el("button", "pill-btn", label);
      b.type = "button";
      b.style.cssText = "flex:1;justify-content:center;font-size:12px;padding:7px 4px;";
      b.addEventListener("click", onClick);
      return b;
    };

    bar.appendChild(makeTab("Chat", () => clickNav("chat")));
    bar.appendChild(makeTab("Tasks", () => clickNav("tasks")));
    bar.appendChild(makeTab("Memory", () => clickNav("memory")));
    bar.appendChild(
      makeTab("Host", () => {
        const sBtn = document.getElementById("btnSettings");
        if (sBtn) sBtn.click();
        setTimeout(() => {
          const tab = document.querySelector('#settingsTabs .seg-btn[data-tab="integrations"]');
          if (tab) tab.click();
        }, 60);
      })
    );

    document.body.appendChild(bar);
    document.body.style.paddingBottom = "56px";
  }

  function mountQuickPairBannerIfUnpaired() {
    if (!window.NadiaClientBridge) return;
    const cfg = window.NadiaClientBridge.loadHostConfig();
    const isNative =
      Boolean(window.Capacitor && typeof window.Capacitor.isNativePlatform === "function" && window.Capacitor.isNativePlatform());
    if (!isNative || (cfg.mode === "remote" && cfg.baseUrl)) return;
    if (document.getElementById("nadiaMobilePairBanner")) return;

    const wrap = el("div", "settings-card");
    wrap.id = "nadiaMobilePairBanner";
    wrap.style.cssText = "position:fixed;top:12px;left:12px;right:12px;z-index:60;";
    const title = el("strong", "", "Connect to your N.A.D.I.A. Host");
    const row = el("div", "cal-btn-row");
    const inp = el("input", "search-input");
    inp.type = "text";
    inp.placeholder = "Paste nadia://pair?... URI";
    inp.style.flex = "1";
    const btn = el("button", "pill-btn primary-soft", "Pair");
    btn.type = "button";
    const cacheBtn = el("button", "pill-btn", "Cache");
    cacheBtn.id = "mobCacheToggleBtn";
    cacheBtn.type = "button";
    cacheBtn.addEventListener("click", toggleQuickCache);

    const status = el("p", "hint", "Scan a QR code from your laptop or paste its pairing URI.");
    btn.addEventListener("click", async () => {
      try {
        await window.NadiaClientBridge.pairFromUri(inp.value);
        wrap.remove();
      } catch (err) {
        status.textContent = String(err && err.message ? err.message : err);
      }
    });

    row.appendChild(inp);
    row.appendChild(btn);
    row.appendChild(cacheBtn);
    wrap.appendChild(title);
    wrap.appendChild(status);
    wrap.appendChild(row);
    document.body.appendChild(wrap);
  }

  function handleDeepLink() {
    const qp = new URLSearchParams(window.location.search);
    const act = qp.get("action") || "";
    if (act === "voice" && window.NadiaClientBridge) {
      window.NadiaClientBridge.listenDevice();
    } else if (act === "smart-home") {
      clickNav("tasks");
    } else if (act === "quick-ask") {
      const inp = document.getElementById("promptInput") || document.getElementById("inpMsg");
      if (inp) inp.focus();
    }
  }

  function init() {
    mountMobileBar();
    mountQuickPairBannerIfUnpaired();
    handleDeepLink();
  }

  window.NadiaMobileShell = { init, toggleQuickCache };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
