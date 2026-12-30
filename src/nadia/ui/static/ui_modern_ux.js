/* Phase 18 Modern Cozy UX controller (Simple/Pro mode, Hero greeting, QR modal, Transparency) */
(function () {
  "use strict";

  let lastPairUri = "";

  function applyUiMode(mode) {
    const m = mode === "pro" ? "pro" : "simple";
    document.body.classList.toggle("ui-simple", m === "simple");
    document.body.classList.toggle("ui-pro", m === "pro");
    document.querySelectorAll("#segUiMode .ui-mode-btn").forEach((btn) => {
      btn.setAttribute("aria-pressed", btn.dataset.uiMode === m ? "true" : "false");
    });
  }

  function updateGreeting() {
    const el = document.getElementById("heroGreeting");
    if (!el) return;
    const h = new Date().getHours();
    const part = h < 12 ? "Good morning" : (h < 18 ? "Good afternoon" : "Good evening");
    el.textContent = part + "! How can I help today?";
  }

  function syncHeroVisible() {
    const hero = document.getElementById("chatHero");
    const visible = Boolean(hero && !hero.classList.contains("hidden"));
    document.body.classList.toggle("hero-visible", visible);
  }

  async function savePrefPatch(patch) {
    try {
      await fetch("/nadia/ui/prefs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
    } catch (_err) { /* ignore offline transient */ }
  }

  async function refreshMemoryBadge() {
    const sub = document.getElementById("mochiMemoryBentoSub");
    try {
      const res = await fetch("/nadia/ui/learned-memory");
      if (!res.ok) return;
      const d = await res.json();
      if (sub) {
        const modeLbl = d.learning_mode === "auto" ? "Auto" : (d.learning_mode === "off" ? "Off" : "Ask First");
        const cnt = Number(d.count || 0);
        sub.textContent = cnt + " learned · " + modeLbl + " · Offline Ready";
      }
      const setChk = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.setAttribute("aria-pressed", val ? "true" : "false");
      };
      setChk("chkWebCache", d.web_cache_enabled !== false);
      setChk("chkLocalFeedback", d.capture_local_feedback);
      setChk("chkAdaptiveTools", d.adaptive_tool_promotion);
      setChk("chkIdleConsolidate", d.allow_idle_consolidation);
    } catch (_err) { /* ignore */ }
  }

  async function openPairQr() {
    const modal = document.getElementById("pairQrModal");
    const img = document.getElementById("pairQrImg");
    const meta = document.getElementById("pairQrMeta");
    if (!modal) return;
    modal.classList.remove("hidden");
    if (img) img.src = "/nadia/pair/qr?format=svg&t=" + Date.now();
    if (meta) meta.textContent = "Loading pairing info…";
    try {
      const res = await fetch("/nadia/pair/qr");
      if (res.ok) {
        const d = await res.json();
        lastPairUri = d.uri || "";
        if (meta) {
          const modeLbl = d.serve_only ? "Serve-Only" : "Full";
          meta.textContent = (d.device_name || "N.A.D.I.A.") + " · " + modeLbl + " · " + (d.lan_url || "");
        }
      }
    } catch (_err) {
      if (meta) meta.textContent = "Could not load pairing metadata.";
    }
  }

  function closePairQr() {
    const modal = document.getElementById("pairQrModal");
    if (modal) modal.classList.add("hidden");
  }

  function sendFloatingQuickPrompt(text) {
    const pop = document.getElementById("floatingChatPop");
    const inp = document.getElementById("floatChatInput");
    const form = document.getElementById("floatChatForm");
    if (pop && pop.classList.contains("hidden")) pop.classList.remove("hidden");
    if (inp && form) {
      inp.value = text;
      form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    }
  }

  async function loadInitialPrefs() {
    try {
      const res = await fetch("/nadia/ui/prefs");
      if (res.ok) {
        const pr = await res.json();
        applyUiMode(pr.ui_mode || "simple");
      } else {
        applyUiMode("simple");
      }
    } catch (_err) {
      applyUiMode("simple");
    }
  }

  function bind() {
    document.querySelectorAll("#segUiMode .ui-mode-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.dataset.uiMode === "pro" ? "pro" : "simple";
        applyUiMode(mode);
        savePrefPatch({ ui_mode: mode });
      });
    });

    const openMem = document.getElementById("btnOpenMemoryBento");
    if (openMem) {
      openMem.addEventListener("click", () => {
        const nav = document.querySelector('.rail-item[data-view="memory"]');
        if (nav) nav.click();
      });
    }

    const bindChk = (id, key) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.addEventListener("click", () => {
        const next = el.getAttribute("aria-pressed") !== "true";
        el.setAttribute("aria-pressed", next ? "true" : "false");
        const patch = {};
        patch[key] = next;
        savePrefPatch(patch);
      });
    };
    bindChk("chkWebCache", "web_cache_enabled");
    bindChk("chkLocalFeedback", "capture_local_feedback");
    bindChk("chkAdaptiveTools", "adaptive_tool_promotion");
    bindChk("chkIdleConsolidate", "allow_idle_consolidation");

    const btnPairTop = document.getElementById("btnPairTop");
    if (btnPairTop) btnPairTop.addEventListener("click", openPairQr);
    const btnFloatQr = document.getElementById("btnFloatQr");
    if (btnFloatQr) btnFloatQr.addEventListener("click", openPairQr);
    const btnClosePair = document.getElementById("btnClosePairQr");
    if (btnClosePair) btnClosePair.addEventListener("click", closePairQr);
    const btnCopy = document.getElementById("btnCopyPairUri");
    if (btnCopy) {
      btnCopy.addEventListener("click", async () => {
        if (!lastPairUri || !navigator.clipboard) return;
        await navigator.clipboard.writeText(lastPairUri);
        btnCopy.textContent = "Copied!";
        setTimeout(() => { btnCopy.textContent = "Copy Pairing URI"; }, 1800);
      });
    }

    const btnFloatSetup = document.getElementById("btnFloatSetup");
    if (btnFloatSetup) {
      btnFloatSetup.addEventListener("click", () => {
        sendFloatingQuickPrompt("Help me set up N.A.D.I.A.");
      });
    }

    document.addEventListener("keydown", (ev) => {
      if ((ev.ctrlKey && ev.key.toLowerCase() === "k") || (ev.altKey && ev.code === "Space")) {
        const pop = document.getElementById("floatingChatPop");
        if (pop) {
          ev.preventDefault();
          pop.classList.toggle("hidden");
          if (!pop.classList.contains("hidden")) {
            const inp = document.getElementById("floatChatInput");
            if (inp) inp.focus();
          }
        }
      }
    });

    const hero = document.getElementById("chatHero");
    if (hero && typeof MutationObserver !== "undefined") {
      new MutationObserver(syncHeroVisible).observe(hero, {
        attributes: true,
        attributeFilter: ["class"],
      });
    }
    syncHeroVisible();
  }

  window.NadiaModernUX = {
    applyUiMode: applyUiMode,
    openPairQr: openPairQr,
    refreshMemoryBadge: refreshMemoryBadge,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      updateGreeting();
      bind();
      loadInitialPrefs();
      refreshMemoryBadge();
    });
  } else {
    updateGreeting();
    bind();
    loadInitialPrefs();
    refreshMemoryBadge();
  }
})();
