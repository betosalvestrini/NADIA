/**
 * N.A.D.I.A. Companion UI Controller
 * - Pixel-art weather icons matching Mochi/Latte style
 * - Expandable Hot/Cold Tools floating window
 * - Unified Settings drawer (Models selector, Tools enable/disable/add/AI-generate, Audit, Integrations)
 * - Safe clickable URLs & inline code in chat messages
 * - Persistent conversations switcher & customizable dashboard widgets
 */
(() => {
  const $ = (id) => document.getElementById(id);

  const mascot = new MascotCanvas($("mascotCanvas"));
  mascot.start();

  const WIDGET_CATALOG = [
    { id: "model_speed", name: "Model & Speed", desc: "Active local model, backend & tokens/sec.", defaultSpan: 1 },
    { id: "ram", name: "RAM Free", desc: "Available system RAM and backend RSS usage.", defaultSpan: 1 },
    { id: "cpu", name: "CPU Usage", desc: "Live CPU utilization and physical core count.", defaultSpan: 1 },
    { id: "weather", name: "Weather", desc: "Live temperature, rain chance & pixel-art weather icon.", defaultSpan: 2 },
    { id: "location", name: "Location & Clock", desc: "Configured city, local time & current date.", defaultSpan: 1 },
    { id: "calendar_next", name: "Next Events", desc: "Upcoming events from local & connected calendars.", defaultSpan: 2 },
    { id: "tasks", name: "Tasks & Notes", desc: "Pending tasks, active reminders & saved notes.", defaultSpan: 1 },
    { id: "tools_status", name: "Hot/Cold Tools", desc: "Active tool counts with Expand & Unload actions.", defaultSpan: 2 },
  ];

  const state = {
    themes: [],
    accessories: [],
    mascots: [],
    prefs: null,
    messages: [],
    currentConvId: null,
    currentConvTitle: "New Conversation",
    searchMode: "auto",
    autoSpeak: false,
    opticalRecall: false,
    opticalOcr: false,
    widgets: ["model_speed", "ram", "cpu", "calendar_next"],
    widgetSizes: {},
    resizingWidget: null,
    toolsCache: [],
    toolsFilter: "all",
    toolsModalQuery: "",
    settingsToolsFilter: "all",
    settingsToolsQuery: "",
    widgetsSearchQuery: "",
    abortCtrl: null,
    lastActivity: Date.now(),
    previewing: false,
    busy: false,
    speakingAudio: false,
  };

  // --- 16x16 Pixel-Art Weather Icons (zero external assets, matches mascot!) ---
  const WX_PAL = {
    ".": null,
    "Y": "#fbbf24",
    "O": "#f59e0b",
    "W": "#f8fafc",
    "L": "#cbd5e1",
    "G": "#94a3b8",
    "D": "#64748b",
    "B": "#38bdf8",
    "C": "#e0f2fe",
    "Z": "#fde047",
  };

  const WX_SPRITES = {
    sunny: [
      ".......Y........",
      "..Y....Y....Y...",
      "...Y..YYY..Y....",
      ".....YYYYY......",
      "....YOOOOOY.....",
      ".YY.YOOOOOY.YY..",
      "....YOOOOOY.....",
      ".....YYYYY......",
      "...Y..YYY..Y....",
      "..Y....Y....Y...",
      ".......Y........",
      "................",
    ],
    partly_cloudy: [
      "....Y...Y.......",
      "..Y.YYYYY.Y.....",
      "...YOOOOOY......",
      "....YOOOOWWW....",
      "...WWWWWWWWWW...",
      "..WWWWWWWWWWWW..",
      ".WWLLLLLLLLLLWW.",
      ".WWWWWWWWWWWWWW.",
      "..LLLLLLLLLLLL..",
      "................",
      "................",
      "................",
    ],
    cloudy: [
      "................",
      ".....WWWWW......",
      "...WWWWWWWWW....",
      "..WWWWWWWWWWWW..",
      ".WWLLLLLLLLLLWW.",
      "WWWWWWWWWWWWWWWW",
      "WWLLLLLLLLLLLLWW",
      ".LLLLLLLLLLLLLL.",
      "................",
      "................",
      "................",
      "................",
    ],
    overcast: [
      "................",
      "....GGGGGGG.....",
      "..GGGGGGGGGGG...",
      ".GGGGDDDDDGGGG..",
      "GGGGGGGGGGGGGGGG",
      "GGDDDDDDDDDDDDGG",
      "DDDDDDDDDDDDDDDD",
      ".DDDDDDDDDDDDDD.",
      "................",
      "................",
      "................",
      "................",
    ],
    fog: [
      "....GGGGGGG.....",
      "..GGGGGGGGGGG...",
      ".GGGGDDDDDGGGG..",
      "..LLLLLLLLLLLL..",
      "................",
      ".LLLLLLLLLLLLLL.",
      "................",
      "..DDDDDDDDDDDD..",
      "................",
      "...LLLLLLLLLL...",
      "................",
      "................",
    ],
    rain: [
      ".....GGGGG......",
      "...GGGGGGGGG....",
      "..GGDDDDDDDGG...",
      ".GGGGGGGGGGGGG..",
      ".DDDDDDDDDDDDD..",
      "................",
      "...B...B...B....",
      "..B...B...B.....",
      "....B...B...B...",
      "...B...B...B....",
      "................",
      "................",
    ],
    snow: [
      ".....GGGGG......",
      "...GGGGGGGGG....",
      "..GGLLLLLLLGG...",
      ".GGGGGGGGGGGGG..",
      ".LLLLLLLLLLLLL..",
      "................",
      "..C....C....C...",
      "....C....C......",
      "..C...C....C....",
      "....C...C...C...",
      "................",
      "................",
    ],
    storm: [
      ".....DDDDD......",
      "...DDDDDDDDD....",
      "..DDGGGGGGGDD...",
      ".DDDDDDDDDDDDD..",
      "......ZZZ.......",
      ".....ZZZ........",
      "....ZZZZZ.......",
      "......ZZ...B....",
      ".....Z....B.....",
      "....B....B......",
      "................",
      "................",
    ],
  };

  const renderPixelWeather = (canvas, iconState) => {
    const grid = WX_SPRITES[iconState] || WX_SPRITES.sunny;
    const ctx = canvas.getContext("2d");
    const w = grid[0].length;
    const h = grid.length;
    canvas.width = w;
    canvas.height = h;
    ctx.clearRect(0, 0, w, h);
    for (let y = 0; y < h; y += 1) {
      const row = grid[y];
      for (let x = 0; x < w; x += 1) {
        const color = WX_PAL[row[x]];
        if (!color) continue;
        ctx.fillStyle = color;
        ctx.fillRect(x, y, 1, 1);
      }
    }
  };

  // --- Safe DOM text renderer (clickable URLs + inline `code`, zero innerHTML) ---
  const renderMessageText = (container, text) => {
    container.textContent = "";
    const parts = String(text || "").split(/(https?:\/\/[^\s<>)"'`]+|`[^`]+`)/g);
    parts.forEach((part) => {
      if (!part) return;
      if (part.startsWith("http://") || part.startsWith("https://")) {
        const cleanUrl = part.replace(/[.,;!?]+$/, "");
        const trail = part.slice(cleanUrl.length);
        const a = document.createElement("a");
        a.className = "chat-link";
        a.href = cleanUrl;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = cleanUrl;
        container.appendChild(a);
        if (trail) container.appendChild(document.createTextNode(trail));
      } else if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
        const code = document.createElement("code");
        code.textContent = part.slice(1, -1);
        container.appendChild(code);
      } else {
        container.appendChild(document.createTextNode(part));
      }
    });
  };

  const setPressed = (btn, val) => {
    if (btn) btn.setAttribute("aria-pressed", val ? "true" : "false");
  };

  const setSearchMode = (mode) => {
    state.searchMode = mode || "auto";
    $("segSearch").querySelectorAll(".seg-btn").forEach((b) => {
      setPressed(b, b.dataset.mode === state.searchMode);
    });
  };

  const persistWidgetPrefs = async () => {
    try {
      await fetch("/nadia/ui/prefs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          widgets: state.widgets,
          widget_sizes: state.widgetSizes,
          widget_location: ($("inpWidgetCity").value || "").trim(),
        }),
      });
    } catch (_) {}
  };

  const setMascotState = (next, detail) => {
    mascot.setState(next);
    $("stateBadge").textContent = next;
    $("mascotCard").classList.toggle("listening", next === "listening");
    if (detail) $("statusLine").textContent = detail;
    else {
      const defaults = {
        idle: "Ready on your device.",
        listening: "Listening… click Stop when done.",
        thinking: "Thinking locally…",
        searching: "Checking tools & memory…",
        speaking: "Answering…",
        sleep: "Low-power nap (click to wake).",
      };
      $("statusLine").textContent = defaults[next] || next;
    }
  };

  const setMeter = (lvl) => {
    $("meterBar").style.width = `${Math.round(Math.min(1, lvl) * 100)}%`;
    mascot.setAudioLevel(lvl);
  };

  const mic = new MicRecorder(setMeter);
  const speech = new SpeechQueue(setMeter, (active) => {
    state.speakingAudio = active;
    if (active) setMascotState("speaking", "Speaking…");
    else if (!state.busy && !mic.recording && !state.previewing) setMascotState("idle");
  });

  const applyTheme = (themeId) => {
    const t = state.themes.find((x) => x.id === themeId) || state.themes[0];
    if (!t) return;
    const root = document.documentElement.style;
    root.setProperty("--bg", t.bg);
    root.setProperty("--panel", t.panel);
    root.setProperty("--panel-alt", t.panel_alt);
    root.setProperty("--accent", t.accent);
    root.setProperty("--accent-soft", t.accent_soft);
    root.setProperty("--text", t.text);
    root.setProperty("--muted", t.muted);
    root.setProperty("--border", t.border);
  };

  const loadPackAndApply = async (packId) => {
    try {
      const r = await fetch(`/nadia/ui/mascots/${encodeURIComponent(packId)}`);
      if (!r.ok) return;
      mascot.setPack(await r.json());
    } catch (_) {}
  };

  const addMessage = (role, text, meta) => {
    const div = document.createElement("div");
    div.className = `msg ${role}`;
    if (role === "assistant" && text) renderMessageText(div, text);
    else div.textContent = text;
    if (meta) appendMeta(div, meta);
    $("chatLog").appendChild(div);
    $("chatLog").scrollTop = $("chatLog").scrollHeight;
    return div;
  };

  const appendMeta = (container, meta) => {
    let wrap = container.querySelector(".msg-meta");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.className = "msg-meta";
      container.appendChild(wrap);
    }
    if (meta.tool && meta.tool.tool) {
      const p = document.createElement("span");
      p.className = "pill";
      p.textContent = `tool: ${meta.tool.tool}`;
      wrap.appendChild(p);
    }
    if (Array.isArray(meta.recalled_pages) && meta.recalled_pages.length) {
      const p = document.createElement("span");
      p.className = "pill";
      p.textContent = `optical: ${meta.recalled_pages.length} page(s)`;
      wrap.appendChild(p);
    }
    if (Array.isArray(meta.sources)) {
      meta.sources.slice(0, 3).forEach((s) => {
        const a = document.createElement("a");
        a.className = "pill";
        a.href = s.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = s.title ? s.title.slice(0, 28) : "source";
        wrap.appendChild(a);
      });
    }
  };

  const extractSentence = (buf) => {
    const m = buf.match(/^([\s\S]{16,}?[.!?])(?:\s+|$)/);
    return m ? [m[1], buf.slice(m[0].length)] : [null, buf];
  };

  // --- Drawers ---
  const closeAllDrawers = () => {
    $("drawer").classList.add("hidden");
    $("chatsDrawer").classList.add("hidden");
    $("toolsDrawer").classList.add("hidden");
    $("settingsDrawer").classList.add("hidden");
    $("drawerBackdrop").classList.add("hidden");
  };

  // --- Conversations ---
  const setActiveConvTitle = (title) => {
    state.currentConvTitle = title || "New Conversation";
    $("convTitle").textContent = state.currentConvTitle;
  };

  const persistCurrentConversation = async () => {
    if (!state.messages.length) return;
    if (!state.currentConvId) {
      try {
        const r = await fetch("/nadia/ui/conversations", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: "" }),
        });
        if (r.ok) state.currentConvId = (await r.json()).id;
      } catch (_) { return; }
    }
    try {
      const r = await fetch(`/nadia/ui/conversations/${encodeURIComponent(state.currentConvId)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: state.messages }),
      });
      if (r.ok) setActiveConvTitle((await r.json()).title);
    } catch (_) {}
  };

  const startNewConversation = () => {
    state.currentConvId = null;
    state.messages = [];
    speech.stop();
    $("chatLog").innerHTML = "";
    setActiveConvTitle("New Conversation");
    addMessage("system-note", "Started a new conversation.");
    setMascotState("idle");
  };

  const loadConversation = async (convId) => {
    try {
      const r = await fetch(`/nadia/ui/conversations/${encodeURIComponent(convId)}`);
      if (!r.ok) return;
      const conv = await r.json();
      state.currentConvId = conv.id;
      state.messages = Array.isArray(conv.messages) ? conv.messages : [];
      setActiveConvTitle(conv.title);
      $("chatLog").innerHTML = "";
      if (!state.messages.length) addMessage("system-note", "Empty conversation.");
      else state.messages.forEach((m) => addMessage(m.role, m.content));
      closeAllDrawers();
    } catch (_) {}
  };

  const openChatsDrawer = async () => {
    closeAllDrawers();
    $("chatsDrawer").classList.remove("hidden");
    $("drawerBackdrop").classList.remove("hidden");
    const list = $("chatsList");
    list.innerHTML = "<p class='hint'>Loading conversations…</p>";
    try {
      const data = await (await fetch("/nadia/ui/conversations")).json();
      list.innerHTML = "";
      if (!data.conversations || !data.conversations.length) {
        list.innerHTML = "<p class='hint'>No saved conversations yet. Start chatting!</p>";
        return;
      }
      data.conversations.forEach((c) => {
        const row = document.createElement("div");
        row.className = "conv-item" + (c.id === state.currentConvId ? " active" : "");
        const meta = document.createElement("div");
        meta.className = "conv-item-meta";
        const t = document.createElement("div");
        t.className = "conv-item-title";
        t.textContent = c.title || "Untitled";
        const s = document.createElement("div");
        s.className = "conv-item-sub";
        s.textContent = `${c.message_count || 0} msg(s) · ${(c.updated_at || "").slice(0, 16).replace("T", " ")}`;
        meta.appendChild(t);
        meta.appendChild(s);
        meta.addEventListener("click", () => loadConversation(c.id));
        const del = document.createElement("button");
        del.type = "button";
        del.className = "icon-btn";
        del.textContent = "✕";
        del.addEventListener("click", async (e) => {
          e.stopPropagation();
          await fetch(`/nadia/ui/conversations/${encodeURIComponent(c.id)}`, { method: "DELETE" });
          if (c.id === state.currentConvId) startNewConversation();
          openChatsDrawer();
        });
        row.appendChild(meta);
        row.appendChild(del);
        list.appendChild(row);
      });
    } catch (_) {
      list.innerHTML = "<p class='hint'>Could not load conversations.</p>";
    }
  };

  // --- Shared Tools List Renderer (used in Tools floating window & Settings -> Tools) ---
  const renderToolsRows = (container, allRows, filter = "all", query = "", countEl = null) => {
    const q = String(query || "").trim().toLowerCase();
    const rows = allRows.filter((t) => {
      if (filter === "hot" && t.temperature !== "hot") return false;
      if (filter === "cold" && t.temperature !== "cold") return false;
      if (filter === "custom" && !t.custom) return false;
      if (filter === "disabled" && t.enabled !== false) return false;
      if (q) {
        const hay = `${t.name || ""} ${t.description || ""} ${t.signature || ""} ${t.temperature || ""} ${t.custom ? "custom" : ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (countEl) countEl.textContent = `${rows.length} / ${allRows.length}`;
    container.innerHTML = "";
    if (!rows.length) {
      container.innerHTML = "<p class='hint'>No tools match your search or filter.</p>";
      return;
    }
    rows.forEach((t) => {
      const row = document.createElement("div");
      row.className = "tool-row";
      const main = document.createElement("div");
      main.className = "tool-row-main";
      const title = document.createElement("div");
      title.className = "tool-row-title";
      title.appendChild(document.createTextNode(t.name));
      const tempB = document.createElement("span");
      tempB.className = `mini-badge ${t.custom ? "custom" : t.temperature}`;
      tempB.textContent = t.custom ? "custom" : t.temperature;
      title.appendChild(tempB);
      if (t.loaded) {
        const ldB = document.createElement("span");
        ldB.className = "mini-badge ok";
        ldB.textContent = "loaded";
        title.appendChild(ldB);
      }
      if (t.enabled === false) {
        const offB = document.createElement("span");
        offB.className = "mini-badge";
        offB.textContent = "disabled";
        title.appendChild(offB);
      }
      const desc = document.createElement("div");
      desc.className = "tool-row-desc";
      desc.textContent = t.description || t.signature;
      main.appendChild(title);
      main.appendChild(desc);

      const actions = document.createElement("div");
      actions.className = "tool-row-actions";
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "pill-toggle";
      setPressed(toggle, t.enabled !== false);
      toggle.textContent = t.enabled !== false ? "On" : "Off";
      toggle.addEventListener("click", async () => {
        const nextEn = toggle.getAttribute("aria-pressed") !== "true";
        await fetch(`/nadia/ui/tools/${encodeURIComponent(t.name)}/toggle`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: nextEn }),
        });
        t.enabled = nextEn;
        setPressed(toggle, nextEn);
        toggle.textContent = nextEn ? "On" : "Off";
        pollWidgets();
      });
      actions.appendChild(toggle);
      if (t.custom) {
        const rm = document.createElement("button");
        rm.type = "button";
        rm.className = "icon-btn";
        rm.textContent = "✕";
        rm.addEventListener("click", async () => {
          await fetch(`/nadia/ui/tools/custom/${encodeURIComponent(t.name)}`, { method: "DELETE" });
          await renderToolsInto(container, filter, query, countEl, true);
          pollWidgets();
        });
        actions.appendChild(rm);
      }
      row.appendChild(main);
      row.appendChild(actions);
      container.appendChild(row);
    });
  };

  const renderToolsInto = async (container, filter = "all", query = "", countEl = null, force = true) => {
    if (!force && state.toolsCache.length) {
      renderToolsRows(container, state.toolsCache, filter, query, countEl);
      return;
    }
    container.innerHTML = "<p class='hint'>Loading tools…</p>";
    try {
      const data = await (await fetch("/nadia/ui/tools")).json();
      state.toolsCache = data.tools || [];
      renderToolsRows(container, state.toolsCache, filter, query, countEl);
    } catch (_) {
      container.innerHTML = "<p class='hint'>Could not load tools.</p>";
    }
  };

  const openToolsDrawer = () => {
    closeAllDrawers();
    $("toolsDrawer").classList.remove("hidden");
    $("drawerBackdrop").classList.remove("hidden");
    renderToolsInto($("toolsModalList"), state.toolsFilter, state.toolsModalQuery, $("toolsModalCount"), true);
  };

  // --- Settings -> Widgets Tab ---
  const renderSettingsWidgetsTab = () => {
    const list = $("settingsWidgetsList");
    const q = (state.widgetsSearchQuery || "").trim().toLowerCase();
    const items = WIDGET_CATALOG.filter((w) => {
      if (!q) return true;
      return `${w.name} ${w.id} ${w.desc}`.toLowerCase().includes(q);
    });
    list.innerHTML = "";
    if (!items.length) {
      list.innerHTML = "<p class='hint'>No widgets match your search.</p>";
      return;
    }
    items.forEach((w) => {
      const active = state.widgets.includes(w.id);
      const savedSz = state.widgetSizes[w.id] || {};
      const span = savedSz.span || w.defaultSpan || 1;

      const row = document.createElement("div");
      row.className = "tool-row";
      const main = document.createElement("div");
      main.className = "tool-row-main";
      const title = document.createElement("div");
      title.className = "tool-row-title";
      title.appendChild(document.createTextNode(w.name));
      const szBadge = document.createElement("span");
      szBadge.className = "mini-badge cold";
      szBadge.textContent = `${span}× · resizable`;
      title.appendChild(szBadge);
      const desc = document.createElement("div");
      desc.className = "tool-row-desc";
      desc.textContent = w.desc;
      main.appendChild(title);
      main.appendChild(desc);

      const actions = document.createElement("div");
      actions.className = "tool-row-actions";
      const sizeBtn = document.createElement("button");
      sizeBtn.type = "button";
      sizeBtn.className = "pill-btn";
      sizeBtn.textContent = span === 2 ? "2× Wide" : "1× Compact";
      sizeBtn.addEventListener("click", async () => {
        const nextSpan = span === 2 ? 1 : 2;
        state.widgetSizes[w.id] = { ...(state.widgetSizes[w.id] || {}), span: nextSpan };
        await persistWidgetPrefs();
        renderSettingsWidgetsTab();
        pollWidgets();
      });
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "pill-toggle";
      setPressed(toggle, active);
      toggle.textContent = active ? "On" : "Off";
      toggle.addEventListener("click", async () => {
        if (state.widgets.includes(w.id)) state.widgets = state.widgets.filter((x) => x !== w.id);
        else state.widgets.push(w.id);
        await persistWidgetPrefs();
        renderSettingsWidgetsTab();
        pollWidgets(w.id === "weather");
      });
      actions.appendChild(sizeBtn);
      actions.appendChild(toggle);
      row.appendChild(main);
      row.appendChild(actions);
      list.appendChild(row);
    });
  };

  // --- Unified Settings Drawer ---
  const loadModelsTab = async () => {
    const note = $("modelsStatusNote");
    const box = $("modelsList");
    box.innerHTML = "<p class='hint'>Loading models…</p>";
    try {
      const data = await (await fetch("/nadia/ui/models")).json();
      note.textContent = data.can_switch
        ? `Active: ${data.active_model || "none"} · Click Switch to hot-swap any downloaded model.`
        : `Active: ${data.active_model || "none"} · Restart with the shown command to switch.`;
      box.innerHTML = "";
      (data.models || []).forEach((m) => {
        const row = document.createElement("div");
        row.className = "tool-row";
        const main = document.createElement("div");
        main.className = "tool-row-main";
        const title = document.createElement("div");
        title.className = "tool-row-title";
        title.appendChild(document.createTextNode(m.name));
        if (m.active) {
          const ab = document.createElement("span");
          ab.className = "mini-badge ok";
          ab.textContent = "active";
          title.appendChild(ab);
        } else if (m.downloaded) {
          const db = document.createElement("span");
          db.className = "mini-badge cold";
          db.textContent = "ready";
          title.appendChild(db);
        }
        const desc = document.createElement("div");
        desc.className = "tool-row-desc";
        desc.textContent = `${m.id} · ${m.backend} · ${m.active_ram_gb} GB RAM`;
        main.appendChild(title);
        main.appendChild(desc);

        const actions = document.createElement("div");
        actions.className = "tool-row-actions";
        if (m.active) {
          const b = document.createElement("span");
          b.className = "pill";
          b.textContent = "In use";
          actions.appendChild(b);
        } else if (m.downloaded) {
          const sw = document.createElement("button");
          sw.type = "button";
          sw.className = "pill-btn primary-soft";
          sw.textContent = "Switch";
          sw.addEventListener("click", async () => {
            sw.textContent = "Switching…";
            sw.disabled = true;
            const r = await fetch("/nadia/ui/models/select", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ model_id: m.id }),
            });
            const res = await r.json();
            if (r.ok && res.status === "switched") {
              addMessage("system-note", `Switched active model to ${m.id} (${res.backend}).`);
              await loadModelsTab();
              pollWidgets();
            } else {
              note.textContent = res.command
                ? `Run: ${res.command}`
                : `Switch failed: ${res.detail || r.status}`;
              sw.textContent = "Switch";
              sw.disabled = false;
            }
          });
          actions.appendChild(sw);
        } else {
          const dl = document.createElement("span");
          dl.className = "mini-badge";
          dl.textContent = `${m.disk_gb} GB`;
          actions.appendChild(dl);
        }
        row.appendChild(main);
        row.appendChild(actions);
        box.appendChild(row);
      });
    } catch (_) {
      box.innerHTML = "<p class='hint'>Could not load models.</p>";
    }
  };

  const loadAuditTab = async () => {
    const body = $("auditBody");
    body.innerHTML = "<p class='hint'>Loading audit trail…</p>";
    try {
      const data = await (await fetch("/nadia/tools/audit?limit=40")).json();
      body.innerHTML = "";
      if (!data.entries || !data.entries.length) {
        body.innerHTML = "<p class='hint'>No tool executions recorded yet.</p>";
        return;
      }
      data.entries.slice().reverse().forEach((e) => {
        const row = document.createElement("div");
        row.className = "audit-row";
        const badge = document.createElement("span");
        badge.className = e.allowed && e.ok ? "ok" : "blocked";
        badge.textContent = e.allowed ? (e.ok ? "OK" : "ERR") : "BLOCKED";
        row.appendChild(badge);
        row.appendChild(document.createTextNode(` · ${e.tool} (${e.tier}) · ${e.elapsed_ms} ms`));
        const reason = document.createElement("div");
        reason.textContent = e.reason || "";
        row.appendChild(reason);
        body.appendChild(row);
      });
    } catch (_) {
      body.innerHTML = "<p class='hint'>Could not load audit log.</p>";
    }
  };

  const loadCalendarSources = async () => {
    const box = $("calSourcesList");
    try {
      const data = await (await fetch("/nadia/ui/calendars")).json();
      box.innerHTML = "";
      (data.sources || []).forEach((s) => {
        const row = document.createElement("div");
        row.className = "cal-src-row";
        row.appendChild(document.createTextNode(`${s.name} (${s.provider})`));
        if (s.name !== "local") {
          const rm = document.createElement("button");
          rm.type = "button";
          rm.className = "icon-btn";
          rm.textContent = "✕";
          rm.addEventListener("click", async () => {
            await fetch(`/nadia/ui/calendars/${encodeURIComponent(s.name)}`, { method: "DELETE" });
            loadCalendarSources();
            pollWidgets();
          });
          row.appendChild(rm);
        }
        box.appendChild(row);
      });
    } catch (_) {
      box.innerHTML = "<p class='hint'>Could not load calendars.</p>";
    }
  };

  const switchSettingsTab = (tab) => {
    $("settingsTabs").querySelectorAll(".seg-btn").forEach((b) => {
      setPressed(b, b.dataset.tab === tab);
    });
    $("tabModels").classList.toggle("hidden", tab !== "models");
    $("tabTools").classList.toggle("hidden", tab !== "tools");
    $("tabWidgets").classList.toggle("hidden", tab !== "widgets");
    $("tabAudit").classList.toggle("hidden", tab !== "audit");
    $("tabIntegrations").classList.toggle("hidden", tab !== "integrations");
    if (tab === "models") loadModelsTab();
    if (tab === "tools") renderToolsInto($("settingsToolsList"), state.settingsToolsFilter, state.settingsToolsQuery, $("settingsToolsCount"), true);
    if (tab === "widgets") renderSettingsWidgetsTab();
    if (tab === "audit") loadAuditTab();
    if (tab === "integrations") loadCalendarSources();
  };

  const openSettings = (tab = "models") => {
    closeAllDrawers();
    $("settingsDrawer").classList.remove("hidden");
    $("drawerBackdrop").classList.remove("hidden");
    switchSettingsTab(tab);
  };

  // --- Customizable Resizable Dashboard Widgets ---
  const attachResizeHandle = (card, wid, initialSpan) => {
    const handle = document.createElement("div");
    handle.className = "widget-resize-handle";
    handle.title = "Drag to resize width & height";
    handle.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const startX = e.clientX;
      const startY = e.clientY;
      const startH = card.getBoundingClientRect().height;
      let curSpan = initialSpan;
      let curH = Math.round(startH);
      state.resizingWidget = wid;
      card.classList.add("resizing");
      const badge = document.createElement("span");
      badge.className = "widget-resize-badge";
      badge.textContent = `${curSpan}× · ${curH}px`;
      card.appendChild(badge);
      handle.setPointerCapture(e.pointerId);

      const onMove = (ev) => {
        const dx = ev.clientX - startX;
        const dy = ev.clientY - startY;
        curH = Math.max(66, Math.min(260, Math.round(startH + dy)));
        card.style.minHeight = `${curH}px`;
        if (dx > 40) curSpan = 2;
        else if (dx < -40) curSpan = 1;
        card.classList.toggle("span-2", curSpan === 2);
        badge.textContent = `${curSpan}× · ${curH}px`;
      };
      const onUp = async (ev) => {
        handle.removeEventListener("pointermove", onMove);
        handle.removeEventListener("pointerup", onUp);
        handle.removeEventListener("pointercancel", onUp);
        card.classList.remove("resizing");
        badge.remove();
        state.resizingWidget = null;
        try { handle.releasePointerCapture(ev.pointerId); } catch (_) {}
        state.widgetSizes[wid] = { span: curSpan, height: curH };
        await persistWidgetPrefs();
        if (!$("tabWidgets").classList.contains("hidden")) renderSettingsWidgetsTab();
        pollWidgets();
      };
      handle.addEventListener("pointermove", onMove);
      handle.addEventListener("pointerup", onUp);
      handle.addEventListener("pointercancel", onUp);
    });
    card.appendChild(handle);
  };

  const renderWidgets = (data) => {
    if (state.resizingWidget) return;
    if (data.widget_sizes && typeof data.widget_sizes === "object") {
      state.widgetSizes = data.widget_sizes;
    }
    const dock = $("widgetDock");
    const modelName = (data.model_speed && data.model_speed.model) || "local";
    dock.innerHTML = "";
    const hiddenModel = document.createElement("span");
    hiddenModel.id = "telModel";
    hiddenModel.className = "hidden";
    hiddenModel.textContent = modelName;
    dock.appendChild(hiddenModel);

    const makeCard = (wid, label, value, sub, extra = {}) => {
      const savedSz = state.widgetSizes[wid] || {};
      const span = savedSz.span || (extra.span2 ? 2 : 1);
      const card = document.createElement("div");
      card.className = "widget-card" + (span === 2 ? " span-2" : "");
      card.dataset.widget = wid;
      if (savedSz.height) card.style.minHeight = `${Math.max(66, Math.min(260, Number(savedSz.height)))}px`;

      const lbl = document.createElement("div");
      lbl.className = "widget-label";
      const lblTxt = document.createElement("span");
      lblTxt.className = "widget-label-text";
      lblTxt.textContent = label;
      lbl.appendChild(lblTxt);

      const actBox = document.createElement("span");
      actBox.className = "widget-head-actions";
      if (extra.actionEl) actBox.appendChild(extra.actionEl);
      const szBtn = document.createElement("button");
      szBtn.type = "button";
      szBtn.className = "widget-size-btn";
      szBtn.textContent = span === 2 ? "2×" : "1×";
      szBtn.title = "Toggle 1-col / 2-col width";
      szBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const nextSpan = span === 2 ? 1 : 2;
        state.widgetSizes[wid] = { ...(state.widgetSizes[wid] || {}), span: nextSpan };
        await persistWidgetPrefs();
        if (!$("tabWidgets").classList.contains("hidden")) renderSettingsWidgetsTab();
        pollWidgets();
      });
      actBox.appendChild(szBtn);
      lbl.appendChild(actBox);
      card.appendChild(lbl);

      if (value !== null) {
        const val = document.createElement("div");
        val.className = "widget-value";
        val.textContent = value;
        card.appendChild(val);
      }
      if (sub) {
        const s = document.createElement("div");
        s.className = "widget-sub";
        s.textContent = sub;
        card.appendChild(s);
      }
      if (typeof extra.barPct === "number") {
        const bar = document.createElement("div");
        bar.className = "widget-bar";
        const fill = document.createElement("div");
        fill.style.width = `${Math.max(2, Math.min(100, extra.barPct))}%`;
        bar.appendChild(fill);
        card.appendChild(bar);
      }
      if (extra.bodyEl) card.appendChild(extra.bodyEl);
      attachResizeHandle(card, wid, span);
      dock.appendChild(card);
    };

    state.widgets.forEach((wid) => {
      if (wid === "model_speed" && data.model_speed) {
        const ms = data.model_speed;
        makeCard(wid, "Model", ms.model, ms.tok_s ? `${ms.tok_s} tok/s · ${ms.backend}` : ms.backend);
      } else if (wid === "ram" && data.ram) {
        const rm = data.ram;
        const sub = rm.backend_rss_gb != null ? `RSS ${rm.backend_rss_gb} GiB` : `${rm.percent}% used`;
        makeCard(wid, "RAM Free", `${rm.available_gb} GB`, sub, { barPct: rm.percent });
      } else if (wid === "cpu" && data.cpu) {
        makeCard(wid, "CPU", `${data.cpu.percent}%`, `${data.cpu.cores} physical cores`, { barPct: data.cpu.percent });
      } else if (wid === "weather" && data.weather) {
        const w = data.weather;
        if (!w.configured) {
          makeCard(wid, "Weather", "Set city", "Settings → Widgets");
        } else {
          const wrap = document.createElement("div");
          wrap.className = "weather-row";
          const cv = document.createElement("canvas");
          cv.className = "weather-canvas";
          renderPixelWeather(cv, w.icon_state || "sunny");
          const info = document.createElement("div");
          info.className = "weather-info";
          const val = document.createElement("div");
          val.className = "widget-value";
          val.textContent = w.temp_c != null ? `${w.temp_c.toFixed(1)}°C` : "—";
          const sub = document.createElement("div");
          sub.className = "widget-sub";
          const rain = w.rain_prob != null ? ` · ${w.rain_prob}% rain` : "";
          sub.textContent = `${w.condition || ""}${rain}`;
          info.appendChild(val);
          info.appendChild(sub);
          wrap.appendChild(cv);
          wrap.appendChild(info);
          makeCard(wid, w.city || "Weather", null, null, { span2: true, bodyEl: wrap });
        }
      } else if (wid === "location" && data.location) {
        makeCard(wid, "Location", data.location.time, `${data.location.city} · ${data.location.date}`);
      } else if (wid === "calendar_next" && data.calendar_next) {
        const cal = data.calendar_next;
        const wrap = document.createElement("div");
        wrap.className = "widget-events";
        if (!cal.events || !cal.events.length) {
          const empty = document.createElement("div");
          empty.className = "widget-sub";
          empty.textContent = "No upcoming events";
          wrap.appendChild(empty);
        } else {
          const savedH = Number((state.widgetSizes[wid] || {}).height || 0);
          const maxShow = savedH >= 130 ? 6 : 3;
          cal.events.slice(0, maxShow).forEach((ev) => {
            const line = document.createElement("div");
            line.className = "widget-ev";
            const tm = document.createElement("span");
            tm.className = "widget-ev-time";
            tm.textContent = (ev.start_iso || "").slice(5, 16).replace("T", " ");
            const ti = document.createElement("span");
            ti.textContent = ev.title;
            line.appendChild(tm);
            line.appendChild(ti);
            wrap.appendChild(line);
          });
        }
        makeCard(wid, `Calendar (${cal.sources_count})`, null, null, { span2: true, bodyEl: wrap });
      } else if (wid === "tasks" && data.tasks) {
        const t = data.tasks;
        const wrap = document.createElement("div");
        wrap.className = "widget-events";
        const todos = Array.isArray(t.todo_items) ? t.todo_items : [];
        const savedSz = state.widgetSizes[wid] || {};
        if (todos.length && (savedSz.span === 2 || Number(savedSz.height || 0) >= 110)) {
          todos.slice(0, 4).forEach((txt) => {
            const line = document.createElement("div");
            line.className = "widget-ev";
            const dot = document.createElement("span");
            dot.className = "widget-ev-time";
            dot.textContent = "□";
            const ti = document.createElement("span");
            ti.textContent = txt;
            line.appendChild(dot);
            line.appendChild(ti);
            wrap.appendChild(line);
          });
        }
        makeCard(
          wid,
          "Tasks",
          `${t.reminders} rem · ${t.checklists_pending} todo`,
          `${t.notes} note(s)`,
          wrap.childNodes.length ? { bodyEl: wrap } : {},
        );
      } else if (wid === "tools_status" && data.tools_status) {
        const ts = data.tools_status;
        const actWrap = document.createElement("span");
        actWrap.style.display = "inline-flex";
        actWrap.style.gap = "4px";
        const expBtn = document.createElement("button");
        expBtn.type = "button";
        expBtn.className = "widget-mini-btn";
        expBtn.textContent = "Expand";
        expBtn.addEventListener("click", openToolsDrawer);
        const unBtn = document.createElement("button");
        unBtn.type = "button";
        unBtn.className = "widget-mini-btn";
        unBtn.textContent = "Unload";
        unBtn.addEventListener("click", async () => {
          await fetch("/nadia/tools/unload", { method: "POST" });
          pollWidgets();
        });
        actWrap.appendChild(expBtn);
        actWrap.appendChild(unBtn);
        makeCard(wid, "Tools", `${ts.hot} HOT · ${ts.cold} COLD`, `${ts.cold_loaded} cold loaded`, {
          span2: true,
          actionEl: actWrap,
        });
      }
    });
  };

  const pollWidgets = async (refreshWeather = false) => {
    if (document.hidden && !refreshWeather) return;
    try {
      const qs = refreshWeather ? "?refresh_weather=true" : "";
      const [wRes, tRes] = await Promise.all([
        fetch(`/nadia/ui/widgets${qs}`),
        fetch("/nadia/telemetry"),
      ]);
      if (wRes.ok) renderWidgets(await wRes.json());
      if (tRes.ok) {
        const t = await tRes.json();
        $("healthDot").className = t.swap_pressure_warning ? "dot warn" : "dot ok";
        const idleSec = (Date.now() - state.lastActivity) / 1000;
        const limit = Number($("inpSleep").value) || 90;
        if (!state.busy && !mic.recording && !state.speakingAudio && !state.previewing) {
          if (t.swap_pressure_warning || idleSec > limit) setMascotState("sleep");
        }
      }
    } catch (_) {
      $("healthDot").className = "dot";
    }
  };

  // --- Chat Send ---
  const sendMessage = async (rawText) => {
    const text = (rawText || "").trim();
    if (!text || state.busy) return;
    state.lastActivity = Date.now();
    state.previewing = false;
    state.busy = true;
    speech.stop();
    $("btnStop").classList.remove("hidden");
    $("btnSend").disabled = true;

    addMessage("user", text);
    const msgsToSend = [...state.messages, { role: "user", content: text }];
    state.messages.push({ role: "user", content: text });

    const assistantEl = addMessage("assistant", "");
    const textNode = document.createTextNode("");
    assistantEl.textContent = "";
    assistantEl.appendChild(textNode);

    const addon = ($("inpPersonaAddon").value || "").trim();
    const apiMessages = addon
      ? [{ role: "system", content: `Your name is ${$("personaTitle").textContent}. ${addon}` }, ...msgsToSend]
      : msgsToSend;

    setMascotState("thinking");
    let full = "";
    let speakBuf = "";
    const autoSpeak = state.autoSpeak;
    const ctrl = new AbortController();
    state.abortCtrl = ctrl;

    try {
      const resp = await fetch("/v1/chat/completions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: ctrl.signal,
        body: JSON.stringify({
          model: ($("telModel") && $("telModel").textContent) || "local",
          messages: apiMessages,
          stream: true,
          web_search: state.searchMode,
          assistant_tools: true,
          use_default_prompt: !addon,
          optical_recall: state.opticalRecall,
          optical_ocr: state.opticalOcr,
          optical_session_id: "companion",
          nadia_ui_events: true,
        }),
      });
      if (!resp.ok || !resp.body) {
        textNode.nodeValue = `Error (${resp.status}): ${(await resp.text()).slice(0, 240)}`;
        return;
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let pending = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        pending += decoder.decode(value, { stream: true });
        const lines = pending.split("\n");
        pending = lines.pop() || "";
        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (!line.startsWith("data: ")) continue;
          const payload = line.slice(6).trim();
          if (payload === "[DONE]") continue;
          let obj = null;
          try { obj = JSON.parse(payload); } catch (_) { continue; }
          if (obj.nadia_state) { setMascotState(obj.nadia_state, obj.detail); continue; }
          if (obj.nadia_meta) { appendMeta(assistantEl, obj.nadia_meta); continue; }
          if (obj.nadia_tool_call) { appendMeta(assistantEl, { tool: { tool: obj.nadia_tool_call } }); continue; }
          const delta = obj.choices && obj.choices[0] && obj.choices[0].delta && obj.choices[0].delta.content;
          if (delta) {
            full += delta;
            textNode.nodeValue = full;
            $("chatLog").scrollTop = $("chatLog").scrollHeight;
            if (autoSpeak) {
              speakBuf += delta;
              let s = null;
              [s, speakBuf] = extractSentence(speakBuf);
              if (s) speech.enqueue(s);
            }
          }
        }
      }
      if (autoSpeak && speakBuf.trim()) speech.enqueue(speakBuf.trim());
      if (full) {
        // Re-render final text with safe clickable URLs & inline code, preserving meta pills!
        const metaEl = assistantEl.querySelector(".msg-meta");
        renderMessageText(assistantEl, full);
        if (metaEl) assistantEl.appendChild(metaEl);
        state.messages.push({ role: "assistant", content: full });
        await persistCurrentConversation();
        pollWidgets();
      }
    } catch (err) {
      if (err.name === "AbortError") textNode.nodeValue = full || "(Stopped)";
      else textNode.nodeValue = `Request error: ${err.message}`;
    } finally {
      state.busy = false;
      state.abortCtrl = null;
      state.lastActivity = Date.now();
      $("btnStop").classList.add("hidden");
      $("btnSend").disabled = false;
      if (!state.speakingAudio && !mic.recording) setMascotState("idle");
    }
  };

  const savePrefs = async () => {
    const payload = {
      mascot_id: $("selMascot").value,
      theme_id: $("selTheme").value,
      accessory: $("selAccessory").value,
      persona_name: ($("inpPersonaName").value || "Mochi").trim(),
      persona_prompt_addon: ($("inpPersonaAddon").value || "").trim(),
      auto_speak: state.autoSpeak,
      web_search_mode: state.searchMode,
      optical_recall: state.opticalRecall,
      optical_ocr: state.opticalOcr,
      sleep_after_s: Number($("inpSleep").value) || 90,
      widgets: state.widgets,
      widget_sizes: state.widgetSizes,
      widget_location: ($("inpWidgetCity").value || "").trim(),
    };
    const r = await fetch("/nadia/ui/prefs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (r.ok) {
      $("personaTitle").textContent = payload.persona_name;
      addMessage("system-note", "Preferences saved.");
      closeAllDrawers();
      pollWidgets(true);
    }
  };

  const init = async () => {
    const [thData, mData, pr] = await Promise.all([
      fetch("/nadia/ui/themes").then((r) => r.json()),
      fetch("/nadia/ui/mascots").then((r) => r.json()),
      fetch("/nadia/ui/prefs").then((r) => r.json()),
    ]);
    state.themes = thData.themes || [];
    state.accessories = thData.accessories || [];
    state.mascots = mData.mascots || [];
    state.prefs = pr;

    state.mascots.forEach((m) => $("selMascot").add(new Option(m.builtin ? m.name : `${m.name} (custom)`, m.id)));
    state.themes.forEach((t) => $("selTheme").add(new Option(t.name, t.id)));
    state.accessories.forEach((a) => $("selAccessory").add(new Option(a.name, a.id)));

    $("selMascot").value = pr.mascot_id || "shiba-default";
    $("selTheme").value = pr.theme_id || "pumpkin-spice-mochi";
    $("selAccessory").value = pr.accessory || "none";
    $("inpPersonaName").value = pr.persona_name || "Mochi";
    $("personaTitle").textContent = pr.persona_name || "Mochi";
    $("inpPersonaAddon").value = pr.persona_prompt_addon || "";
    state.autoSpeak = Boolean(pr.auto_speak);
    state.opticalRecall = Boolean(pr.optical_recall);
    state.opticalOcr = Boolean(pr.optical_ocr);
    state.widgets = Array.isArray(pr.widgets) && pr.widgets.length
      ? pr.widgets
      : ["model_speed", "ram", "cpu", "calendar_next"];
    state.widgetSizes = (pr.widget_sizes && typeof pr.widget_sizes === "object") ? pr.widget_sizes : {};
    $("inpWidgetCity").value = pr.widget_location || "";
    $("inpSleep").value = pr.sleep_after_s || 90;

    setPressed($("btnAutoSpeak"), state.autoSpeak);
    setPressed($("btnOptical"), state.opticalRecall);
    setPressed($("btnOcr"), state.opticalOcr);
    setSearchMode(pr.web_search_mode || "auto");

    applyTheme($("selTheme").value);
    mascot.setAccessory($("selAccessory").value);
    await loadPackAndApply($("selMascot").value);

    const qp = new URLSearchParams(window.location.search);
    if (qp.get("mascot")) { $("selMascot").value = qp.get("mascot"); await loadPackAndApply(qp.get("mascot")); }
    if (qp.get("theme")) { $("selTheme").value = qp.get("theme"); applyTheme(qp.get("theme")); }
    if (qp.get("acc")) { $("selAccessory").value = qp.get("acc"); mascot.setAccessory(qp.get("acc")); }
    if (qp.get("persona")) $("personaTitle").textContent = qp.get("persona");
    if (qp.get("state")) { state.previewing = true; setMascotState(qp.get("state"), qp.get("detail") || undefined); }
    if (qp.get("drawer") === "1") { closeAllDrawers(); $("drawer").classList.remove("hidden"); $("drawerBackdrop").classList.remove("hidden"); }

    addMessage("system-note", "Welcome! Talk, type below, paste a calendar .ics link, or open Settings.");
    pollWidgets();
    setInterval(pollWidgets, 5000);
    if (qp.get("ask")) sendMessage(qp.get("ask"));
  };

  // Wire composer
  $("chatForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const val = $("promptInput").value;
    $("promptInput").value = "";
    sendMessage(val);
  });
  $("promptInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      const val = $("promptInput").value;
      $("promptInput").value = "";
      sendMessage(val);
    }
  });
  $("btnStop").addEventListener("click", () => { if (state.abortCtrl) state.abortCtrl.abort(); speech.stop(); });

  $("btnAutoSpeak").addEventListener("click", () => { state.autoSpeak = !state.autoSpeak; setPressed($("btnAutoSpeak"), state.autoSpeak); });
  $("btnOptical").addEventListener("click", () => { state.opticalRecall = !state.opticalRecall; setPressed($("btnOptical"), state.opticalRecall); });
  $("btnOcr").addEventListener("click", () => { state.opticalOcr = !state.opticalOcr; setPressed($("btnOcr"), state.opticalOcr); });
  $("segSearch").querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", () => setSearchMode(b.dataset.mode)));
  $("inpToolsModalSearch").addEventListener("input", () => {
    state.toolsModalQuery = $("inpToolsModalSearch").value;
    renderToolsInto($("toolsModalList"), state.toolsFilter, state.toolsModalQuery, $("toolsModalCount"), false);
  });
  $("inpSettingsToolsSearch").addEventListener("input", () => {
    state.settingsToolsQuery = $("inpSettingsToolsSearch").value;
    renderToolsInto($("settingsToolsList"), state.settingsToolsFilter, state.settingsToolsQuery, $("settingsToolsCount"), false);
  });
  $("settingsToolsFilterBar").querySelectorAll(".seg-btn").forEach((b) => {
    b.addEventListener("click", () => {
      state.settingsToolsFilter = b.dataset.filter;
      $("settingsToolsFilterBar").querySelectorAll(".seg-btn").forEach((x) => setPressed(x, x.dataset.filter === state.settingsToolsFilter));
      renderToolsInto($("settingsToolsList"), state.settingsToolsFilter, state.settingsToolsQuery, $("settingsToolsCount"), false);
    });
  });
  $("inpWidgetsSearch").addEventListener("input", () => {
    state.widgetsSearchQuery = $("inpWidgetsSearch").value;
    renderSettingsWidgetsTab();
  });
  $("btnSaveWidgetCity").addEventListener("click", async () => {
    await persistWidgetPrefs();
    pollWidgets(true);
    addMessage("system-note", `Weather city updated to '${($("inpWidgetCity").value || "").trim() || "auto"}'.`);
  });
  $("btnResetWidgetSizes").addEventListener("click", async () => {
    state.widgetSizes = {};
    await persistWidgetPrefs();
    renderSettingsWidgetsTab();
    pollWidgets();
  });

  $("btnMic").addEventListener("click", async () => {
    state.lastActivity = Date.now();
    if (!mic.recording) {
      speech.stop();
      try {
        await mic.start();
        $("btnMic").classList.add("recording");
        $("btnMic").textContent = "Stop";
        setMascotState("listening");
      } catch (err) {
        addMessage("system-note", `Microphone error: ${err.message}`);
      }
      return;
    }
    $("btnMic").classList.remove("recording");
    $("btnMic").textContent = "Talk";
    setMascotState("thinking", "Transcribing speech…");
    const wav = await mic.stop();
    if (!wav) return setMascotState("idle");
    try {
      const r = await fetch("/nadia/voice/transcribe-bytes", { method: "POST", headers: { "Content-Type": "audio/wav" }, body: wav });
      const data = await r.json();
      if (!r.ok) { addMessage("system-note", `STT unavailable: ${data.detail || r.status}`); return setMascotState("idle"); }
      if (!data.speech_detected || !data.text) return setMascotState("idle", "No speech detected (VAD gated).");
      sendMessage(data.text);
    } catch (err) {
      addMessage("system-note", `STT error: ${err.message}`);
      setMascotState("idle");
    }
  });

  $("mascotCard").addEventListener("click", () => {
    state.lastActivity = Date.now();
    state.previewing = false;
    $("mascotCard").classList.add("wiggle");
    setTimeout(() => $("mascotCard").classList.remove("wiggle"), 220);
    if (mascot.state === "sleep") setMascotState("idle", "Awake and ready!");
  });

  // Drawers
  $("btnCustomize").addEventListener("click", () => { closeAllDrawers(); $("drawer").classList.remove("hidden"); $("drawerBackdrop").classList.remove("hidden"); });
  $("btnCloseDrawer").addEventListener("click", closeAllDrawers);
  $("btnSettings").addEventListener("click", () => openSettings("models"));
  $("btnCloseSettings").addEventListener("click", closeAllDrawers);
  $("btnChats").addEventListener("click", openChatsDrawer);
  $("btnCloseChats").addEventListener("click", closeAllDrawers);
  $("btnCloseTools").addEventListener("click", closeAllDrawers);
  $("drawerBackdrop").addEventListener("click", closeAllDrawers);
  $("btnNewTop").addEventListener("click", startNewConversation);
  $("btnNewInDrawer").addEventListener("click", () => { startNewConversation(); closeAllDrawers(); });
  $("btnClear").addEventListener("click", startNewConversation);
  $("btnRefreshAudit").addEventListener("click", loadAuditTab);

  $("settingsTabs").querySelectorAll(".seg-btn").forEach((b) => {
    b.addEventListener("click", () => switchSettingsTab(b.dataset.tab));
  });
  $("toolsFilterBar").querySelectorAll(".seg-btn").forEach((b) => {
    b.addEventListener("click", () => {
      state.toolsFilter = b.dataset.filter;
      $("toolsFilterBar").querySelectorAll(".seg-btn").forEach((x) => setPressed(x, x.dataset.filter === state.toolsFilter));
      renderToolsInto($("toolsModalList"), state.toolsFilter, state.toolsModalQuery, $("toolsModalCount"), false);
    });
  });
  $("btnUnloadAllModal").addEventListener("click", async () => {
    await fetch("/nadia/tools/unload", { method: "POST" });
    renderToolsInto($("toolsModalList"), state.toolsFilter, state.toolsModalQuery, $("toolsModalCount"), true);
    pollWidgets();
  });
  $("btnOpenAddTool").addEventListener("click", () => openSettings("tools"));

  // Custom Tool save & Local AI Generator
  $("btnSaveCt").addEventListener("click", async () => {
    const payload = {
      name: ($("inpCtName").value || "").trim(),
      kind: $("selCtKind").value,
      description: ($("inpCtDesc").value || "").trim() || "Custom tool",
      params: ($("inpCtParams").value || "").split(",").map((x) => x.trim()).filter(Boolean),
      expression: $("selCtKind").value === "formula" ? ($("inpCtExpr").value || "").trim() : "",
      url_template: $("selCtKind").value === "http_get" ? ($("inpCtExpr").value || "").trim() : "",
      template: ($("inpCtTemplate").value || "").trim(),
      keywords: [($("inpCtName").value || "").trim().replace(/_/g, " ")].filter(Boolean),
    };
    const r = await fetch("/nadia/ui/tools/custom", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const d = await r.json();
    $("genToolStatus").textContent = r.ok ? `Saved custom tool '${d.tool.name}'!` : `Error: ${d.detail}`;
    if (r.ok) {
      renderToolsInto($("settingsToolsList"), state.settingsToolsFilter, state.settingsToolsQuery, $("settingsToolsCount"), true);
      pollWidgets();
    }
  });

  $("btnGenTool").addEventListener("click", async () => {
    const idea = ($("inpToolIdea").value || "").trim();
    if (!idea) return;
    $("genToolStatus").textContent = "Generating safe tool draft with local model…";
    try {
      const r = await fetch("/nadia/ui/tools/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ idea }),
      });
      const d = await r.json();
      if (!r.ok) { $("genToolStatus").textContent = `Draft failed: ${d.detail}`; return; }
      const t = d.tool;
      $("inpCtName").value = t.name || "";
      $("selCtKind").value = t.kind || "formula";
      $("inpCtDesc").value = t.description || "";
      $("inpCtParams").value = (t.params || []).join(", ");
      $("inpCtExpr").value = t.kind === "http_get" ? (t.url_template || "") : (t.expression || "");
      $("inpCtTemplate").value = t.template || "";
      $("genToolStatus").textContent = `Draft ready for '${t.name}' — review and click Save Custom Tool!`;
    } catch (err) {
      $("genToolStatus").textContent = `Error: ${err.message}`;
    }
  });

  // Customize controls
  $("selMascot").addEventListener("change", async () => {
    const id = $("selMascot").value;
    await loadPackAndApply(id);
    const meta = state.mascots.find((m) => m.id === id);
    if (meta) {
      if (meta.default_theme) { $("selTheme").value = meta.default_theme; applyTheme(meta.default_theme); }
      if (meta.persona_name) { $("inpPersonaName").value = meta.persona_name; $("personaTitle").textContent = meta.persona_name; }
    }
  });
  $("selTheme").addEventListener("change", () => applyTheme($("selTheme").value));
  $("selAccessory").addEventListener("change", () => mascot.setAccessory($("selAccessory").value));
  $("btnSavePrefs").addEventListener("click", savePrefs);

  $("btnAddCal").addEventListener("click", async () => {
    const name = ($("inpCalName").value || "").trim();
    const provider = $("selCalProvider").value;
    const url = ($("inpCalUrl").value || "").trim();
    if (!name) return;
    const r = await fetch("/nadia/ui/calendars", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, provider, url }),
    });
    if (r.ok) {
      $("inpCalName").value = "";
      $("inpCalUrl").value = "";
      loadCalendarSources();
      pollWidgets();
      addMessage("system-note", `Connected calendar '${name}' (${provider}).`);
    }
  });
  $("btnCalGuide").addEventListener("click", () => {
    closeAllDrawers();
    sendMessage("Can you help me connect to my Google Calendar?");
  });

  $("statePreviewRow").querySelectorAll("button").forEach((b) => {
    b.addEventListener("click", () => { state.previewing = true; setMascotState(b.dataset.state, `Preview: ${b.dataset.state}`); });
  });

  $("btnArchive").addEventListener("click", async () => {
    if (!state.messages.length) return addMessage("system-note", "Nothing to archive yet.");
    setMascotState("searching", "Archiving chat to PNG…");
    try {
      const r = await fetch("/nadia/archive/render", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: "companion",
          turn_range: `1-${state.messages.length}`,
          turns: state.messages,
          tags: ["companion", "chat", state.currentConvTitle.toLowerCase()],
          summary: state.messages.map((m) => m.content).join(" | ").slice(0, 500),
        }),
      });
      const d = await r.json();
      addMessage("system-note", `Archived ${d.count || 0} PNG page(s) to optical memory.`);
    } catch (err) {
      addMessage("system-note", `Archive error: ${err.message}`);
    } finally {
      setMascotState("idle");
    }
  });

  init();
})();
