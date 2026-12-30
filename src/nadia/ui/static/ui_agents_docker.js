/**
 * Dedicated Agents (Phase 10) & Self-Hosted Docker Services Monitor (Phase 11) UI views.
 * Supports both Simple (non-technical) and Pro modes via data-simple-only / data-pro-only.
 */
window.NadiaAgentsDocker = (() => {
  const $ = (id) => document.getElementById(id);

  const _mascotPreviewCache = new Map();
  let _activeSpecGroup = "all";

  async function drawSpecialistMascot(canvas, packId) {
    if (!canvas || !packId) return;
    let pack = _mascotPreviewCache.get(packId);
    if (!pack) {
      try {
        const r = await fetch(`/nadia/ui/mascots/${encodeURIComponent(packId)}`);
        if (!r.ok) return;
        pack = await r.json();
        _mascotPreviewCache.set(packId, pack);
      } catch (_) {
        return;
      }
    }
    const grid = pack && pack.pixel_grid;
    const frame = grid && grid.frames && grid.frames.idle && grid.frames.idle[0];
    if (!frame) return;
    const w = grid.width || 28;
    const h = grid.height || 28;
    const pal = grid.palette || {};
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const sx = canvas.width / w;
    const sy = canvas.height / h;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.imageSmoothingEnabled = false;
    for (let y = 0; y < frame.length; y += 1) {
      const row = frame[y];
      for (let x = 0; x < row.length; x += 1) {
        const col = pal[row[x]];
        if (!col || col === "transparent") continue;
        ctx.fillStyle = col;
        ctx.fillRect(Math.floor(x * sx), Math.floor(y * sy), Math.ceil(sx), Math.ceil(sy));
      }
    }
  }

  async function loadSpecialistCatalog({ onSelectAgent, group } = {}) {
    const grid = $("specialistCatalogGrid");
    if (!grid) return;
    if (group) _activeSpecGroup = group;
    const filters = $("specialistGroupFilters");
    if (filters && !filters.dataset.wired) {
      filters.dataset.wired = "1";
      filters.querySelectorAll("button[data-sp-group]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const g = btn.dataset.spGroup || "all";
          filters.querySelectorAll("button[data-sp-group]").forEach((b) => {
            b.setAttribute("aria-pressed", b === btn ? "true" : "false");
          });
          loadSpecialistCatalog({ onSelectAgent, group: g });
        });
      });
    }
    try {
      const q = _activeSpecGroup && _activeSpecGroup !== "all"
        ? `?group=${encodeURIComponent(_activeSpecGroup)}`
        : "";
      const data = await (await fetch(`/nadia/ui/agents/catalog${q}`)).json();
      const specs = data.specialists || [];
      const badge = $("specialistCountBadge");
      if (badge) badge.textContent = `${specs.length} shown`;
      grid.textContent = "";
      specs.forEach((s) => {
        const card = document.createElement("div");
        card.className = "specialist-card";

        const head = document.createElement("div");
        head.className = "specialist-head";
        const cvs = document.createElement("canvas");
        cvs.width = 56;
        cvs.height = 56;
        cvs.className = "specialist-canvas";
        cvs.setAttribute("aria-label", `${s.name} mascot`);

        const meta = document.createElement("div");
        meta.className = "specialist-body";
        const ti = document.createElement("div");
        ti.className = "specialist-title";
        ti.textContent = s.name;
        const sub = document.createElement("div");
        sub.className = "specialist-sub";
        sub.textContent = s.group_label;
        const proId = document.createElement("div");
        proId.className = "specialist-sub";
        proId.setAttribute("data-pro-only", "1");
        proId.textContent = `${s.id} · ${(s.allowed_tools || []).length} tools · ${s.mascot_id}`;
        meta.append(ti, sub, proId);
        head.append(cvs, meta);

        const tag = document.createElement("div");
        tag.className = "connector-desc";
        tag.textContent = s.tagline;

        const acts = document.createElement("div");
        acts.className = "connector-actions";
        if (s.installed) {
          const useBtn = document.createElement("button");
          useBtn.type = "button";
          useBtn.className = "pill-btn primary-soft";
          useBtn.textContent = "Use in Chat";
          useBtn.addEventListener("click", () => {
            if (onSelectAgent) onSelectAgent(s);
          });
          const instBadge = document.createElement("span");
          instBadge.className = "mini-badge ok";
          instBadge.textContent = "Enabled ✓";
          acts.append(useBtn, instBadge);
        } else {
          const enBtn = document.createElement("button");
          enBtn.type = "button";
          enBtn.className = "pill-btn primary-soft";
          enBtn.textContent = s.side_agents && s.side_agents.length ? "Enable (+Side)" : "Enable";
          enBtn.addEventListener("click", async () => {
            enBtn.disabled = true;
            enBtn.textContent = "Enabling…";
            await fetch(`/nadia/ui/agents/catalog/${encodeURIComponent(s.id)}/install`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ include_side_agents: true }),
            });
            await loadAgentsView({ onSelectAgent });
          });
          acts.appendChild(enBtn);
        }
        card.append(head, tag, acts);
        grid.appendChild(card);
        drawSpecialistMascot(cvs, s.mascot_id);
      });
    } catch (_) {
      grid.textContent = "Could not load specialist library.";
    }
  }

  async function loadAgentsView({ onSelectAgent } = {}) {
    loadSpecialistCatalog({ onSelectAgent });
    const box = $("viewAgentsList");
    if (!box) return;
    box.textContent = "Loading assistants…";
    try {
      const data = await (await fetch("/nadia/ui/agents")).json();
      const agents = data.agents || [];
      box.textContent = "";
      if (!agents.length) {
        const empty = document.createElement("p");
        empty.className = "hint";
        empty.textContent = "No assistants yet. Create one above or ask Mochi in chat!";
        box.appendChild(empty);
        return;
      }
      agents.forEach((a) => {
        const card = document.createElement("div");
        card.className = "connector-card";
        const head = document.createElement("div");
        head.className = "connector-head";
        const ti = document.createElement("div");
        ti.className = "connector-title";
        ti.appendChild(document.createTextNode(a.name));
        const idSpan = document.createElement("span");
        idSpan.setAttribute("data-pro-only", "1");
        idSpan.textContent = ` (${a.id})`;
        ti.appendChild(idSpan);

        const badges = document.createElement("div");
        badges.className = "connector-badges";
        [
          { lbl: a.enabled ? "Enabled" : "Disabled", pro: false },
          { lbl: `${a.voice_gender || "female"} voice`, pro: false },
          { lbl: `${(a.allowed_tools || []).length} tools`, pro: true },
          { lbl: a.allow_writes ? "Writes On" : "Read-Only", pro: true },
        ].forEach(({ lbl, pro }) => {
          const b = document.createElement("span");
          b.className = "mini-badge";
          if (pro) b.setAttribute("data-pro-only", "1");
          b.textContent = lbl;
          badges.appendChild(b);
        });
        head.appendChild(ti);
        head.appendChild(badges);

        const desc = document.createElement("div");
        desc.className = "connector-desc";
        desc.textContent = a.description || (a.system_prompt || "").slice(0, 140);

        const acts = document.createElement("div");
        acts.className = "connector-actions";
        const useBtn = document.createElement("button");
        useBtn.type = "button";
        useBtn.className = "pill-btn primary-soft";
        useBtn.textContent = "Use in Chat";
        useBtn.addEventListener("click", () => {
          if (onSelectAgent) onSelectAgent(a);
        });
        const togBtn = document.createElement("button");
        togBtn.type = "button";
        togBtn.className = "pill-btn";
        togBtn.textContent = a.enabled ? "Disable" : "Enable";
        togBtn.addEventListener("click", async () => {
          await fetch(`/nadia/ui/agents/${encodeURIComponent(a.id)}/toggle`, { method: "POST" });
          loadAgentsView({ onSelectAgent });
        });
        const cloneBtn = document.createElement("button");
        cloneBtn.type = "button";
        cloneBtn.className = "pill-btn";
        cloneBtn.setAttribute("data-pro-only", "1");
        cloneBtn.textContent = "Clone";
        cloneBtn.addEventListener("click", async () => {
          const newId = `${a.id}-${Math.floor(Math.random() * 900 + 100)}`;
          await fetch(`/nadia/ui/agents/${encodeURIComponent(a.id)}/clone`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ new_id: newId, new_name: `${a.name} Copy` }),
          });
          loadAgentsView({ onSelectAgent });
        });
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "pill-btn danger-soft";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          await fetch(`/nadia/ui/agents/${encodeURIComponent(a.id)}`, { method: "DELETE" });
          loadAgentsView({ onSelectAgent });
        });
        acts.append(useBtn, togBtn, cloneBtn, delBtn);
        card.append(head, desc, acts);
        box.appendChild(card);
      });
    } catch (_) {
      box.textContent = "Could not load assistants.";
    }
  }

  function showSimpleGuide(title, pathText, steps) {
    const card = $("dockerSimpleGuide");
    const ti = $("dockerSimpleGuideTitle");
    const pa = $("dockerSimpleGuidePath");
    const list = $("dockerSimpleGuideSteps");
    if (!card || !list) return;
    if (ti) ti.textContent = title || "Setup Steps";
    if (pa) pa.textContent = pathText || "";
    list.textContent = "";
    (steps || []).forEach((step) => {
      const li = document.createElement("li");
      li.textContent = String(step);
      list.appendChild(li);
    });
    card.classList.remove("hidden");
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function armConfirm(btn, confirmLabel, onConfirmed) {
    let armedTimer = null;
    const origLabel = btn.textContent;
    btn.addEventListener("click", async () => {
      if (btn.dataset.armed === "1") {
        btn.dataset.armed = "0";
        if (armedTimer) clearTimeout(armedTimer);
        btn.textContent = origLabel;
        btn.classList.remove("danger-outline");
        await onConfirmed();
        return;
      }
      btn.dataset.armed = "1";
      btn.textContent = confirmLabel;
      btn.classList.add("danger-outline");
      armedTimer = setTimeout(() => {
        btn.dataset.armed = "0";
        btn.textContent = origLabel;
        btn.classList.remove("danger-outline");
      }, 8000);
    });
  }

  async function loadDockerView({ onAskChat } = {}) {
    const statusBadge = $("dockerStatusBadge");
    const simpleStatus = $("dockerSimpleStatus");
    const simpleRunning = $("dockerSimpleRunning");
    const cBox = $("dockerContainersList");
    const catBox = $("dockerCatalogList");
    const outBox = $("dockerDetailOut");
    if (!catBox) return;

    let dockerRunning = false;
    try {
      const res = await (await fetch("/nadia/ui/docker/containers")).json();
      const dk = res.docker || {};
      dockerRunning = Boolean(dk.running);
      if (statusBadge) {
        statusBadge.textContent = dk.running
          ? `Docker ${dk.server_version || ""} running`
          : "Docker offline";
        statusBadge.classList.toggle("ok", Boolean(dk.running));
        statusBadge.classList.toggle("cold", !dk.running);
      }
      if (simpleStatus) {
        simpleStatus.textContent = dk.running
          ? "Ready! You can manage your home apps below or ask Mochi to explain any app."
          : "Docker is not installed or running yet. You can still browse apps, ask Mochi to explain them, or prepare a setup checklist.";
      }
      const containers = res.containers || [];
      if (cBox) {
        cBox.textContent = "";
        if (!containers.length) {
          const hint = document.createElement("p");
          hint.className = "hint";
          hint.textContent = dk.message || "No containers found.";
          cBox.appendChild(hint);
        } else {
          containers.forEach((c) => {
            const card = document.createElement("div");
            card.className = "connector-card";
            const head = document.createElement("div");
            head.className = "connector-head";
            const ti = document.createElement("div");
            ti.className = "connector-title";
            ti.textContent = `${c.name} (${c.state})`;
            const meta = document.createElement("span");
            meta.className = "mini-badge";
            meta.textContent = `CPU ${c.cpu} · ${c.mem}`;
            head.append(ti, meta);
            const desc = document.createElement("div");
            desc.className = "connector-desc";
            desc.textContent = `${c.image} · ${c.ports || "no exposed ports"}`;
            const acts = document.createElement("div");
            acts.className = "connector-actions";
            ["start", "stop", "restart"].forEach((act) => {
              const btn = document.createElement("button");
              btn.type = "button";
              btn.className = "pill-btn";
              btn.textContent = act[0].toUpperCase() + act.slice(1);
              btn.addEventListener("click", async () => {
                const r = await (await fetch("/nadia/ui/docker/action", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ action: act, target: c.name, confirm: true }),
                })).json();
                if (outBox) outBox.textContent = r.output || r.error || JSON.stringify(r);
                loadDockerView({ onAskChat });
              });
              acts.appendChild(btn);
            });
            const logsBtn = document.createElement("button");
            logsBtn.type = "button";
            logsBtn.className = "pill-btn";
            logsBtn.textContent = "Logs";
            logsBtn.addEventListener("click", async () => {
              const r = await (await fetch(`/nadia/ui/docker/containers/${encodeURIComponent(c.name)}/logs`)).json();
              if (outBox) outBox.textContent = r.logs || r.error || "(empty)";
            });
            acts.appendChild(logsBtn);
            card.append(head, desc, acts);
            cBox.appendChild(card);
          });
        }
      }
      if (simpleRunning) {
        simpleRunning.textContent = "";
        simpleRunning.classList.toggle("hidden", !containers.length);
        containers.forEach((c) => {
          const card = document.createElement("div");
          card.className = "connector-card";
          const head = document.createElement("div");
          head.className = "connector-head";
          const ti = document.createElement("div");
          ti.className = "connector-title";
          ti.textContent = c.name;
          const badge = document.createElement("span");
          badge.className = "mini-badge " + (String(c.state).toLowerCase() === "running" ? "ok" : "cold");
          badge.textContent = String(c.state).toLowerCase() === "running" ? "Running" : "Stopped";
          head.append(ti, badge);
          const acts = document.createElement("div");
          acts.className = "connector-actions";
          const isRunning = String(c.state).toLowerCase() === "running";
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "pill-btn";
          btn.textContent = isRunning ? "Stop" : "Start";
          btn.addEventListener("click", async () => {
            await fetch("/nadia/ui/docker/action", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: isRunning ? "stop" : "start", target: c.name, confirm: true }),
            });
            loadDockerView({ onAskChat });
          });
          acts.appendChild(btn);
          card.append(head, acts);
          simpleRunning.appendChild(card);
        });
      }
    } catch (_) {
      if (cBox) cBox.textContent = "Could not query Docker status.";
      if (simpleStatus) simpleStatus.textContent = "Could not check app runner status right now.";
    }

    try {
      const data = await (await fetch("/nadia/ui/docker/catalog")).json();
      catBox.textContent = "";
      (data.services || []).forEach((s) => {
        const card = document.createElement("div");
        card.className = "connector-card";
        const head = document.createElement("div");
        head.className = "connector-head";
        const ti = document.createElement("div");
        ti.className = "connector-title";
        ti.textContent = `${s.name} · ${s.category}`;
        const badges = document.createElement("div");
        badges.className = "connector-badges";

        const simpleBadge = document.createElement("span");
        simpleBadge.className = "mini-badge " + (s.fit && s.fit.verdict === "tight" ? "cold" : "ok");
        simpleBadge.setAttribute("data-simple-only", "1");
        simpleBadge.textContent = s.fit && s.fit.verdict === "tight" ? "Needs more RAM" : "Fits this PC ✓";

        const proBadge = document.createElement("span");
        proBadge.className = "mini-badge";
        proBadge.setAttribute("data-pro-only", "1");
        proBadge.textContent = `~${s.min_ram_mb} MB · ${s.fit ? s.fit.verdict : "ok"}`;

        badges.append(simpleBadge, proBadge);
        head.append(ti, badges);
        const desc = document.createElement("div");
        desc.className = "connector-desc";
        desc.textContent = s.what_it_does;
        const acts = document.createElement("div");
        acts.className = "connector-actions";

        const runBtn = document.createElement("button");
        runBtn.type = "button";
        runBtn.className = "pill-btn primary-soft";
        runBtn.setAttribute("data-simple-only", "1");
        runBtn.textContent = "Run App";
        if (!dockerRunning) {
          runBtn.addEventListener("click", () => {
            showSimpleGuide(
              `Start Docker first to run ${s.name}`,
              "Docker is currently offline on this computer.",
              [
                "Install or open Docker Desktop (Windows/macOS) or Docker Engine (Linux).",
                "Wait until Docker finishes starting, then click Refresh at the top right.",
                `Come back and click "Run App" on ${s.name} to launch it safely on your PC.`,
              ],
            );
          });
        } else {
          armConfirm(runBtn, "Confirm Run?", async () => {
            runBtn.disabled = true;
            runBtn.textContent = "Starting…";
            const r = await (await fetch("/nadia/ui/docker/action", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: "up", target: s.id, confirm: true, auto_draft: true }),
            })).json();
            runBtn.disabled = false;
            runBtn.textContent = "Run App";
            if (r.ok) {
              showSimpleGuide(
                `${s.name} is starting!`,
                r.compose_path ? `Setup file: ${r.compose_path}` : "",
                s.manual_setup_steps || ["Give it a moment to download, then open its local link."],
              );
            } else {
              showSimpleGuide(
                `Could not start ${s.name}`,
                String(r.error || r.output || "Docker returned an error."),
                ["Check that Docker is running and port is free, or switch to Pro mode to inspect logs."],
              );
            }
            loadDockerView({ onAskChat });
          });
        }

        const explainBtn = document.createElement("button");
        explainBtn.type = "button";
        explainBtn.className = "pill-btn";
        explainBtn.setAttribute("data-simple-only", "1");
        explainBtn.textContent = "Explain & Guide Me";
        explainBtn.addEventListener("click", () => {
          if (onAskChat) {
            onAskChat(`Explain what ${s.name} does in plain English and walk me through setting it up safely step by step.`);
          }
        });

        const simplePrepBtn = document.createElement("button");
        simplePrepBtn.type = "button";
        simplePrepBtn.className = "pill-btn";
        simplePrepBtn.setAttribute("data-simple-only", "1");
        simplePrepBtn.textContent = "Prepare Setup File";
        simplePrepBtn.addEventListener("click", async () => {
          const r = await (await fetch("/nadia/ui/docker/draft", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ service_id: s.id }),
          })).json();
          showSimpleGuide(
            `${s.name} Setup Checklist`,
            r.compose_path ? `Saved safe setup file at: ${r.compose_path}` : "",
            r.manual_setup_steps || ["Open your Docker app and start this prepared file."],
          );
        });

        const deployBtn = document.createElement("button");
        deployBtn.type = "button";
        deployBtn.className = "pill-btn primary-soft";
        deployBtn.setAttribute("data-pro-only", "1");
        deployBtn.textContent = "Deploy (Up)";
        armConfirm(deployBtn, "Confirm Up?", async () => {
          const r = await (await fetch("/nadia/ui/docker/action", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "up", target: s.id, confirm: true, auto_draft: true }),
          })).json();
          if (outBox) {
            outBox.textContent = r.ok
              ? `Deployed ${s.id}${r.auto_drafted ? " (auto-drafted compose)" : ""}\n${r.compose_path || ""}\n\n${r.output || ""}`
              : `Error deploying ${s.id}: ${r.error || r.output || JSON.stringify(r)}`;
          }
          loadDockerView({ onAskChat });
        });

        const downBtn = document.createElement("button");
        downBtn.type = "button";
        downBtn.className = "pill-btn";
        downBtn.setAttribute("data-pro-only", "1");
        downBtn.textContent = "Down";
        armConfirm(downBtn, "Confirm Down?", async () => {
          const r = await (await fetch("/nadia/ui/docker/action", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "down", target: s.id, confirm: true }),
          })).json();
          if (outBox) {
            outBox.textContent = r.ok
              ? `Stopped stack ${s.id}\n\n${r.output || ""}`
              : `Error stopping ${s.id}: ${r.error || r.output || JSON.stringify(r)}`;
          }
          loadDockerView({ onAskChat });
        });

        const draftBtn = document.createElement("button");
        draftBtn.type = "button";
        draftBtn.className = "pill-btn";
        draftBtn.setAttribute("data-pro-only", "1");
        draftBtn.textContent = "Draft Compose";
        draftBtn.addEventListener("click", async () => {
          const r = await (await fetch("/nadia/ui/docker/draft", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ service_id: s.id }),
          })).json();
          if (outBox) {
            outBox.textContent = `Drafted: ${r.compose_path}\n\nManual steps:\n${(r.manual_setup_steps || []).map((x, i) => `${i + 1}. ${x}`).join("\n")}\n\n${r.content || ""}`;
          }
        });
        const expBtn = document.createElement("button");
        expBtn.type = "button";
        expBtn.className = "pill-btn";
        expBtn.setAttribute("data-pro-only", "1");
        expBtn.textContent = "Exposure Guide";
        expBtn.addEventListener("click", async () => {
          const g = await (await fetch(`/nadia/ui/docker/exposure-guide?service=${encodeURIComponent(s.id)}`)).json();
          if (outBox) {
            outBox.textContent = `WARNING: ${g.warning}\n\n` + (g.options || []).map((o) => `${o.title} (${o.binding})\n  ${o.summary}`).join("\n\n");
          }
        });
        acts.append(runBtn, explainBtn, simplePrepBtn, deployBtn, downBtn, draftBtn, expBtn);
        card.append(head, desc, acts);
        catBox.appendChild(card);
      });
    } catch (_) {
      catBox.textContent = "Could not load service catalog.";
    }
  }

  return { loadAgentsView, loadDockerView };
})();
