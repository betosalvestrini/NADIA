/* Phase 20A Zero-CLI Visual First-Run Setup Wizard
 * Strictly DOM-safe text rendering, zero CDNs, zero legacy checkboxes.
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);

  const state = {
    role: "companion",
    learningMode: "ask",
    rescuePlan: null,
  };

  function setPressed(btn, val) {
    if (btn) btn.setAttribute("aria-pressed", val ? "true" : "false");
  }

  function selectRole(role) {
    state.role = role;
    document.querySelectorAll("#onboardingRoleGrid .onb-role-card").forEach((card) => {
      setPressed(card, card.dataset.role === role);
    });
    const rescueBox = $("onbRescueBox");
    const remoteBox = $("onbRemoteBox");
    if (rescueBox) rescueBox.classList.toggle("hidden", role !== "rescue_serve_only");
    if (remoteBox) remoteBox.classList.toggle("hidden", role !== "remote_client");
  }

  function selectLearningMode(mode) {
    state.learningMode = mode;
    document.querySelectorAll("#onbLearningSeg .seg-btn").forEach((btn) => {
      setPressed(btn, btn.dataset.learnMode === mode);
    });
  }

  async function loadPlan() {
    try {
      const resp = await fetch("/nadia/ui/onboarding/plan");
      if (!resp.ok) return;
      const d = await resp.json();
      const plan = d.rescue_plan || {};
      const pr = d.prefs || {};
      state.rescuePlan = plan;

      const hwSummary = $("onbHardwareSummary");
      if (hwSummary) {
        hwSummary.textContent =
          `Detected: ${plan.total_ram_gb || "?"} GB RAM (${plan.ram_tier || "auto"}) · ` +
          `Recommended model: ${plan.recommended_model || "gemma-4-e2b"} — ${plan.rationale || ""}`;
      }
      const cmdBox = $("onbServeOnlyCmd");
      if (cmdBox) cmdBox.textContent = plan.serve_only_cmd || "";
      const scriptBox = $("onbInstallerScript");
      if (scriptBox) scriptBox.textContent = `Installer script: ${plan.installer_script || ""}`;

      selectRole(pr.deployment_role || "companion");
      selectLearningMode(pr.learning_mode || "ask");
      setPressed($("onbTogWebCache"), pr.web_cache_enabled !== false);
      setPressed($("onbTogFeedback"), Boolean(pr.capture_local_feedback));
      setPressed($("onbTogTools"), Boolean(pr.adaptive_tool_promotion));
      setPressed($("onbTogIdle"), Boolean(pr.allow_idle_consolidation));
    } catch (_err) {
      const hwSummary = $("onbHardwareSummary");
      if (hwSummary) hwSummary.textContent = "Could not load hardware plan right now.";
    }
  }

  async function openOnboarding() {
    const modal = $("onboardingModal");
    if (!modal) return;
    await loadPlan();
    modal.classList.remove("hidden");
    const backdrop = $("drawerBackdrop");
    if (backdrop) backdrop.classList.remove("hidden");
  }

  function closeOnboarding() {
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

    document.querySelectorAll("#onboardingRoleGrid .onb-role-card").forEach((card) => {
      card.addEventListener("click", () => selectRole(card.dataset.role || "companion"));
    });
    document.querySelectorAll("#onbLearningSeg .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => selectLearningMode(btn.dataset.learnMode || "ask"));
    });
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
            deployment_role: state.role,
            learning_mode: state.learningMode,
            ui_mode: "simple",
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
            if (window.NadiaModernUX) {
              window.NadiaModernUX.applyUiMode("simple");
              window.NadiaModernUX.refreshMemoryBadge();
            }
            closeOnboarding();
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
    }
  }

  window.NadiaOnboarding = { open: openOnboarding, close: closeOnboarding, loadPlan };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bind);
  } else {
    bind();
  }
})();
