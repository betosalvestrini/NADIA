/* Phase 20A/27 Zero-CLI Visual First-Run 5-Step Setup Wizard
 * Strictly DOM-safe: createElement and textContent only, zero CDNs, zero checkboxes.
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);

  const mascotCache = new Map();

  const state = {
    step: 1,
    role: "companion",
    workload: "llm_only",
    reserveGb: 0.0,
    defaultSvcReserveGb: 4.0,
    runMode: "full_simple",
    selectedModel: "",
    optimalCtx: 4096,
    optimalKv: "q8_0",
    mascotId: "shiba-default",
    personaName: "Mochi",
    themeId: "pumpkin-spice-mochi",
    learningMode: "ask",
    enabledAgents: new Set(),
    agentsSeededForWorkload: "",
    planData: null,
    benchPollTimer: null,
  };

  function setPressed(btn, val) {
    if (btn) btn.setAttribute("aria-pressed", val ? "true" : "false");
  }

  function clear(el) {
    if (!el) return;
    while (el.firstChild) el.removeChild(el.firstChild);
  }

  async function drawMascot(canvas, packId) {
    if (!canvas || !packId) return;
    let pack = mascotCache.get(packId);
    if (!pack) {
      try {
        const r = await fetch(`/nadia/ui/mascots/${encodeURIComponent(packId)}`);
        if (!r.ok) return;
        pack = await r.json();
        mascotCache.set(packId, pack);
      } catch (_) {
        return;
      }
    }
    const g = pack && pack.pixel_grid;
    const frame = g && g.frames && g.frames.idle && g.frames.idle[0];
    if (!frame) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const sx = canvas.width / (g.width || 28);
    const sy = canvas.height / (g.height || 28);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.imageSmoothingEnabled = false;
    for (let y = 0; y < frame.length; y += 1) {
      const row = frame[y];
      for (let x = 0; x < row.length; x += 1) {
        const col = (g.palette || {})[row[x]];
        if (!col || col === "transparent") continue;
        ctx.fillStyle = col;
        ctx.fillRect(Math.floor(x * sx), Math.floor(y * sy), Math.ceil(sx), Math.ceil(sy));
      }
    }
  }

  function showStep(n) {
    const step = Math.max(1, Math.min(5, Number(n) || 1));
    state.step = step;
    document.querySelectorAll("#onbStepper .onb-step-pill").forEach((b) => {
      setPressed(b, Number(b.dataset.onbStep) === step);
    });
    document.querySelectorAll(".onb-step-panel").forEach((p) => {
      p.classList.toggle("hidden", Number(p.dataset.onbPanel) !== step);
    });
    const backBtn = $("btnOnbBack");
    const nextBtn = $("btnOnbNext");
    const finBtn = $("btnFinishOnboarding");
    if (backBtn) backBtn.classList.toggle("hidden", step === 1);
    if (nextBtn) nextBtn.classList.toggle("hidden", step === 5);
    if (finBtn) finBtn.classList.toggle("hidden", step !== 5);
  }

  function selectWorkloadCard(role, workload) {
    state.role = role === "remote_client" ? "remote_client" : "companion";
    state.workload = workload || (role === "remote_client" ? "llm_only" : state.workload);
    if (state.workload === "with_services" && state.reserveGb <= 0) {
      state.reserveGb = state.defaultSvcReserveGb;
    } else if (state.workload === "llm_only") {
      state.reserveGb = 0;
    }
    document.querySelectorAll("#onboardingRoleGrid .onb-role-card").forEach((card) => {
      const isMatch = role === "remote_client"
        ? card.dataset.role === "remote_client"
        : (card.dataset.workload === state.workload && card.dataset.role !== "remote_client");
      setPressed(card, isMatch);
    });
    const reserveBox = $("onbReserveBox");
    const remoteBox = $("onbRemoteBox");
    if (reserveBox) reserveBox.classList.toggle("hidden", state.workload !== "with_services" || state.role === "remote_client");
    if (remoteBox) remoteBox.classList.toggle("hidden", state.role !== "remote_client");
    updateReservePills();
    loadPlan({ keepStep: true });
  }

  function updateReservePills() {
    document.querySelectorAll("#onbReservePills button[data-reserve-gb]").forEach((b) => {
      setPressed(b, Number(b.dataset.reserveGb) === Number(state.reserveGb));
    });
  }

  function selectRunMode(mode) {
    state.runMode = mode;
    document.querySelectorAll("#onbRunModeGrid .onb-role-card").forEach((card) => {
      setPressed(card, card.dataset.runMode === mode);
    });
    const rescueBox = $("onbRescueBox");
    if (rescueBox) rescueBox.classList.toggle("hidden", mode !== "serve" && mode !== "headless");
    const plan = (state.planData && state.planData.rescue_plan) || {};
    const cmdBox = $("onbServeOnlyCmd");
    if (cmdBox) {
      cmdBox.textContent = mode === "headless" ? (plan.headless_cmd || "") : (plan.serve_only_cmd || "");
    }
  }

  function selectLearningMode(mode) {
    state.learningMode = mode;
    document.querySelectorAll("#onbLearningSeg .seg-btn").forEach((btn) => {
      setPressed(btn, btn.dataset.learnMode === mode);
    });
  }

  function renderSuggestedAgents(list) {
    const grid = $("onbSuggestedAgentsGrid");
    const intro = $("onbAgentIntro");
    const badge = $("onbAgentCountBadge");
    if (!grid) return;
    if (intro) {
      intro.textContent = state.workload === "with_services"
        ? "Because you plan to run other services/containers, we pre-selected Docky, Aegis, and Ping (0 MB idle). Adjust anytime."
        : "Pre-built specialists share the single local LLM and use 0 MB idle. Enable any you want now, or skip to continue.";
    }
    clear(grid);
    const shouldSeed = state.agentsSeededForWorkload !== state.workload;
    if (shouldSeed && state.workload === "with_services") {
      (list || []).forEach((item) => {
        if (item.recommended_default) state.enabledAgents.add(item.id);
      });
      state.agentsSeededForWorkload = state.workload;
    }
    (list || []).forEach((s) => {
      const active = state.enabledAgents.has(s.id) || Boolean(s.installed);
      const card = document.createElement("button");
      card.type = "button";
      card.className = "onb-agent-card";
      card.setAttribute("aria-pressed", active ? "true" : "false");

      const cvs = document.createElement("canvas");
      cvs.width = 40;
      cvs.height = 40;
      cvs.className = "specialist-canvas";
      cvs.style.width = "40px";
      cvs.style.height = "40px";

      const meta = document.createElement("div");
      meta.className = "specialist-body";
      const ti = document.createElement("strong");
      ti.textContent = s.persona_name || s.name;
      const role = document.createElement("span");
      role.className = "specialist-role-sub";
      role.textContent = s.name;
      const tag = document.createElement("span");
      tag.className = "hint";
      tag.textContent = s.tagline;
      meta.append(ti, role, tag);
      card.append(cvs, meta);

      card.addEventListener("click", () => {
        if (state.enabledAgents.has(s.id)) state.enabledAgents.delete(s.id);
        else state.enabledAgents.add(s.id);
        card.setAttribute("aria-pressed", state.enabledAgents.has(s.id) ? "true" : "false");
        if (badge) badge.textContent = `${state.enabledAgents.size} selected`;
      });
      grid.appendChild(card);
      drawMascot(cvs, s.mascot_id);
    });
    if (badge) badge.textContent = `${state.enabledAgents.size} selected`;
  }

  function renderBenchResults(evalObj) {
    const box = $("onbBenchResultsBox");
    if (!box) return;
    clear(box);
    const cands = (evalObj && evalObj.candidates) || [];
    if (!cands.length) return;

    const tbl = document.createElement("table");
    tbl.className = "onb-bench-table";
    const thead = document.createElement("tr");
    ["Model", "Best Ctx", "Accuracy", "Anti-Hallucination", "Speed", "RAM"].forEach((lbl) => {
      const th = document.createElement("th");
      th.textContent = lbl;
      thead.appendChild(th);
    });
    tbl.appendChild(thead);

    cands.forEach((c) => {
      const tr = document.createElement("tr");
      if (c.recommended) tr.className = "onb-bench-winner";
      const vals = [
        `${c.recommended ? "★ " : ""}${c.model_id}`,
        `${Number(c.recommended_ctx || 0).toLocaleString()} (${c.kv_quant || "q8_0"})`,
        `${c.quality_score}/${c.quality_total}`,
        `${Math.round(Number(c.hallucination_pass_rate || 0) * 100)}%`,
        `${c.measured_tok_s || 0} tok/s`,
        `${c.rss_gb || 0} GB`,
      ];
      vals.forEach((v) => {
        const td = document.createElement("td");
        td.textContent = v;
        tr.appendChild(td);
      });
      tbl.appendChild(tr);
    });
    box.appendChild(tbl);
  }

  function renderModels(models) {
    const grid = $("onbModelGrid");
    if (!grid) return;
    clear(grid);
    const rows = (models || []).slice(0, 8);
    if (!state.selectedModel && rows.length) {
      const rec = rows.find((m) => m.recommended) || rows[0];
      state.selectedModel = rec.id;
      state.optimalCtx = rec.optimal_ctx || 4096;
      state.optimalKv = rec.optimal_kv || "q8_0";
    }
    rows.forEach((m) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "onb-model-card";
      btn.setAttribute("aria-pressed", state.selectedModel === m.id ? "true" : "false");

      const top = document.createElement("div");
      top.className = "connector-head";
      const name = document.createElement("strong");
      name.textContent = m.id;
      const badge = document.createElement("span");
      badge.className = m.recommended ? "mini-badge ok" : (m.downloaded ? "mini-badge" : "mini-badge cold");
      badge.textContent = m.recommended ? "★ Recommended" : (m.downloaded ? "Downloaded" : "Download");
      top.append(name, badge);

      const meta = document.createElement("div");
      meta.className = "hint";
      const qTxt = m.quality_score !== null && m.quality_score !== undefined
        ? ` · Q ${m.quality_score}/${m.quality_total} · Honesty ${Math.round((m.hallucination_pass_rate || 0) * 100)}%`
        : "";
      const spdTxt = m.measured_tok_s ? ` · ${m.measured_tok_s} tok/s` : ` · Est ${m.est_tok_s}*`;
      meta.textContent = `Ctx ${Number(m.optimal_ctx || 4096).toLocaleString()} · ${m.active_ram_gb} GB RAM${spdTxt}${qTxt}`;

      const fit = document.createElement("div");
      fit.className = "hint";
      fit.textContent = m.fits_with_reserve
        ? `Fits with ${m.headroom_after_gb} GB headroom left`
        : "Tight with current service reserve";

      btn.append(top, meta, fit);
      btn.addEventListener("click", () => {
        state.selectedModel = m.id;
        state.optimalCtx = m.optimal_ctx || 4096;
        state.optimalKv = m.optimal_kv || "q8_0";
        grid.querySelectorAll(".onb-model-card").forEach((c) => {
          c.setAttribute("aria-pressed", c === btn ? "true" : "false");
        });
      });
      grid.appendChild(btn);
    });
  }

  function renderMascots(mascots) {
    const grid = $("onbMascotGrid");
    if (!grid) return;
    clear(grid);
    (mascots || []).forEach((m) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "onb-mascot-card";
      btn.setAttribute("aria-pressed", state.mascotId === m.id ? "true" : "false");
      const cvs = document.createElement("canvas");
      cvs.width = 44;
      cvs.height = 44;
      cvs.className = "specialist-canvas";
      cvs.style.width = "44px";
      cvs.style.height = "44px";
      const lbl = document.createElement("span");
      lbl.textContent = m.persona_name || m.name;
      btn.append(cvs, lbl);
      btn.addEventListener("click", () => {
        state.mascotId = m.id;
        state.personaName = m.persona_name || m.name;
        grid.querySelectorAll(".onb-mascot-card").forEach((c) => {
          c.setAttribute("aria-pressed", c === btn ? "true" : "false");
        });
      });
      grid.appendChild(btn);
      drawMascot(cvs, m.id);
    });
  }

  function renderThemes(themes) {
    const grid = $("onbThemeGrid");
    if (!grid) return;
    clear(grid);
    (themes || []).forEach((t) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mini-btn onb-theme-pill";
      btn.setAttribute("aria-pressed", state.themeId === t.id ? "true" : "false");
      const sw = document.createElement("span");
      sw.className = "onb-theme-swatch";
      sw.style.background = t.accent || "#e88235";
      const tx = document.createElement("span");
      tx.textContent = t.name;
      btn.append(sw, tx);
      btn.addEventListener("click", () => {
        state.themeId = t.id;
        document.documentElement.style.setProperty("--bg", t.bg);
        document.documentElement.style.setProperty("--panel", t.panel);
        document.documentElement.style.setProperty("--accent", t.accent);
        document.documentElement.style.setProperty("--text", t.text);
        grid.querySelectorAll(".onb-theme-pill").forEach((c) => {
          c.setAttribute("aria-pressed", c === btn ? "true" : "false");
        });
      });
      grid.appendChild(btn);
    });
  }

  async function pollBenchmarks() {
    if (state.benchPollTimer) { clearTimeout(state.benchPollTimer); state.benchPollTimer = null; }
    try {
      const d = await (await fetch("/nadia/ui/onboarding/benchmarks")).json();
      const badge = $("onbBenchStatusBadge");
      const barWrap = $("onbBenchBarWrap");
      const bar = $("onbBenchBar");
      const detail = $("onbBenchDetail");
      if (d.status === "running") {
        if (badge) { badge.textContent = "Running…"; badge.className = "mini-badge warn"; }
        if (barWrap) barWrap.classList.remove("hidden");
        if (bar) bar.style.width = `${Math.max(5, Number(d.progress_pct || 0))}%`;
        if (detail) detail.textContent = d.detail || "Benchmarking…";
        state.benchPollTimer = setTimeout(pollBenchmarks, 2000);
      } else if (d.status === "completed" && d.results) {
        if (badge) { badge.textContent = "Complete"; badge.className = "mini-badge ok"; }
        if (barWrap) barWrap.classList.remove("hidden");
        if (bar) bar.style.width = "100%";
        if (detail) detail.textContent = `Recommended winner: ${d.results.recommended_model_id || "—"}`;
        renderBenchResults(d.results);
        loadPlan({ keepStep: true });
      } else if (d.status === "failed") {
        if (badge) { badge.textContent = "Failed"; badge.className = "mini-badge err"; }
        if (detail) detail.textContent = d.error || "Benchmark failed.";
      }
    } catch (_) {}
  }

  async function loadPlan({ keepStep = false } = {}) {
    try {
      const q = `?workload=${encodeURIComponent(state.workload)}&reserve_gb=${encodeURIComponent(state.reserveGb)}`;
      const resp = await fetch(`/nadia/ui/onboarding/plan${q}`);
      if (!resp.ok) return;
      const d = await resp.json();
      state.planData = d;
      const plan = d.rescue_plan || {};
      const wlDef = d.workload_defaults || {};
      const pr = d.prefs || {};
      state.defaultSvcReserveGb = Number(wlDef.with_services_reserve_gb || 4.0);

      const hwSummary = $("onbHardwareSummary");
      if (hwSummary) {
        hwSummary.textContent =
          `Detected: ${plan.total_ram_gb || "?"} GB RAM (${plan.ram_tier || "auto"}) · ` +
          `Safe model budget: ${wlDef.effective_model_budget_gb || "?"} GB · ` +
          `Recommended: ${plan.recommended_model || "gemma-4-e2b"}`;
      }
      const bBadge = $("onbBudgetBadge");
      if (bBadge) bBadge.textContent = `Model budget: ${wlDef.effective_model_budget_gb || "?"} GB`;
      const bNote = $("onbBudgetNote");
      if (bNote) bNote.textContent = plan.rationale || "";

      const cmdBox = $("onbServeOnlyCmd");
      if (cmdBox) cmdBox.textContent = plan.serve_only_cmd || "";
      const scriptBox = $("onbInstallerScript");
      if (scriptBox) scriptBox.textContent = `Installer script: ${plan.installer_script || ""}`;

      if (!keepStep) {
        state.workload = pr.workload_profile || "llm_only";
        state.reserveGb = Number(pr.reserve_ram_gb || 0);
        state.runMode = pr.run_mode || "full_simple";
        state.mascotId = pr.mascot_id || "shiba-default";
        state.personaName = pr.persona_name || "Mochi";
        state.themeId = pr.theme_id || "pumpkin-spice-mochi";
        state.learningMode = pr.learning_mode || "ask";
        selectLearningMode(state.learningMode);
        setPressed($("onbTogWebCache"), pr.web_cache_enabled !== false);
        setPressed($("onbTogFeedback"), Boolean(pr.capture_local_feedback));
        setPressed($("onbTogTools"), Boolean(pr.adaptive_tool_promotion));
        setPressed($("onbTogIdle"), Boolean(pr.allow_idle_consolidation));
        selectRunMode(state.runMode);
        showStep(1);
      }

      renderSuggestedAgents(d.suggested_agents || []);
      renderModels(d.models || []);
      renderMascots(d.mascots || []);
      renderThemes(d.themes || []);
      if (d.eval_results) renderBenchResults(d.eval_results);
      updateReservePills();
    } catch (_err) {
      const hwSummary = $("onbHardwareSummary");
      if (hwSummary) hwSummary.textContent = "Could not load hardware plan right now.";
    }
  }

  async function openOnboarding() {
    const modal = $("onboardingModal");
    if (!modal) return;
    await loadPlan({ keepStep: false });
    modal.classList.remove("hidden");
    const backdrop = $("drawerBackdrop");
    if (backdrop) backdrop.classList.remove("hidden");
  }

  function closeOnboarding() {
    if (state.benchPollTimer) { clearTimeout(state.benchPollTimer); state.benchPollTimer = null; }
    const modal = $("onboardingModal");
    if (modal) modal.classList.add("hidden");
    const backdrop = $("drawerBackdrop");
    const anyOtherOpen = ["drawer", "settingsDrawer", "chatsDrawer", "toolsDrawer", "widgetExpandDrawer"]
      .some((id) => $(id) && !$(id).classList.contains("hidden"));
    if (backdrop && !anyOtherOpen) backdrop.classList.add("hidden");
  }

  function toggleBtn(id) {
    const el = $(id);
    if (!el) return;
    el.addEventListener("click", () => {
      setPressed(el, el.getAttribute("aria-pressed") !== "true");
    });
  }

  function bind() {
    const btnOpen = $("btnOpenOnboarding");
    if (btnOpen) btnOpen.addEventListener("click", openOnboarding);
    const btnClose = $("btnCloseOnboarding");
    if (btnClose) btnClose.addEventListener("click", closeOnboarding);

    document.querySelectorAll("#onbStepper .onb-step-pill").forEach((b) => {
      b.addEventListener("click", () => showStep(Number(b.dataset.onbStep)));
    });
    const backBtn = $("btnOnbBack");
    if (backBtn) backBtn.addEventListener("click", () => showStep(state.step - 1));
    const nextBtn = $("btnOnbNext");
    if (nextBtn) nextBtn.addEventListener("click", () => showStep(state.step + 1));

    document.querySelectorAll("#onboardingRoleGrid .onb-role-card").forEach((card) => {
      card.addEventListener("click", () => {
        selectWorkloadCard(card.dataset.role || "companion", card.dataset.workload || "");
      });
    });
    document.querySelectorAll("#onbReservePills button[data-reserve-gb]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.reserveGb = Number(btn.dataset.reserveGb || 2);
        updateReservePills();
        loadPlan({ keepStep: true });
      });
    });
    document.querySelectorAll("#onbRunModeGrid .onb-role-card").forEach((card) => {
      card.addEventListener("click", () => selectRunMode(card.dataset.runMode || "full_simple"));
    });
    document.querySelectorAll("#onbLearningSeg .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => selectLearningMode(btn.dataset.learnMode || "ask"));
    });

    const btnRunBench = $("btnOnbRunBenchmarks");
    if (btnRunBench) {
      btnRunBench.addEventListener("click", async () => {
        btnRunBench.disabled = true;
        try {
          await fetch("/nadia/ui/onboarding/run-benchmarks", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              workload_profile: state.workload,
              reserve_ram_gb: state.reserveGb,
              max_models: 3,
            }),
          });
          await pollBenchmarks();
        } finally {
          btnRunBench.disabled = false;
        }
      });
    }
    const btnSkipBench = $("btnOnbSkipBenchmarks");
    if (btnSkipBench) btnSkipBench.addEventListener("click", () => showStep(4));

    toggleBtn("onbTogWebCache");
    toggleBtn("onbTogFeedback");
    toggleBtn("onbTogTools");
    toggleBtn("onbTogIdle");

    const btnPair = $("btnOnbPairRemote");
    if (btnPair) {
      btnPair.addEventListener("click", async () => {
        const status = $("onbRemoteStatus");
        const inp = $("inpOnbPairUri");
        if (!window.NadiaClientBridge || !inp) return;
        try {
          if (status) status.textContent = "Verifying host…";
          await window.NadiaClientBridge.pairFromUri(inp.value);
          if (status) status.textContent = "Connected! Click Finish Setup below.";
          inp.value = "";
        } catch (err) {
          if (status) status.textContent = String(err && err.message ? err.message : err);
        }
      });
    }

    const btnFinish = $("btnFinishOnboarding");
    if (btnFinish) {
      btnFinish.addEventListener("click", async () => {
        const status = $("onbStatus");
        btnFinish.disabled = true;
        try {
          const payload = {
            deployment_role: state.role === "remote_client"
              ? "remote_client"
              : (state.runMode === "serve" ? "rescue_serve_only" : "companion"),
            workload_profile: state.workload,
            reserve_ram_gb: state.reserveGb,
            run_mode: state.runMode,
            selected_model: state.selectedModel,
            optimal_ctx: state.optimalCtx,
            optimal_kv: state.optimalKv,
            mascot_id: state.mascotId,
            persona_name: state.personaName,
            theme_id: state.themeId,
            enable_agents: Array.from(state.enabledAgents),
            learning_mode: state.learningMode,
            web_cache_enabled: $("onbTogWebCache")?.getAttribute("aria-pressed") === "true",
            capture_local_feedback: $("onbTogFeedback")?.getAttribute("aria-pressed") === "true",
            adaptive_tool_promotion: $("onbTogTools")?.getAttribute("aria-pressed") === "true",
            allow_idle_consolidation: $("onbTogIdle")?.getAttribute("aria-pressed") === "true",
          };
          const resp = await fetch("/nadia/ui/onboarding/complete", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          if (resp.ok) {
            const uiMode = (state.runMode === "full_pro" || state.runMode === "headless") ? "pro" : "simple";
            if (window.NadiaModernUX) {
              window.NadiaModernUX.applyUiMode(uiMode);
              window.NadiaModernUX.refreshMemoryBadge();
            }
            closeOnboarding();
            window.location.href = "/ui?no_welcome=1";
          } else if (status) {
            status.textContent = "Could not save setup choices.";
          }
        } catch (err) {
          if (status) status.textContent = String(err && err.message ? err.message : err);
        } finally {
          btnFinish.disabled = false;
        }
      });
    }

    const btnCopyCmd = $("btnOnbCopyCmd");
    if (btnCopyCmd) {
      btnCopyCmd.addEventListener("click", async () => {
        const txt = ($("onbServeOnlyCmd")?.textContent || "").trim();
        if (!txt || !navigator.clipboard) return;
        await navigator.clipboard.writeText(txt);
        btnCopyCmd.textContent = "Copied!";
        setTimeout(() => { btnCopyCmd.textContent = "Copy Command"; }, 1800);
      });
    }

    const qp = new URLSearchParams(window.location.search);
    if (qp.get("welcome") === "1") {
      openOnboarding();
    } else if (
      qp.get("no_welcome") !== "1"
      && !qp.get("view")
      && !qp.get("settings")
      && !qp.get("customize")
    ) {
      fetch("/nadia/ui/onboarding/plan")
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d && d.prefs && d.prefs.onboarding_completed === false) {
            openOnboarding();
          }
        })
        .catch(() => {});
    }
  }

  window.NadiaOnboarding = { open: openOnboarding, close: closeOnboarding, loadPlan, showStep };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bind);
  } else {
    bind();
  }
})();
