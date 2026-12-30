/**
 * Dedicated Agents (Phase 10) & Self-Hosted Docker Services Monitor (Phase 11) UI views.
 * Zero bundlers, zero CDNs, zero polling while state.busy.
 */
window.NadiaAgentsDocker = (() => {
  const $ = (id) => document.getElementById(id);

  async function loadAgentsView({ onSelectAgent } = {}) {
    const box = $("viewAgentsList");
    if (!box) return;
    box.innerHTML = "<p class='hint'>Loading persona agents…</p>";
    try {
      const data = await (await fetch("/nadia/ui/agents")).json();
      const agents = data.agents || [];
      box.innerHTML = "";
      if (!agents.length) {
        box.innerHTML = "<p class='hint'>No persona agents yet. Create one below or ask N.A.D.I.A. in chat!</p>";
        return;
      }
      agents.forEach((a) => {
        const card = document.createElement("div");
        card.className = "connector-card";
        const head = document.createElement("div");
        head.className = "connector-head";
        const ti = document.createElement("div");
        ti.className = "connector-title";
        ti.textContent = `${a.name} (${a.id})`;
        const badges = document.createElement("div");
        badges.className = "connector-badges";
        [
          a.enabled ? "Enabled" : "Disabled",
          `${a.voice_gender || "female"} voice`,
          `${(a.allowed_tools || []).length} tools`,
          a.allow_writes ? "Writes On" : "Read-Only",
        ].forEach((lbl) => {
          const b = document.createElement("span");
          b.className = "mini-badge";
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
      box.innerHTML = "<p class='hint'>Could not load persona agents.</p>";
    }
  }

  async function loadDockerView() {
    const statusBadge = $("dockerStatusBadge");
    const cBox = $("dockerContainersList");
    const catBox = $("dockerCatalogList");
    const outBox = $("dockerDetailOut");
    if (!catBox) return;

    if (cBox) {
      try {
        const res = await (await fetch("/nadia/ui/docker/containers")).json();
        const dk = res.docker || {};
        if (statusBadge) {
          statusBadge.textContent = dk.running
            ? `Docker ${dk.server_version || ""} running`
            : "Docker offline";
          statusBadge.classList.toggle("ok", Boolean(dk.running));
          statusBadge.classList.toggle("cold", !dk.running);
        }
        cBox.innerHTML = "";
        const containers = res.containers || [];
        if (!containers.length) {
          cBox.innerHTML = `<p class='hint'>${dk.message || "No containers found."}</p>`;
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
                loadDockerView();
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
      } catch (_) {
        cBox.innerHTML = "<p class='hint'>Could not query Docker status.</p>";
      }
    }

    try {
      const data = await (await fetch("/nadia/ui/docker/catalog")).json();
      catBox.innerHTML = "";
      (data.services || []).forEach((s) => {
        const card = document.createElement("div");
        card.className = "connector-card";
        const head = document.createElement("div");
        head.className = "connector-head";
        const ti = document.createElement("div");
        ti.className = "connector-title";
        ti.textContent = `${s.name} · ${s.category}`;
        const badge = document.createElement("span");
        badge.className = "mini-badge";
        badge.textContent = `~${s.min_ram_mb} MB · ${s.fit ? s.fit.verdict : "ok"}`;
        head.append(ti, badge);
        const desc = document.createElement("div");
        desc.className = "connector-desc";
        desc.textContent = s.what_it_does;
        const acts = document.createElement("div");
        acts.className = "connector-actions";
        const draftBtn = document.createElement("button");
        draftBtn.type = "button";
        draftBtn.className = "pill-btn primary-soft";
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
        expBtn.textContent = "Exposure Guide";
        expBtn.addEventListener("click", async () => {
          const g = await (await fetch(`/nadia/ui/docker/exposure-guide?service=${encodeURIComponent(s.id)}`)).json();
          if (outBox) {
            outBox.textContent = `WARNING: ${g.warning}\n\n` + (g.options || []).map((o) => `${o.title} (${o.binding})\n  ${o.summary}`).join("\n\n");
          }
        });
        acts.append(draftBtn, expBtn);
        card.append(head, desc, acts);
        catBox.appendChild(card);
      });
    } catch (_) {
      catBox.innerHTML = "<p class='hint'>Could not load service catalog.</p>";
    }
  }

  return { loadAgentsView, loadDockerView };
})();
