/* Phase 16 UI controller for Mochi's Learned Memory & Offline Web Knowledge Cache */
(function () {
  "use strict";

  async function refresh() {
    const modeSel = document.getElementById("selLearningMode");
    const coreInp = document.getElementById("inpCoreCard");
    const listEl = document.getElementById("learnedMemoryList");
    const cacheBadge = document.getElementById("webCacheStats");

    if (modeSel && listEl) {
      try {
        const res = await fetch("/nadia/ui/learned-memory");
        if (res.ok) {
          const data = await res.json();
          modeSel.value = data.learning_mode || "ask";
          if (coreInp && data.core_card) coreInp.value = data.core_card.text || "";
          listEl.textContent = "";
          const mems = Array.isArray(data.memories) ? data.memories : [];
          const rules = Array.isArray(data.rules) ? data.rules : [];
          if (!mems.length && !rules.length) {
            const empty = document.createElement("div");
            empty.className = "hint";
            empty.textContent = "No saved preferences or aliases yet.";
            listEl.appendChild(empty);
          }
          mems.forEach((m) => {
            const row = document.createElement("div");
            row.className = "list-row";
            const txt = document.createElement("span");
            txt.textContent = "[" + m.kind + "] " + m.text;
            const del = document.createElement("button");
            del.type = "button";
            del.className = "pill-btn subtle";
            del.textContent = "Forget";
            del.addEventListener("click", async () => {
              await fetch("/nadia/ui/learned-memory/" + encodeURIComponent(m.id), {
                method: "DELETE",
              });
              refresh();
            });
            row.appendChild(txt);
            row.appendChild(del);
            listEl.appendChild(row);
          });
          rules.forEach((r) => {
            const row = document.createElement("div");
            row.className = "list-row";
            const txt = document.createElement("span");
            txt.textContent = "[alias] " + r.trigger_phrase + " -> " + r.replacement;
            const del = document.createElement("button");
            del.type = "button";
            del.className = "pill-btn subtle";
            del.textContent = "Remove";
            del.addEventListener("click", async () => {
              await fetch("/nadia/ui/correction-rules/" + encodeURIComponent(r.id), {
                method: "DELETE",
              });
              refresh();
            });
            row.appendChild(txt);
            row.appendChild(del);
            listEl.appendChild(row);
          });
        }
      } catch (_err) { /* ignore offline transient */ }
    }

    if (cacheBadge) {
      try {
        const res = await fetch("/nadia/ui/web-cache");
        if (res.ok) {
          const data = await res.json();
          const st = data.stats || {};
          cacheBadge.textContent =
            (st.cold_entries || 0) + " cached · " + (st.db_size_kb || 0) + " KB · 0 MB idle RAM";
        }
      } catch (_err) { /* ignore */ }
    }
  }

  function bind() {
    const modeSel = document.getElementById("selLearningMode");
    if (modeSel) {
      modeSel.addEventListener("change", async () => {
        await fetch("/nadia/ui/a2ui/action", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            surface_id: "memory_card",
            action_name: "prefs.set_learning_mode",
            payload: { mode: modeSel.value },
          }),
        });
      });
    }
    const saveCore = document.getElementById("btnSaveCoreCard");
    if (saveCore) {
      saveCore.addEventListener("click", async () => {
        const inp = document.getElementById("inpCoreCard");
        await fetch("/nadia/ui/core-card", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: inp ? inp.value : "" }),
        });
        refresh();
      });
    }
    const addMem = document.getElementById("btnAddMemory");
    if (addMem) {
      addMem.addEventListener("click", async () => {
        const inp = document.getElementById("inpNewMemory");
        const val = inp ? inp.value.trim() : "";
        if (!val) return;
        await fetch("/nadia/ui/learned-memory", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: val, kind: "preference" }),
        });
        if (inp) inp.value = "";
        refresh();
      });
    }
    const clrCache = document.getElementById("btnClearWebCache");
    if (clrCache) {
      clrCache.addEventListener("click", async () => {
        await fetch("/nadia/ui/web-cache", { method: "DELETE" });
        refresh();
      });
    }
    const navMem = document.querySelector('.rail-item[data-view="memory"]');
    if (navMem) navMem.addEventListener("click", refresh);
  }

  window.NadiaMemoryUI = { refresh: refresh };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { bind(); refresh(); });
  } else {
    bind();
    refresh();
  }
})();
