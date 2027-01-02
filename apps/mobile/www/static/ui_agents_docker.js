/**
 * Dedicated Agents (Phase 10 + Phase 26 Autonomous Tasks, Scheduler, Artifacts & Collapsible UX)
 * & Self-Hosted Docker Services Monitor (Phase 11) UI views.
 * Strictly DOM-safe: createElement and textContent only.
 */
window.NadiaAgentsDocker = (() => {
  const $ = (id) => document.getElementById(id);

  const _mascotPreviewCache = new Map();
  let _activeSpecGroup = "all";
  let _activeTaskFilter = "all";
  let _taskPollTimer = null;
  let _lastOnSelectAgent = null;
  let _lastOnAgentsChanged = null;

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

  function _clear(el) {
    if (!el) return;
    while (el.firstChild) el.removeChild(el.firstChild);
  }

  function _badge(text, cls) {
    const b = document.createElement("span");
    b.className = cls ? `mini-badge ${cls}` : "mini-badge";
    b.textContent = text;
    return b;
  }

  function _buildSpecialistCard(s, { onSelectAgent, onAgentsChanged }) {
    const displayName = (s.persona_name || s.name || s.id).trim();
    const roleLabel = s.persona_name && s.persona_name !== s.name ? s.name : s.group_label;

    const card = document.createElement("div");
    card.className = "specialist-card";

    const head = document.createElement("div");
    head.className = "specialist-head";
    const cvs = document.createElement("canvas");
    cvs.width = 56;
    cvs.height = 56;
    cvs.className = "specialist-canvas";
    cvs.setAttribute("aria-label", `${displayName} mascot`);

    const meta = document.createElement("div");
    meta.className = "specialist-body";
    const ti = document.createElement("div");
    ti.className = "specialist-title";
    ti.textContent = displayName;
    const roleSub = document.createElement("div");
    roleSub.className = "specialist-role-sub";
    roleSub.textContent = roleLabel || "";
    const proId = document.createElement("div");
    proId.className = "specialist-sub";
    proId.setAttribute("data-pro-only", "1");
    proId.textContent = `${s.id} · ${(s.allowed_tools || []).length} tools`;
    meta.append(ti, roleSub, proId);
    head.append(cvs, meta);

    const tag = document.createElement("div");
    tag.className = "connector-desc";
    tag.textContent = s.tagline || s.description || "";

    const acts = document.createElement("div");
    acts.className = "connector-actions";
    if (s.installed) {
      const useBtn = document.createElement("button");
      useBtn.type = "button";
      useBtn.className = "pill-btn primary-soft";
      useBtn.textContent = "New Chat";
      useBtn.addEventListener("click", () => {
        if (onSelectAgent) onSelectAgent(s);
      });
      acts.append(useBtn, _badge("Enabled", "ok"));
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
        await loadAgentsView({ onSelectAgent, onAgentsChanged });
      });
      acts.appendChild(enBtn);
    }
    card.append(head, tag, acts);
    drawSpecialistMascot(cvs, s.mascot_id);
    return card;
  }

  async function loadSpecialistCatalog({ onSelectAgent, onAgentsChanged, group } = {}) {
    const host = $("specialistCatalogGrid");
    if (!host) return;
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
          loadSpecialistCatalog({
            onSelectAgent: _lastOnSelectAgent,
            onAgentsChanged: _lastOnAgentsChanged,
            group: g,
          });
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
      _clear(host);

      const grouped = new Map();
      specs.forEach((s) => {
        const key = s.group_label || s.group || "Specialists";
        if (!grouped.has(key)) grouped.set(key, []);
        grouped.get(key).push(s);
      });

      let groupIdx = 0;
      grouped.forEach((items, label) => {
        const det = document.createElement("details");
        det.className = "specialist-group-details";
        // Expand filtered view, or only the first group when browsing All so the UI stays crisp
        if ((_activeSpecGroup && _activeSpecGroup !== "all") || groupIdx === 0) {
          det.open = true;
        }
        groupIdx += 1;

        const sum = document.createElement("summary");
        sum.className = "specialist-group-summary";
        const sumTitle = document.createElement("span");
        sumTitle.textContent = label;
        const enabledCount = items.filter((x) => x.installed).length;
        const sumBadge = _badge(
          enabledCount ? `${enabledCount}/${items.length} enabled` : `${items.length} available`,
          enabledCount ? "ok" : "",
        );
        sum.append(sumTitle, sumBadge);

        const grid = document.createElement("div");
        grid.className = "specialist-grid";
        items.forEach((s) => {
          grid.appendChild(_buildSpecialistCard(s, { onSelectAgent, onAgentsChanged }));
        });
        det.append(sum, grid);
        host.appendChild(det);
      });
    } catch (_) {
      host.textContent = "Could not load specialist library.";
    }
  }

  function _populateAgentSelect(selectEl, agents) {
    if (!selectEl) return;
    const prev = selectEl.value;
    _clear(selectEl);
    const enabled = agents.filter((a) => a.enabled);
    enabled.forEach((a) => {
      const opt = document.createElement("option");
      opt.value = a.id;
      const dn = a.persona_name || a.name || a.id;
      opt.textContent = a.persona_name && a.persona_name !== a.name ? `${dn} (${a.name})` : dn;
      selectEl.appendChild(opt);
    });
    if (prev && enabled.some((a) => a.id === prev)) {
      selectEl.value = prev;
    }
  }

  function _appendInlineMarkdown(parent, text) {
    const src = String(text || "");
    const tokenRe = /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|`([^`]+)`|\*\*([^*]+)\*\*|\*([^*\n]+)\*|(https?:\/\/[^\s<>[\]()'"`]+)/g;
    let lastIdx = 0;
    let m;
    while ((m = tokenRe.exec(src)) !== null) {
      if (m.index > lastIdx) {
        parent.appendChild(document.createTextNode(src.slice(lastIdx, m.index)));
      }
      if (m[1] && m[2]) {
        const a = document.createElement("a");
        a.className = "chat-link";
        a.href = m[2].replace(/[.,;!?]+$/, "");
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = m[1];
        parent.appendChild(a);
      } else if (m[3]) {
        const code = document.createElement("code");
        code.textContent = m[3];
        parent.appendChild(code);
      } else if (m[4]) {
        const strong = document.createElement("strong");
        strong.textContent = m[4];
        parent.appendChild(strong);
      } else if (m[5]) {
        const em = document.createElement("em");
        em.textContent = m[5];
        parent.appendChild(em);
      } else if (m[6]) {
        const cleanUrl = m[6].replace(/[.,;!?]+$/, "");
        const trail = m[6].slice(cleanUrl.length);
        const a = document.createElement("a");
        a.className = "chat-link";
        a.href = cleanUrl;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = cleanUrl;
        parent.appendChild(a);
        if (trail) parent.appendChild(document.createTextNode(trail));
      }
      lastIdx = tokenRe.lastIndex;
    }
    if (lastIdx < src.length) {
      parent.appendChild(document.createTextNode(src.slice(lastIdx)));
    }
  }

  function renderMarkdownInto(container, markdownText) {
    _clear(container);
    const lines = String(markdownText || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
    let i = 0;
    while (i < lines.length) {
      const raw = lines[i];
      const trimmed = raw.trim();
      if (!trimmed) { i += 1; continue; }

      if (trimmed.startsWith("```")) {
        const codeLines = [];
        i += 1;
        while (i < lines.length && !lines[i].trim().startsWith("```")) {
          codeLines.push(lines[i]);
          i += 1;
        }
        i += 1;
        const pre = document.createElement("pre");
        const code = document.createElement("code");
        code.textContent = codeLines.join("\n");
        pre.appendChild(code);
        container.appendChild(pre);
        continue;
      }

      if (/^[-*_]{3,}$/.test(trimmed)) {
        container.appendChild(document.createElement("hr"));
        i += 1;
        continue;
      }

      if (trimmed.startsWith("### ")) {
        const h = document.createElement("h3");
        _appendInlineMarkdown(h, trimmed.slice(4).trim());
        container.appendChild(h);
        i += 1;
        continue;
      }
      if (trimmed.startsWith("## ")) {
        const h = document.createElement("h2");
        _appendInlineMarkdown(h, trimmed.slice(3).trim());
        container.appendChild(h);
        i += 1;
        continue;
      }
      if (trimmed.startsWith("# ")) {
        const h = document.createElement("h1");
        _appendInlineMarkdown(h, trimmed.slice(2).trim());
        container.appendChild(h);
        i += 1;
        continue;
      }

      if (trimmed.startsWith(">")) {
        const bq = document.createElement("blockquote");
        const qLines = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          qLines.push(lines[i].trim().replace(/^>\s?/, ""));
          i += 1;
        }
        qLines.forEach((ql, idx) => {
          if (idx > 0) bq.appendChild(document.createElement("br"));
          _appendInlineMarkdown(bq, ql);
        });
        container.appendChild(bq);
        continue;
      }

      if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
        const tblRows = [];
        while (i < lines.length && lines[i].trim().startsWith("|") && lines[i].trim().endsWith("|")) {
          const rLine = lines[i].trim();
          if (!/^\|[\s:\-|]+\|$/.test(rLine)) {
            tblRows.push(rLine.slice(1, -1).split("|").map((c) => c.trim()));
          }
          i += 1;
        }
        if (tblRows.length) {
          const tbl = document.createElement("table");
          tblRows.forEach((cells, rIdx) => {
            const tr = document.createElement("tr");
            cells.forEach((cellTxt) => {
              const cell = document.createElement(rIdx === 0 ? "th" : "td");
              _appendInlineMarkdown(cell, cellTxt);
              tr.appendChild(cell);
            });
            tbl.appendChild(tr);
          });
          container.appendChild(tbl);
        }
        continue;
      }

      if (/^[-*+]\s+/.test(trimmed)) {
        const ul = document.createElement("ul");
        while (i < lines.length && /^[-*+]\s+/.test(lines[i].trim())) {
          const li = document.createElement("li");
          _appendInlineMarkdown(li, lines[i].trim().replace(/^[-*+]\s+/, ""));
          ul.appendChild(li);
          i += 1;
        }
        container.appendChild(ul);
        continue;
      }

      if (/^\d+\.\s+/.test(trimmed)) {
        const ol = document.createElement("ol");
        while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
          const li = document.createElement("li");
          _appendInlineMarkdown(li, lines[i].trim().replace(/^\d+\.\s+/, ""));
          ol.appendChild(li);
          i += 1;
        }
        container.appendChild(ol);
        continue;
      }

      const p = document.createElement("p");
      _appendInlineMarkdown(p, trimmed);
      container.appendChild(p);
      i += 1;
    }
  }

  function _wireArtifactModal() {
    const modal = $("artifactPreviewModal");
    if (!modal || modal.dataset.wired) return;
    modal.dataset.wired = "1";
    const closeBtn = $("btnCloseArtifactModal");
    if (closeBtn) closeBtn.addEventListener("click", () => modal.classList.add("hidden"));
    modal.addEventListener("click", (e) => {
      if (e.target === modal) modal.classList.add("hidden");
    });
    const toggleBtn = $("btnArtifactToggleRaw");
    if (toggleBtn) {
      toggleBtn.addEventListener("click", () => {
        const rendered = $("artifactPreviewRendered");
        const raw = $("artifactPreviewBody");
        if (!rendered || !raw) return;
        const showingRaw = !raw.classList.contains("hidden");
        raw.classList.toggle("hidden", showingRaw);
        rendered.classList.toggle("hidden", !showingRaw);
        toggleBtn.textContent = showingRaw ? "Raw" : "Rendered";
      });
    }
    const copyBtn = $("btnArtifactCopy");
    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        const body = $("artifactPreviewBody");
        if (!body) return;
        try {
          await navigator.clipboard.writeText(body.textContent || "");
          copyBtn.textContent = "Copied!";
          setTimeout(() => { copyBtn.textContent = "Copy"; }, 1600);
        } catch (_) {}
      });
    }
  }

  async function openArtifactPreview(artifactId) {
    _wireArtifactModal();
    const modal = $("artifactPreviewModal");
    const titleEl = $("artifactPreviewTitle");
    const metaEl = $("artifactPreviewMeta");
    const bodyEl = $("artifactPreviewBody");
    const renderedEl = $("artifactPreviewRendered");
    const toggleBtn = $("btnArtifactToggleRaw");
    const dlLink = $("lnkArtifactDownload");
    const pdfLink = $("lnkArtifactDownloadPdf");
    if (!modal || !bodyEl) return;
    modal.classList.remove("hidden");
    if (titleEl) titleEl.textContent = "Loading artifact…";
    if (metaEl) metaEl.textContent = "";
    bodyEl.textContent = "";
    if (renderedEl) _clear(renderedEl);
    try {
      const r = await fetch(`/nadia/ui/agents/artifacts/${encodeURIComponent(artifactId)}`);
      if (!r.ok) {
        bodyEl.classList.remove("hidden");
        if (renderedEl) renderedEl.classList.add("hidden");
        bodyEl.textContent = `Could not load artifact (${r.status}).`;
        return;
      }
      const data = await r.json();
      const art = data.artifact || {};
      const content = data.content || "(empty)";
      const isMd = art.kind === "report"
        || art.kind === "markdown"
        || String(art.filename || "").toLowerCase().endsWith(".md");
      if (titleEl) titleEl.textContent = art.title || art.filename || artifactId;
      if (metaEl) {
        metaEl.textContent = `${art.kind || "artifact"} · ${art.filename || ""} · ${art.size_bytes || 0} bytes · agent: ${art.agent_id || "default"}`;
      }
      bodyEl.textContent = content;
      if (isMd && renderedEl) {
        renderMarkdownInto(renderedEl, content);
        renderedEl.classList.remove("hidden");
        bodyEl.classList.add("hidden");
        if (toggleBtn) {
          toggleBtn.classList.remove("hidden");
          toggleBtn.textContent = "Raw";
        }
        if (pdfLink) {
          const stem = String(art.filename || artifactId).replace(/\.[^.]+$/, "");
          pdfLink.href = `/nadia/ui/agents/artifacts/${encodeURIComponent(artifactId)}/pdf`;
          pdfLink.setAttribute("download", `${stem}.pdf`);
          pdfLink.classList.remove("hidden");
        }
      } else {
        bodyEl.classList.remove("hidden");
        if (renderedEl) renderedEl.classList.add("hidden");
        if (toggleBtn) toggleBtn.classList.add("hidden");
        if (pdfLink) pdfLink.classList.add("hidden");
      }
      if (dlLink) {
        dlLink.href = `/nadia/ui/agents/artifacts/${encodeURIComponent(artifactId)}/download`;
        dlLink.setAttribute("download", art.filename || `${artifactId}.txt`);
        dlLink.textContent = isMd ? "Download .md" : "Download";
      }
    } catch (_) {
      bodyEl.classList.remove("hidden");
      if (renderedEl) renderedEl.classList.add("hidden");
      bodyEl.textContent = "Error loading artifact.";
    }
  }

  function _statusBadgeClass(status) {
    if (status === "completed") return "ok";
    if (status === "running" || status === "queued") return "warn";
    if (status === "failed") return "err";
    return "cold";
  }

  function _stopTaskPolling() {
    if (_taskPollTimer) {
      clearTimeout(_taskPollTimer);
      _taskPollTimer = null;
    }
  }

  function _scheduleTaskPollIfNeeded(activeCount) {
    _stopTaskPolling();
    const view = $("viewAgents");
    if (!view || view.classList.contains("hidden")) return;
    if (activeCount > 0) {
      _taskPollTimer = setTimeout(() => {
        loadAgentTasksMonitor();
        loadAgentArtifactsView();
      }, 3000);
    }
  }

  async function loadAgentArtifactsView() {
    const box = $("agentArtifactsList");
    const badge = $("agentArtifactsCountBadge");
    if (!box) return;
    try {
      const data = await (await fetch("/nadia/ui/agents/artifacts?limit=30")).json();
      const items = data.artifacts || [];
      if (badge) badge.textContent = String(items.length);
      _clear(box);
      if (!items.length) {
        const hint = document.createElement("p");
        hint.className = "hint";
        hint.textContent = "No reports or artifacts saved yet. Ask Scout for a research report!";
        box.appendChild(hint);
        return;
      }
      items.forEach((art) => {
        const row = document.createElement("div");
        row.className = "connector-card";
        const head = document.createElement("div");
        head.className = "connector-head";
        const ti = document.createElement("div");
        ti.className = "connector-title";
        ti.textContent = art.title || art.filename;
        head.append(ti, _badge(art.kind || "file", art.kind === "report" ? "ok" : ""));
        const desc = document.createElement("div");
        desc.className = "connector-desc";
        desc.textContent = `${art.filename} · ${art.size_bytes || 0} B · ${art.agent_id || "agent"}`;
        const acts = document.createElement("div");
        acts.className = "connector-actions";
        const viewBtn = document.createElement("button");
        viewBtn.type = "button";
        viewBtn.className = "pill-btn primary-soft";
        viewBtn.textContent = "View";
        viewBtn.addEventListener("click", () => openArtifactPreview(art.id));
        const dl = document.createElement("a");
        dl.className = "pill-btn";
        dl.href = `/nadia/ui/agents/artifacts/${encodeURIComponent(art.id)}/download`;
        dl.setAttribute("download", art.filename || "artifact.txt");
        dl.textContent = "Download";
        acts.append(viewBtn, dl);
        const isMd = art.kind === "report"
          || art.kind === "markdown"
          || String(art.filename || "").toLowerCase().endsWith(".md");
        if (isMd) {
          const pdfBtn = document.createElement("a");
          pdfBtn.className = "pill-btn";
          const stem = String(art.filename || art.id).replace(/\.[^.]+$/, "");
          pdfBtn.href = `/nadia/ui/agents/artifacts/${encodeURIComponent(art.id)}/pdf`;
          pdfBtn.setAttribute("download", `${stem}.pdf`);
          pdfBtn.textContent = "PDF";
          acts.appendChild(pdfBtn);
        }
        row.append(head, desc, acts);
        box.appendChild(row);
      });
    } catch (_) {
      box.textContent = "Could not load artifacts.";
    }
  }

  async function loadAgentTasksMonitor() {
    const box = $("agentTasksList");
    const badge = $("agentTasksCountBadge");
    const navBadge = $("badgeNavAgents");
    if (!box) return;
    _wireTaskControls();
    try {
      const q = _activeTaskFilter && _activeTaskFilter !== "all"
        ? `?status=${encodeURIComponent(_activeTaskFilter)}&limit=30`
        : "?limit=30";
      const data = await (await fetch(`/nadia/ui/agents/tasks${q}`)).json();
      const tasks = data.tasks || [];
      const activeCount = Number(data.active_count || 0);
      if (badge) {
        badge.textContent = activeCount > 0 ? `${activeCount} running` : `${tasks.length} total`;
        badge.className = activeCount > 0 ? "mini-badge warn" : "mini-badge";
      }
      if (navBadge) {
        navBadge.textContent = String(activeCount);
        navBadge.classList.toggle("hidden", activeCount <= 0);
      }
      const sec = $("secAgentTasks");
      if (sec && activeCount > 0) sec.open = true;

      _clear(box);
      if (!tasks.length) {
        const hint = document.createElement("p");
        hint.className = "hint";
        hint.textContent = "No background tasks yet. Launch one above or ask Mochi to hand off work to an agent.";
        box.appendChild(hint);
        _scheduleTaskPollIfNeeded(0);
        return;
      }

      tasks.forEach((t) => {
        const card = document.createElement("div");
        card.className = "task-card";
        const head = document.createElement("div");
        head.className = "connector-head";
        const ti = document.createElement("div");
        ti.className = "connector-title";
        ti.textContent = t.title || t.id;
        const badges = document.createElement("div");
        badges.className = "connector-badges";
        badges.append(
          _badge(t.persona_name || t.agent_id, ""),
          _badge(t.status, _statusBadgeClass(t.status)),
          _badge(t.source || "user", "cold"),
        );
        head.append(ti, badges);

        const desc = document.createElement("div");
        desc.className = "connector-desc";
        desc.textContent = t.result_summary
          ? t.result_summary.slice(0, 220)
          : (t.error ? `Error: ${t.error}` : t.prompt.slice(0, 180));
        card.append(head, desc);

        const steps = Array.isArray(t.steps) ? t.steps.slice(-5) : [];
        if (steps.length) {
          const ul = document.createElement("ul");
          ul.className = "task-steps-list";
          steps.forEach((st) => {
            const li = document.createElement("li");
            li.textContent = st.detail || st.kind;
            ul.appendChild(li);
          });
          card.appendChild(ul);
        }

        const acts = document.createElement("div");
        acts.className = "connector-actions";
        (t.artifacts || []).forEach((art) => {
          if (art.id && !String(art.id).startsWith("compose-")) {
            const vb = document.createElement("button");
            vb.type = "button";
            vb.className = "pill-btn primary-soft";
            vb.textContent = art.kind === "report" ? "View Report" : `View ${art.filename}`;
            vb.addEventListener("click", () => openArtifactPreview(art.id));
            acts.appendChild(vb);
          }
        });
        if (t.status === "queued" || t.status === "running") {
          const cBtn = document.createElement("button");
          cBtn.type = "button";
          cBtn.className = "pill-btn danger-soft";
          cBtn.textContent = "Cancel";
          cBtn.addEventListener("click", async () => {
            await fetch(`/nadia/ui/agents/tasks/${encodeURIComponent(t.id)}/cancel`, { method: "POST" });
            loadAgentTasksMonitor();
          });
          acts.appendChild(cBtn);
        } else {
          const dBtn = document.createElement("button");
          dBtn.type = "button";
          dBtn.className = "pill-btn danger-soft";
          dBtn.textContent = "Delete";
          dBtn.addEventListener("click", async () => {
            await fetch(`/nadia/ui/agents/tasks/${encodeURIComponent(t.id)}`, { method: "DELETE" });
            loadAgentTasksMonitor();
          });
          acts.appendChild(dBtn);
        }
        card.appendChild(acts);
        box.appendChild(card);
      });
      _scheduleTaskPollIfNeeded(activeCount);
    } catch (_) {
      box.textContent = "Could not load background tasks.";
      _stopTaskPolling();
    }
  }

  function _wireTaskControls() {
    const filters = $("agentTaskFilters");
    if (filters && !filters.dataset.wired) {
      filters.dataset.wired = "1";
      filters.querySelectorAll("button[data-task-status]").forEach((btn) => {
        btn.addEventListener("click", () => {
          _activeTaskFilter = btn.dataset.taskStatus || "all";
          filters.querySelectorAll("button[data-task-status]").forEach((b) => {
            b.setAttribute("aria-pressed", b === btn ? "true" : "false");
          });
          loadAgentTasksMonitor();
        });
      });
    }
    const refBtn = $("btnRefreshAgentTasks");
    if (refBtn && !refBtn.dataset.wired) {
      refBtn.dataset.wired = "1";
      refBtn.addEventListener("click", () => {
        loadAgentTasksMonitor();
        loadAgentArtifactsView();
      });
    }
    const launchBtn = $("btnLaunchAgentTask");
    if (launchBtn && !launchBtn.dataset.wired) {
      launchBtn.dataset.wired = "1";
      launchBtn.addEventListener("click", async () => {
        const agentId = ($("selTaskAgent") && $("selTaskAgent").value) || "";
        const title = ($("inpTaskTitle") && $("inpTaskTitle").value.trim()) || "";
        const prompt = ($("inpTaskPrompt") && $("inpTaskPrompt").value.trim()) || "";
        const statusEl = $("agentTaskLaunchStatus");
        if (!agentId || !prompt) {
          if (statusEl) statusEl.textContent = "Pick an agent and describe the task.";
          return;
        }
        launchBtn.disabled = true;
        try {
          const r = await fetch("/nadia/ui/agents/tasks", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ agent_id: agentId, title, prompt }),
          });
          const data = await r.json();
          if (!r.ok) {
            if (statusEl) statusEl.textContent = data.detail || "Could not launch task.";
          } else {
            if ($("inpTaskTitle")) $("inpTaskTitle").value = "";
            if ($("inpTaskPrompt")) $("inpTaskPrompt").value = "";
            if (statusEl) statusEl.textContent = `Queued ${(data.task && data.task.id) || ""}`;
            if ($("secAgentTasks")) $("secAgentTasks").open = true;
            await loadAgentTasksMonitor();
          }
        } catch (_) {
          if (statusEl) statusEl.textContent = "Request failed.";
        } finally {
          launchBtn.disabled = false;
        }
      });
    }
  }

  async function loadAgentSchedulesView() {
    const box = $("agentSchedulesList");
    const badge = $("agentSchedulesCountBadge");
    if (!box) return;
    const addBtn = $("btnAddSchedule");
    if (addBtn && !addBtn.dataset.wired) {
      addBtn.dataset.wired = "1";
      addBtn.addEventListener("click", async () => {
        const agentId = ($("selSchedAgent") && $("selSchedAgent").value) || "";
        const id = ($("inpSchedId") && $("inpSchedId").value.trim()) || "routine";
        const expr = ($("inpSchedExpr") && $("inpSchedExpr").value.trim()) || "daily:07:30";
        const prompt = ($("inpSchedPrompt") && $("inpSchedPrompt").value.trim()) || "";
        const stEl = $("agentSchedStatus");
        if (!agentId || !prompt) {
          if (stEl) stEl.textContent = "Pick an agent and enter a prompt.";
          return;
        }
        const r = await fetch("/nadia/ui/schedules", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ agent_id: agentId, id, label: id, schedule: expr, prompt }),
        });
        if (r.ok) {
          if ($("inpSchedId")) $("inpSchedId").value = "";
          if ($("inpSchedPrompt")) $("inpSchedPrompt").value = "";
          if (stEl) stEl.textContent = "Schedule saved!";
          await loadAgentSchedulesView();
        } else {
          const err = await r.json().catch(() => ({}));
          if (stEl) stEl.textContent = err.detail || "Could not save schedule.";
        }
      });
    }
    try {
      const data = await (await fetch("/nadia/ui/schedules")).json();
      const rows = data.schedules || [];
      if (badge) badge.textContent = String(rows.length);
      _clear(box);
      if (!rows.length) {
        const hint = document.createElement("p");
        hint.className = "hint";
        hint.textContent = "No scheduled routines yet.";
        box.appendChild(hint);
        return;
      }
      rows.forEach((s) => {
        const card = document.createElement("div");
        card.className = "connector-card";
        const head = document.createElement("div");
        head.className = "connector-head";
        const ti = document.createElement("div");
        ti.className = "connector-title";
        ti.textContent = `${s.agent_name || s.agent_id} · ${s.label || s.id}`;
        const badges = document.createElement("div");
        badges.className = "connector-badges";
        badges.append(
          _badge(s.schedule, "cold"),
          _badge(s.enabled ? "Active" : "Paused", s.enabled ? "ok" : ""),
        );
        head.append(ti, badges);
        const desc = document.createElement("div");
        desc.className = "connector-desc";
        desc.textContent = s.prompt + (s.last_run_at ? ` (Last run: ${s.last_run_at})` : "");
        const acts = document.createElement("div");
        acts.className = "connector-actions";
        const runBtn = document.createElement("button");
        runBtn.type = "button";
        runBtn.className = "pill-btn primary-soft";
        runBtn.textContent = "Run Now";
        runBtn.addEventListener("click", async () => {
          await fetch(`/nadia/ui/schedules/${encodeURIComponent(s.agent_id)}/${encodeURIComponent(s.id)}/run`, {
            method: "POST",
          });
          if ($("secAgentTasks")) $("secAgentTasks").open = true;
          loadAgentTasksMonitor();
        });
        const togBtn = document.createElement("button");
        togBtn.type = "button";
        togBtn.className = "pill-btn";
        togBtn.textContent = s.enabled ? "Pause" : "Resume";
        togBtn.addEventListener("click", async () => {
          await fetch(`/nadia/ui/schedules/${encodeURIComponent(s.agent_id)}/${encodeURIComponent(s.id)}/toggle`, {
            method: "POST",
          });
          loadAgentSchedulesView();
        });
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "pill-btn danger-soft";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          await fetch(`/nadia/ui/schedules/${encodeURIComponent(s.agent_id)}/${encodeURIComponent(s.id)}`, {
            method: "DELETE",
          });
          loadAgentSchedulesView();
        });
        acts.append(runBtn, togBtn, delBtn);
        card.append(head, desc, acts);
        box.appendChild(card);
      });
    } catch (_) {
      box.textContent = "Could not load schedules.";
    }
  }

  async function loadAgentsView({ onSelectAgent, onAgentsChanged } = {}) {
    if (onSelectAgent) _lastOnSelectAgent = onSelectAgent;
    if (onAgentsChanged) _lastOnAgentsChanged = onAgentsChanged;
    const selAgent = onSelectAgent || _lastOnSelectAgent;
    const changedCb = onAgentsChanged || _lastOnAgentsChanged;

    _wireArtifactModal();
    loadSpecialistCatalog({ onSelectAgent: selAgent, onAgentsChanged: changedCb });
    loadAgentTasksMonitor();
    loadAgentArtifactsView();
    loadAgentSchedulesView();

    const box = $("viewAgentsList");
    const countBadge = $("enabledAgentsCountBadge");
    if (!box) return;
    box.textContent = "Loading assistants…";
    try {
      const data = await (await fetch("/nadia/ui/agents")).json();
      const agents = data.agents || [];
      const enabledCount = agents.filter((a) => a.enabled).length;
      if (countBadge) countBadge.textContent = `${enabledCount} active`;
      _populateAgentSelect($("selTaskAgent"), agents);
      _populateAgentSelect($("selSchedAgent"), agents);
      if (changedCb) changedCb(agents);

      _clear(box);
      if (!agents.length) {
        const empty = document.createElement("p");
        empty.className = "hint";
        empty.textContent = "No assistants yet. Enable a specialist below or create a custom one.";
        box.appendChild(empty);
        return;
      }
      agents.forEach((a) => {
        const displayName = (a.persona_name || a.name || a.id).trim();
        const roleSub = a.persona_name && a.persona_name !== a.name ? a.name : "";
        const card = document.createElement("div");
        card.className = "specialist-card";

        const head = document.createElement("div");
        head.className = "specialist-head";
        const cvs = document.createElement("canvas");
        cvs.width = 48;
        cvs.height = 48;
        cvs.className = "specialist-canvas";
        cvs.setAttribute("aria-label", `${displayName} mascot`);

        const meta = document.createElement("div");
        meta.className = "specialist-body";
        const ti = document.createElement("div");
        ti.className = "specialist-title";
        ti.textContent = displayName;
        meta.appendChild(ti);
        if (roleSub) {
          const rs = document.createElement("div");
          rs.className = "specialist-role-sub";
          rs.textContent = roleSub;
          meta.appendChild(rs);
        }
        const badgeRow = document.createElement("div");
        badgeRow.className = "connector-badges";
        badgeRow.appendChild(_badge(a.enabled ? "Enabled" : "Disabled", a.enabled ? "ok" : "cold"));
        const toolB = _badge(`${(a.allowed_tools || []).length} tools`, "");
        toolB.setAttribute("data-pro-only", "1");
        badgeRow.appendChild(toolB);
        meta.appendChild(badgeRow);
        head.append(cvs, meta);

        const desc = document.createElement("div");
        desc.className = "connector-desc";
        desc.textContent = a.description || (a.system_prompt || "").slice(0, 120);

        const acts = document.createElement("div");
        acts.className = "connector-actions";
        const useBtn = document.createElement("button");
        useBtn.type = "button";
        useBtn.className = "pill-btn primary-soft";
        useBtn.textContent = "New Chat";
        useBtn.addEventListener("click", () => {
          if (selAgent) selAgent(a);
        });
        const runBtn = document.createElement("button");
        runBtn.type = "button";
        runBtn.className = "pill-btn";
        runBtn.textContent = "Run Task";
        runBtn.addEventListener("click", () => {
          if ($("secAgentTasks")) $("secAgentTasks").open = true;
          if ($("secLaunchTaskForm")) $("secLaunchTaskForm").open = true;
          if ($("selTaskAgent")) $("selTaskAgent").value = a.id;
          if ($("inpTaskPrompt")) $("inpTaskPrompt").focus();
        });
        const togBtn = document.createElement("button");
        togBtn.type = "button";
        togBtn.className = "pill-btn";
        togBtn.textContent = a.enabled ? "Disable" : "Enable";
        togBtn.addEventListener("click", async () => {
          await fetch(`/nadia/ui/agents/${encodeURIComponent(a.id)}/toggle`, { method: "POST" });
          loadAgentsView({ onSelectAgent: selAgent, onAgentsChanged: changedCb });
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
          loadAgentsView({ onSelectAgent: selAgent, onAgentsChanged: changedCb });
        });
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "pill-btn danger-soft";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          await fetch(`/nadia/ui/agents/${encodeURIComponent(a.id)}`, { method: "DELETE" });
          loadAgentsView({ onSelectAgent: selAgent, onAgentsChanged: changedCb });
        });
        acts.append(useBtn, runBtn, togBtn, cloneBtn, delBtn);
        card.append(head, desc, acts);
        box.appendChild(card);
        drawSpecialistMascot(cvs, a.mascot_id);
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
    _clear(list);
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
        _clear(cBox);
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
            const meta = _badge(`CPU ${c.cpu} · ${c.mem}`, "");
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
        _clear(simpleRunning);
        simpleRunning.classList.toggle("hidden", !containers.length);
        containers.forEach((c) => {
          const card = document.createElement("div");
          card.className = "connector-card";
          const head = document.createElement("div");
          head.className = "connector-head";
          const ti = document.createElement("div");
          ti.className = "connector-title";
          ti.textContent = c.name;
          const isRunning = String(c.state).toLowerCase() === "running";
          head.append(ti, _badge(isRunning ? "Running" : "Stopped", isRunning ? "ok" : "cold"));
          const acts = document.createElement("div");
          acts.className = "connector-actions";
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
      _clear(catBox);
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

        const simpleBadge = _badge(
          s.fit && s.fit.verdict === "tight" ? "Needs more RAM" : "Fits this PC ✓",
          s.fit && s.fit.verdict === "tight" ? "cold" : "ok",
        );
        simpleBadge.setAttribute("data-simple-only", "1");

        const proBadge = _badge(`~${s.min_ram_mb} MB · ${s.fit ? s.fit.verdict : "ok"}`, "");
        proBadge.setAttribute("data-pro-only", "1");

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

  return {
    loadAgentsView,
    loadDockerView,
    loadAgentTasksMonitor,
    loadAgentArtifactsView,
    loadAgentSchedulesView,
    openArtifactPreview,
  };
})();
