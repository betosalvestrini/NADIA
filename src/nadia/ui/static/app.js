/**
 * N.A.D.I.A. Companion UI — Full-Bleed Workspace Controller
 * - Always-visible animated mascot across all views (dock or floating buddy)
 * - Google Calendar default UI (Month / Week / Day / Schedule, hidden + Create popover, no Merge button)
 * - Expandable floating windows for Calendar, Tasks & Weather (with 5-day Android-style pixel-art forecast)
 * - Grouped Tools & Widgets by type/category
 */
(() => {
  const $ = (id) => document.getElementById(id);

  const mascot = new MascotCanvas($("mascotCanvas"));
  if ($("heroMascotCanvas")) mascot.addMirror($("heroMascotCanvas"));
  if ($("miniMascotCanvas")) mascot.addMirror($("miniMascotCanvas"));
  if ($("floatMascotCanvas")) mascot.addMirror($("floatMascotCanvas"));
  if ($("customizeMascotCanvas")) {
    mascot.addMirror($("customizeMascotCanvas"));
    $("customizeMascotCanvas").addEventListener("click", () => petMascot());
  }
  mascot.start();

  const WIDGET_GROUPS = ["System & Performance", "Weather & Time", "Productivity & Schedule"];
  const WIDGET_CATALOG = [
    { id: "model_speed", category: "System & Performance", name: "Model & Speed", desc: "Active local model, backend & tokens/sec.", defaultSpan: 1, minSpan: 1, maxSpan: 1, defaultSize: "1x1", allowedSizes: ["1x1"], resizable: false },
    { id: "ram", category: "System & Performance", name: "RAM Free", desc: "Available system RAM and backend RSS usage.", defaultSpan: 1, minSpan: 1, maxSpan: 1, defaultSize: "1x1", allowedSizes: ["1x1"], resizable: false },
    { id: "cpu", category: "System & Performance", name: "CPU Usage", desc: "Live CPU utilization and physical core count.", defaultSpan: 1, minSpan: 1, maxSpan: 1, defaultSize: "1x1", allowedSizes: ["1x1"], resizable: false },
    { id: "tools_status", category: "System & Performance", name: "Hot/Cold Tools", desc: "Active tool counts with Expand & Unload actions.", defaultSpan: 2, minSpan: 2, maxSpan: 2, defaultSize: "2x1", allowedSizes: ["2x1"], resizable: false },
    { id: "weather", category: "Weather & Time", name: "Weather", desc: "Live temperature, rain chance, pixel-art icon & 5-day forecast.", defaultSpan: 2, minSpan: 2, maxSpan: 2, defaultSize: "2x1", allowedSizes: ["2x1", "2x2"], resizable: false },
    { id: "location", category: "Weather & Time", name: "Location & Clock", desc: "Configured city, local time & current date.", defaultSpan: 1, minSpan: 1, maxSpan: 1, defaultSize: "1x1", allowedSizes: ["1x1"], resizable: false },
    { id: "calendar_next", category: "Productivity & Schedule", name: "Next Events", desc: "Upcoming events from local & connected calendars.", defaultSpan: 2, minSpan: 2, maxSpan: 2, defaultSize: "2x1", allowedSizes: ["2x1", "2x2"], resizable: false },
    { id: "tasks", category: "Productivity & Schedule", name: "Tasks & Notes", desc: "Pending tasks, active reminders & saved notes.", defaultSpan: 2, minSpan: 2, maxSpan: 2, defaultSize: "2x1", allowedSizes: ["2x1", "2x2"], resizable: false },
  ];
  const getWidgetMeta = (wid) => WIDGET_CATALOG.find((w) => w.id === wid) || {
    id: wid, defaultSpan: 1, minSpan: 1, maxSpan: 1, defaultSize: "1x1", allowedSizes: ["1x1"], resizable: false,
  };
  const getWidgetPresetSize = (wid) => {
    const meta = getWidgetMeta(wid);
    const saved = state.widgetSizes[wid] || {};
    if (saved.size && meta.allowedSizes.includes(saved.size)) return saved.size;
    if (saved.height && Number(saved.height) >= 125 && meta.allowedSizes.includes("2x2")) return "2x2";
    return meta.defaultSize || "1x1";
  };

  const TOOL_GROUPS = [
    "Core & Web",
    "Calendar & Schedule",
    "Productivity & Tasks",
    "Files & Memory",
    "System & Integrations",
    "Custom Tools",
  ];

  const CAL_COLORS = ["#e88235", "#38bdf8", "#34d399", "#a78bfa", "#f472b6", "#fbbf24"];
  const VIEW_IDS = {
    chat: "viewChat",
    calendar: "viewCalendar",
    tasks: "viewTasks",
    tools: "viewTools",
    models: "viewModels",
    memory: "viewMemory",
    agents: "viewAgents",
    docker: "viewDocker",
  };

  const state = {
    themes: [],
    accessories: [],
    mascots: [],
    prefs: null,
    activeView: "chat",
    messages: [],
    conversations: [],
    currentConvId: null,
    currentConvTitle: "New Conversation",
    searchMode: "auto",
    autoSpeak: false,
    opticalRecall: false,
    opticalOcr: false,
    docRag: false,
    pendingImages: [],
    pendingDocs: [],
    visionReady: false,
    activeAgentId: null,
    enabledAgents: [],
    floatAgentId: null,
    floatMessages: [],
    widgets: ["model_speed", "ram", "cpu", "calendar_next"],
    widgetSizes: {},
    autoSortWidgets: true,
    draggingWidget: null,
    lastWidgetData: null,
    rightDockOpen: true,
    chatCompanionOpen: true,
    smallScreenDockOverride: false,
    leftRailCollapsed: false,
    alwaysShowMascot: true,
    uiTier: "auto",
    effectiveUiTier: "full",
    hostRamTier: "16gb",
    voiceSilenceS: 5,
    autoCompactPct: 82,
    allowCalendarWrites: false,
    ctxInfo: { current_ctx: 4096, current_kv_quant: "q4_0", optimal_ctx: 8192, optimal_kv_quant: "q4_0", reason: "" },
    editingItem: null,
    deleteArmed: false,
    pollTimerId: null,
    toolsCache: [],
    modelsData: null,
    modelsQuery: "",
    modelsSort: "default",
    modelsSortDir: "desc",
    modelsTask: "all",
    viewModelsQuery: "",
    viewModelsSort: "default",
    viewModelsSortDir: "desc",
    viewModelsTask: "all",
    toolsFilter: "all",
    toolsModalQuery: "",
    settingsToolsFilter: "all",
    settingsToolsQuery: "",
    viewToolsFilter: "all",
    viewToolsQuery: "",
    widgetsSearchQuery: "",
    calMode: "month",
    calCursor: new Date(),
    calHiddenSources: new Set(),
    calEventsCache: [],
    calSourcesCache: [],
    railSearchQuery: "",
    activeModel: "local",
    abortCtrl: null,
    lastActivity: Date.now(),
    previewing: false,
    busy: false,
    speakingAudio: false,
  };

  // --- 16x16 Pixel-Art Weather Icons (extracted to ui_weather.js) ---
  const renderPixelWeather = (canvas, iconState) => {
    if (window.renderPixelWeather) window.renderPixelWeather(canvas, iconState);
  };

  const FLOAT_POS_KEY = "nadia_float_mascot_pos";

  const clampFloatPos = (left, top) => {
    const el = $("floatingMascot");
    const w = (el && el.offsetWidth) || 86;
    const h = (el && el.offsetHeight) || 96;
    return {
      left: Math.max(8, Math.min(window.innerWidth - w - 8, left)),
      top: Math.max(56, Math.min(window.innerHeight - h - 8, top)),
    };
  };

  const positionFloatChatNearMascot = () => {
    const pop = $("floatingChatPop");
    const buddy = $("floatingMascot");
    if (!pop || !buddy || pop.classList.contains("hidden")) return;
    const br = buddy.getBoundingClientRect();
    const pw = Math.min(360, window.innerWidth - 24);
    const ph = Math.min(420, window.innerHeight - 110);
    let left = br.right - pw;
    if (left < 12) left = Math.min(window.innerWidth - pw - 12, br.left);
    let top = br.top - ph - 10;
    if (top < 56) top = Math.min(window.innerHeight - ph - 12, br.bottom + 10);
    pop.style.left = `${Math.max(12, Math.min(window.innerWidth - pw - 12, left))}px`;
    pop.style.top = `${Math.max(56, Math.min(window.innerHeight - ph - 12, top))}px`;
    pop.style.right = "auto";
    pop.style.bottom = "auto";
  };

  const applySavedFloatPos = () => {
    const el = $("floatingMascot");
    if (!el) return;
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(FLOAT_POS_KEY) || "null"); } catch (_) {}
    if (saved && typeof saved.left === "number" && typeof saved.top === "number") {
      const c = clampFloatPos(saved.left, saved.top);
      el.style.left = `${c.left}px`;
      el.style.top = `${c.top}px`;
      el.style.right = "auto";
      el.style.bottom = "auto";
    } else {
      const rightOffset = state.rightDockOpen && window.innerWidth > 960 ? 320 : 18;
      el.style.left = "auto";
      el.style.top = "auto";
      el.style.right = `${rightOffset}px`;
      el.style.bottom = "18px";
    }
    positionFloatChatNearMascot();
  };

  const renderMessageText = (container, text) => {
    container.textContent = "";
    const tokenRe = /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|`([^`]+)`|\*\*([^*]+)\*\*|(https?:\/\/[^\s<>[\]()'"`]+)/g;
    const src = String(text || "");
    let lastIdx = 0;
    let m;
    while ((m = tokenRe.exec(src)) !== null) {
      if (m.index > lastIdx) {
        container.appendChild(document.createTextNode(src.slice(lastIdx, m.index)));
      }
      if (m[1] && m[2]) {
        // Markdown link: [label](https://...)
        const a = document.createElement("a");
        a.className = "chat-link";
        a.href = m[2].replace(/[.,;!?]+$/, "");
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = m[1];
        container.appendChild(a);
      } else if (m[3]) {
        const code = document.createElement("code");
        code.textContent = m[3];
        container.appendChild(code);
      } else if (m[4]) {
        const strong = document.createElement("strong");
        strong.textContent = m[4];
        container.appendChild(strong);
      } else if (m[5]) {
        const cleanUrl = m[5].replace(/[.,;!?]+$/, "");
        const trail = m[5].slice(cleanUrl.length);
        const a = document.createElement("a");
        a.className = "chat-link";
        a.href = cleanUrl;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = cleanUrl;
        container.appendChild(a);
        if (trail) container.appendChild(document.createTextNode(trail));
      }
      lastIdx = tokenRe.lastIndex;
    }
    if (lastIdx < src.length) {
      container.appendChild(document.createTextNode(src.slice(lastIdx)));
    }
  };

  const setPressed = (btn, val) => { if (btn) btn.setAttribute("aria-pressed", val ? "true" : "false"); };
  const pad2 = (n) => String(n).padStart(2, "0");
  const isoDate = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;

  const setSearchMode = (mode) => {
    state.searchMode = mode || "auto";
    $("segSearch").querySelectorAll(".seg-btn").forEach((b) => setPressed(b, b.dataset.mode === state.searchMode));
  };

  const persistLayoutPrefs = async (extra = {}) => {
    try {
      await fetch("/nadia/ui/prefs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          widgets: state.widgets,
          widget_sizes: state.widgetSizes,
          auto_sort_widgets: state.autoSortWidgets,
          widget_location: ($("inpWidgetCity").value || "").trim(),
          right_dock_open: state.rightDockOpen,
          chat_companion_open: state.chatCompanionOpen,
          left_rail_collapsed: state.leftRailCollapsed,
          always_show_mascot: state.alwaysShowMascot,
          ui_tier: state.uiTier,
          voice_silence_s: state.voiceSilenceS,
          auto_compact_pct: state.autoCompactPct,
          ...extra,
        }),
      });
    } catch (_) {}
  };

  const applyLayoutState = () => {
    const isChat = state.activeView === "chat";
    const isSmallScreen = window.innerWidth <= 960;
    const dockOpen = isChat && (isSmallScreen ? state.smallScreenDockOverride : state.chatCompanionOpen);
    $("companionDock").classList.toggle("collapsed", !dockOpen);
    if ($("btnChatDockShow")) $("btnChatDockShow").classList.toggle("hidden", !isChat || dockOpen);
    $("leftRail").classList.toggle("collapsed", Boolean(state.leftRailCollapsed));
    const isLite = state.effectiveUiTier === "lite";
    $("workspaceRoot").classList.toggle("ui-lite", isLite);
    const showFloat = !isLite && state.alwaysShowMascot && !isChat;
    if ($("floatingMascot")) $("floatingMascot").classList.toggle("hidden", !showFloat);
    if (!showFloat && $("floatingChatPop")) $("floatingChatPop").classList.add("hidden");
    if (showFloat) applySavedFloatPos();
    setPressed($("btnAlwaysMascot"), state.alwaysShowMascot);
    setPressed($("btnAlwaysMascotWidgets"), state.alwaysShowMascot);
    setPressed($("btnAutoSortWidgets"), state.autoSortWidgets);
    if ($("segUiTier")) {
      $("segUiTier").querySelectorAll(".seg-btn").forEach((b) => setPressed(b, b.dataset.tier === state.uiTier));
    }
    if ($("uiTierHint")) {
      $("uiTierHint").textContent = `Host: ${state.hostRamTier} · Active: ${state.effectiveUiTier.toUpperCase()}`;
    }
  };

  const restartPollTimer = () => {
    if (state.pollTimerId) clearInterval(state.pollTimerId);
    const ms = state.effectiveUiTier === "lite" ? 10000 : 3000;
    state.pollTimerId = setInterval(pollWidgets, ms);
  };

  const syncHeroVisibility = () => {
    const hero = $("chatHero");
    if (hero) hero.classList.toggle("hidden", !(state.messages.length === 0 && $("chatLog").children.length === 0));
  };

  const setMascotState = (next, detail) => {
    mascot.setState(next);
    $("stateBadge").textContent = next;
    if ($("floatStateBadge")) $("floatStateBadge").textContent = next;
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
    if ($("quickThemeLabel")) $("quickThemeLabel").textContent = t.name;
  };

  const setPersonaName = (name) => {
    const clean = (name || "Mochi").trim();
    $("personaTitle").textContent = clean;
    if ($("heroTitle")) $("heroTitle").textContent = clean;
    if ($("floatChatTitle") && !state.floatAgentId) $("floatChatTitle").textContent = `Quick Ask · ${clean}`;
    $("promptInput").placeholder = `Message ${clean}… (or paste a calendar .ics link)`;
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
    syncHeroVisibility();
    $("chatScroll").scrollTop = $("chatScroll").scrollHeight;
    return div;
  };

  const appendMeta = (container, meta) => {
    let wrap = container.querySelector(".msg-meta");
    if (!wrap) { wrap = document.createElement("div"); wrap.className = "msg-meta"; container.appendChild(wrap); }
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
    if (Array.isArray(meta.docs) && meta.docs.length) {
      meta.docs.slice(0, 4).forEach((d) => {
        const p = document.createElement("span");
        p.className = "pill";
        p.textContent = `doc: ${d.citation || d.doc_id}`;
        wrap.appendChild(p);
      });
    }
    if (Array.isArray(meta.handbook) && meta.handbook.length) {
      const p = document.createElement("span");
      p.className = "pill";
      p.textContent = `offline handbook: ${meta.handbook.length}`;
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
    if (Array.isArray(meta.a2ui) && meta.a2ui.length && window.NadiaA2UI) {
      meta.a2ui.forEach((surf) => {
        const node = window.NadiaA2UI.renderSurface(surf, (s, act, inp, elRef) => {
          window.NadiaA2UI.dispatchAction(s, act, inp, elRef, {
            openTab: (tab) => { if (typeof switchView === "function") switchView(tab); },
            openQr: () => { if (window.NadiaModernUX) window.NadiaModernUX.openPairQr(); },
            sendPrompt: (txt) => {
              const box = document.getElementById("promptInput") || document.getElementById("inpMsg");
              if (box) { box.value = txt; box.focus(); }
            },
            onUpdated: () => {
              if (window.NadiaMemoryUI) window.NadiaMemoryUI.refresh();
              if (window.NadiaModernUX) window.NadiaModernUX.refreshMemoryBadge();
            },
          });
        });
        if (node) container.appendChild(node);
      });
    }
  };

  const extractSentence = (buf) => {
    const m = buf.match(/^([\s\S]{16,}?[.!?])(?:\s+|$)/);
    return m ? [m[1], buf.slice(m[0].length)] : [null, buf];
  };

  const closeAllDrawers = () => {
    ["drawer", "chatsDrawer", "toolsDrawer", "settingsDrawer", "widgetExpandDrawer", "itemEditModal", "ctxPopover", "drawerBackdrop", "quickModelMenu"].forEach((id) => {
      if ($(id)) $(id).classList.add("hidden");
    });
    state.editingItem = null;
    state.deleteArmed = false;
    $("leftRail").classList.remove("mobile-open");
  };

  // --- Context Window Meter & Auto-Compact via nadia-vision ---
  const estimateUsedTokens = (extraText = "") => {
    const chars = state.messages.reduce((acc, m) => acc + String(m.content || "").length, 0) + String(extraText || "").length;
    return Math.ceil(chars / 3.8) + 350;
  };

  const updateCtxMeter = (extraText = "") => {
    const ci = state.ctxInfo || {};
    const maxCtx = Math.max(1024, Number(ci.current_ctx) || 4096);
    const used = estimateUsedTokens(extraText);
    const pct = Math.min(100, Math.round((used / maxCtx) * 100));
    if ($("ctxPillText")) $("ctxPillText").textContent = `Ctx ${used.toLocaleString()}/${Math.round(maxCtx / 1024)}k · ${pct}%`;
    if ($("ctxPillFill")) $("ctxPillFill").style.width = `${pct}%`;
    if ($("ctxKvBadge")) $("ctxKvBadge").textContent = ci.current_kv_quant || "q4_0";
    if ($("ctxPopStats")) $("ctxPopStats").textContent = `${used.toLocaleString()} / ${maxCtx.toLocaleString()} est. tokens (${pct}% full · auto-compact at ${state.autoCompactPct}%)`;
    if ($("ctxPopBar")) $("ctxPopBar").style.width = `${Math.max(2, pct)}%`;
    if ($("ctxOptNote")) $("ctxOptNote").textContent = ci.reason || `Recommended optimal context: ${(ci.optimal_ctx || maxCtx).toLocaleString()} tokens (${ci.optimal_kv_quant || "q4_0"}).`;
    return { used, maxCtx, pct };
  };

  const compactContextWithVision = async (auto = false) => {
    if (state.messages.length < 4) {
      if (!auto) addMessage("system-note", "Chat is already compact (fewer than 4 messages).");
      return false;
    }
    const archiveSlice = state.messages.slice(0, -3);
    const keptSlice = state.messages.slice(-3);
    const beforeTok = estimateUsedTokens();
    try {
      const r = await fetch("/nadia/archive/render", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: "companion",
          turn_range: `1-${archiveSlice.length}`,
          turns: archiveSlice,
          tags: ["auto-compact", "companion", state.currentConvTitle.toLowerCase()],
          summary: archiveSlice.map((m) => `${m.role}: ${m.content}`).join(" | ").slice(0, 600),
        }),
      });
      if (!r.ok) return false;
      const d = await r.json();
      state.opticalRecall = true;
      setPressed($("btnOptical"), true);
      state.messages = [
        {
          role: "assistant",
          content: `[Compacted ${archiveSlice.length} earlier message(s) into ${d.count || 1} nadia-vision optical page(s). Enable Optical recall to query exact earlier details.]`,
        },
        ...keptSlice,
      ];
      await persistCurrentConversation();
      const afterTok = estimateUsedTokens();
      updateCtxMeter();
      addMessage(
        "system-note",
        `${auto ? "Auto-compacted" : "Compacted"} ${archiveSlice.length} earlier message(s) into nadia-vision PNG memory (~${Math.max(0, beforeTok - afterTok)} tokens freed).`,
      );
      return true;
    } catch (_) {
      return false;
    }
  };

  const switchView = (viewName) => {
    const target = VIEW_IDS[viewName] ? viewName : "chat";
    state.activeView = target;
    Object.entries(VIEW_IDS).forEach(([name, elId]) => $(elId).classList.toggle("hidden", name !== target));
    document.querySelectorAll(".rail-nav .rail-item").forEach((b) => b.classList.toggle("active", b.dataset.view === target));
    $("leftRail").classList.remove("mobile-open");
    if ($("calEventPopover")) $("calEventPopover").classList.add("hidden");

    if (target === "chat") $("convTitle").textContent = state.currentConvTitle;
    else if (target === "calendar") { $("convTitle").textContent = "Calendar"; loadCalendarView(); }
    else if (target === "tasks") { $("convTitle").textContent = "Tasks & Notes"; loadTasksView(); }
    else if (target === "tools") { $("convTitle").textContent = "Hot / Cold Tools"; renderToolsInto($("viewToolsList"), state.viewToolsFilter, state.viewToolsQuery, $("viewToolsCount"), true); }
    else if (target === "models") { $("convTitle").textContent = "Models Cookbook"; loadModelsInto($("viewModelsList"), $("viewModelsNote"), "view"); }
    else if (target === "memory") { $("convTitle").textContent = "Optical Memory"; loadMemoryView(); }
    else if (target === "agents") {
      $("convTitle").textContent = "Persona Agents";
      if (window.NadiaAgentsDocker) {
        window.NadiaAgentsDocker.loadAgentsView({
          onSelectAgent: async (a) => { await selectAgentForChat(a, { freshChat: true }); },
          onAgentsChanged: (agents) => { refreshChatPersonaPicker(agents); },
        });
      }
    } else if (target === "docker") {
      $("convTitle").textContent = document.body.classList.contains("ui-pro") ? "Services (Docker)" : "Home Apps";
      if (window.NadiaAgentsDocker) {
        window.NadiaAgentsDocker.loadDockerView({
          onAskChat: (prompt) => {
            switchView("chat");
            sendMessage(prompt);
          },
        });
      }
    }
    applyLayoutState();
    syncFloatingChatPersona(target);
    mascot.render();
  };

  // --- Conversations ---
  const setActiveConvTitle = (title) => {
    state.currentConvTitle = title || "New Conversation";
    if (state.activeView === "chat") $("convTitle").textContent = state.currentConvTitle;
  };

  const renderRailChats = () => {
    const box = $("railChatsList");
    if (!box) return;
    const q = (state.railSearchQuery || "").trim().toLowerCase();
    const rows = state.conversations.filter((c) => !q || String(c.title || "").toLowerCase().includes(q));
    box.innerHTML = "";
    if (!rows.length) {
      const hint = document.createElement("div");
      hint.className = "hint";
      hint.style.padding = "4px 6px";
      hint.textContent = q ? "No matching chats." : "No saved chats yet.";
      box.appendChild(hint);
      return;
    }
    rows.slice(0, 30).forEach((c) => {
      const btn = document.createElement("div");
      btn.className = "rail-chat-btn" + (c.id === state.currentConvId ? " active" : "");
      const ti = document.createElement("span");
      ti.className = "rail-chat-title";
      ti.textContent = c.title || "Untitled";
      btn.addEventListener("click", () => loadConversation(c.id));
      const del = document.createElement("button");
      del.type = "button";
      del.className = "rail-chat-del";
      del.textContent = "✕";
      del.addEventListener("click", async (e) => {
        e.stopPropagation();
        await fetch(`/nadia/ui/conversations/${encodeURIComponent(c.id)}`, { method: "DELETE" });
        if (c.id === state.currentConvId) startNewConversation();
        await refreshConversations();
      });
      btn.appendChild(ti);
      btn.appendChild(del);
      box.appendChild(btn);
    });
  };

  const refreshConversations = async () => {
    try {
      const data = await (await fetch("/nadia/ui/conversations")).json();
      state.conversations = Array.isArray(data.conversations) ? data.conversations : [];
      renderRailChats();
    } catch (_) {}
  };

  const persistCurrentConversation = async () => {
    if (!state.messages.length) return;
    if (!state.currentConvId) {
      try {
        const r = await fetch("/nadia/ui/conversations", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: "", agent_id: state.activeAgentId || null }),
        });
        if (r.ok) state.currentConvId = (await r.json()).id;
      } catch (_) { return; }
    }
    try {
      const r = await fetch(`/nadia/ui/conversations/${encodeURIComponent(state.currentConvId)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: state.messages, agent_id: state.activeAgentId || null }),
      });
      if (r.ok) setActiveConvTitle((await r.json()).title);
      await refreshConversations();
    } catch (_) {}
  };

  const startNewConversation = () => {
    state.currentConvId = null;
    state.messages = [];
    state.pendingImages = [];
    state.pendingDocs = [];
    if (typeof renderAttachChips === "function") renderAttachChips();
    speech.stop();
    $("chatLog").innerHTML = "";
    setActiveConvTitle("New Conversation");
    switchView("chat");
    syncHeroVisibility();
    renderRailChats();
    if (typeof updateCtxMeter === "function") updateCtxMeter();
    setMascotState("idle");
  };

  const selectAgentForChat = async (agentOrNull, { freshChat = true } = {}) => {
    const defName = (state.prefs && state.prefs.persona_name) || "Mochi";
    const defMascot = (state.prefs && state.prefs.mascot_id) || "shiba-default";
    if (!agentOrNull) {
      state.activeAgentId = null;
      if ($("activeAgentBadge")) {
        $("activeAgentBadge").textContent = "Default";
        $("activeAgentBadge").title = "";
      }
      if ($("quickPersonaLabel")) $("quickPersonaLabel").textContent = defName;
      await loadPackAndApply(defMascot);
      setPersonaName(defName);
      if ($("heroTitle")) $("heroTitle").textContent = `${defName} · Local-first · Private on your device`;
      if (freshChat) startNewConversation();
      return;
    }
    const displayName = (agentOrNull.persona_name || agentOrNull.name || agentOrNull.id).trim();
    const roleLabel = agentOrNull.persona_name && agentOrNull.persona_name !== agentOrNull.name
      ? agentOrNull.name
      : "Local specialist";
    state.activeAgentId = agentOrNull.id;
    if ($("activeAgentBadge")) {
      $("activeAgentBadge").textContent = `${displayName} ×`;
      $("activeAgentBadge").title = "Click to reset to default companion";
    }
    if ($("quickPersonaLabel")) $("quickPersonaLabel").textContent = displayName;
    if (agentOrNull.mascot_id) await loadPackAndApply(agentOrNull.mascot_id);
    setPersonaName(displayName);
    if ($("heroTitle")) {
      const shortDesc = agentOrNull.tagline || agentOrNull.description || "Private on your device";
      $("heroTitle").textContent = `${displayName} · ${roleLabel} — ${shortDesc}`;
    }
    // Always start a fresh 0-context conversation when switching persona
    if (freshChat) startNewConversation();
  };

  const refreshChatPersonaPicker = async (preloadedAgents) => {
    const wrap = $("personaPickerWrap");
    const menu = $("quickPersonaMenu");
    const label = $("quickPersonaLabel");
    if (!wrap || !menu) return;
    let agents = Array.isArray(preloadedAgents) ? preloadedAgents : [];
    if (!Array.isArray(preloadedAgents)) {
      try {
        const data = await (await fetch("/nadia/ui/agents")).json();
        agents = Array.isArray(data.agents) ? data.agents : [];
      } catch (_) {
        agents = [];
      }
    }
    const enabled = agents.filter((a) => a.enabled);
    state.enabledAgents = enabled;
    wrap.classList.toggle("hidden", !enabled.length);
    const defName = (state.prefs && state.prefs.persona_name) || "Mochi";
    if (label && !state.activeAgentId) label.textContent = defName;
    menu.textContent = "";

    const addOption = (title, sub, active, onClick) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "model-opt-btn persona-opt-btn" + (active ? " active" : "");
      const t = document.createElement("strong");
      t.textContent = title;
      const s = document.createElement("span");
      s.className = "hint";
      s.style.display = "block";
      s.textContent = sub;
      btn.append(t, s);
      btn.addEventListener("click", async () => {
        menu.classList.add("hidden");
        await onClick();
      });
      menu.appendChild(btn);
    };

    addOption(`${defName} (Default)`, "Main companion · starts fresh chat", !state.activeAgentId, () =>
      selectAgentForChat(null, { freshChat: true })
    );
    enabled.forEach((a) => {
      const dn = (a.persona_name || a.name || a.id).trim();
      const role = a.persona_name && a.persona_name !== a.name ? a.name : (a.tagline || a.description || "Agent");
      addOption(dn, role, state.activeAgentId === a.id, () =>
        selectAgentForChat(a, { freshChat: true })
      );
    });
    syncFloatingChatPersona(state.activeView);
  };

  const refreshAgentTaskBadge = async () => {
    const badge = $("badgeNavAgents");
    if (!badge) return;
    try {
      const data = await (await fetch("/nadia/ui/agents/tasks?limit=1")).json();
      const n = Number(data.active_count || 0);
      badge.textContent = String(n);
      badge.classList.toggle("hidden", n <= 0);
    } catch (_) {}
  };

  const loadConversation = async (convId) => {
    try {
      const r = await fetch(`/nadia/ui/conversations/${encodeURIComponent(convId)}`);
      if (!r.ok) return;
      const conv = await r.json();
      if (conv.agent_id) {
        try {
          const ar = await fetch(`/nadia/ui/agents/${encodeURIComponent(conv.agent_id)}`);
          if (ar.ok) await selectAgentForChat((await ar.json()).agent, { freshChat: false });
        } catch (_) {}
      } else if (state.activeAgentId) {
        await selectAgentForChat(null, { freshChat: false });
      }
      state.currentConvId = conv.id;
      state.messages = Array.isArray(conv.messages) ? conv.messages : [];
      setActiveConvTitle(conv.title);
      $("chatLog").innerHTML = "";
      state.messages.forEach((m) => addMessage(m.role, m.content));
      syncHeroVisibility();
      closeAllDrawers();
      switchView("chat");
      renderRailChats();
    } catch (_) {}
  };

  const openChatsDrawer = async () => {
    closeAllDrawers();
    $("chatsDrawer").classList.remove("hidden");
    $("drawerBackdrop").classList.remove("hidden");
    const list = $("chatsList");
    list.innerHTML = "<p class='hint'>Loading conversations…</p>";
    await refreshConversations();
    list.innerHTML = "";
    if (!state.conversations.length) {
      list.innerHTML = "<p class='hint'>No saved conversations yet. Start chatting!</p>";
      return;
    }
    state.conversations.forEach((c) => {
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
      meta.appendChild(t); meta.appendChild(s);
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
      row.appendChild(meta); row.appendChild(del);
      list.appendChild(row);
    });
  };

  // --- Grouped Tools List Renderer ---
  const renderToolsRows = (container, allRows, filter = "all", query = "", countEl = null) => {
    const q = String(query || "").trim().toLowerCase();
    const rows = allRows.filter((t) => {
      if (filter === "hot" && t.temperature !== "hot") return false;
      if (filter === "cold" && t.temperature !== "cold") return false;
      if (filter === "custom" && !t.custom) return false;
      if (filter === "disabled" && t.enabled !== false) return false;
      if (q) {
        const hay = `${t.name || ""} ${t.description || ""} ${t.category || ""} ${t.signature || ""} ${t.temperature || ""} ${t.custom ? "custom" : ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (countEl) countEl.textContent = `${rows.length} / ${allRows.length}`;
    container.innerHTML = "";
    if (!rows.length && !((filter === "all" || filter === "custom" || filter === "cold") && (state.connectorsCache || []).length)) {
      container.innerHTML = "<p class='hint'>No tools match your search or filter.</p>";
      return;
    }

    const grouped = new Map();
    TOOL_GROUPS.forEach((g) => grouped.set(g, []));
    rows.forEach((t) => {
      const cat = t.category || (t.custom ? "Custom Tools" : "System & Integrations");
      if (!grouped.has(cat)) grouped.set(cat, []);
      grouped.get(cat).push(t);
    });

    grouped.forEach((items, catName) => {
      if (!items.length) return;
      const gh = document.createElement("div");
      gh.className = "group-header";
      const gTitle = document.createElement("span");
      gTitle.textContent = catName;
      const gBadge = document.createElement("span");
      gBadge.className = "mini-badge";
      gBadge.textContent = `${items.length}`;
      gh.appendChild(gTitle);
      gh.appendChild(gBadge);
      container.appendChild(gh);

      items.forEach((t) => {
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
        main.appendChild(title); main.appendChild(desc);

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
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: nextEn }),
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
        row.appendChild(main); row.appendChild(actions);
        container.appendChild(row);
      });
    });

    if (filter === "all" || filter === "custom" || filter === "cold") {
      const conns = (state.connectorsCache || []).filter((c) => {
        if (!q) return true;
        return `${c.name || ""} ${c.id || ""} ${c.description || ""} ${c.base_url || ""} connector draft`.toLowerCase().includes(q);
      });
      if (conns.length) {
        const gh = document.createElement("div");
        gh.className = "group-header";
        const gTitle = document.createElement("span");
        gTitle.textContent = "Connectors & Drafts";
        const gBadge = document.createElement("span");
        gBadge.className = "mini-badge";
        gBadge.textContent = `${conns.length}`;
        gh.appendChild(gTitle);
        gh.appendChild(gBadge);
        container.appendChild(gh);
        conns.forEach((c) => {
          const row = document.createElement("div");
          row.className = "tool-row";
          const main = document.createElement("div");
          main.className = "tool-row-main";
          const title = document.createElement("div");
          title.className = "tool-row-title";
          title.appendChild(document.createTextNode(`${c.name} (${c.id})`));
          const stB = document.createElement("span");
          stB.className = `mini-badge ${c.enabled ? "hot" : "cold"}`;
          stB.textContent = c.enabled ? "Active" : "Draft";
          title.appendChild(stB);
          const desc = document.createElement("div");
          desc.className = "tool-row-desc";
          desc.textContent = `${c.base_url || ""}${c.description ? " — " + c.description : ""}`;
          main.appendChild(title); main.appendChild(desc);
          const actions = document.createElement("div");
          actions.className = "tool-row-actions";
          const cfgBtn = document.createElement("button");
          cfgBtn.type = "button";
          cfgBtn.className = "pill-btn primary-soft";
          cfgBtn.textContent = "Configure →";
          cfgBtn.addEventListener("click", () => {
            closeAllDrawers();
            openSettings("integrations");
          });
          actions.appendChild(cfgBtn);
          row.appendChild(main); row.appendChild(actions);
          container.appendChild(row);
        });
      }
    }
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
      state.connectorsCache = data.connectors || [];
      if ($("badgeNavTools")) {
        $("badgeNavTools").textContent = `${data.count || 0}`;
        $("badgeNavTools").classList.remove("hidden");
      }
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

  const openItemDetailDrawer = (item) => {
    closeAllDrawers();
    state.editingItem = { ...item };
    state.deleteArmed = false;
    $("itemEditTitle").textContent = item.kind === "note" ? `Note #${item.id}` : `${item.label} #${item.id}`;
    $("itemEditKindBadge").textContent = item.kind === "note" ? "Note" : `${item.label} · ${item.done ? "done" : "pending"}`;
    $("itemEditMeta").textContent = item.created_at ? `Saved: ${String(item.created_at).replace("T", " ")}` : "";
    $("inpEditItemText").value = item.text || "";
    const showWhen = item.kind === "reminder";
    $("lblEditItemWhen").classList.toggle("hidden", !showWhen);
    if (showWhen) $("inpEditItemWhen").value = item.when || "";
    const doneBtn = $("btnToggleItemEditDone");
    if (item.kind === "note") {
      doneBtn.classList.add("hidden");
    } else {
      doneBtn.classList.remove("hidden");
      doneBtn.textContent = item.done ? "Mark Pending" : "Mark Done";
    }
    const delBtn = $("btnDeleteItemEdit");
    delBtn.textContent = "Delete";
    delBtn.classList.remove("confirming");
    $("itemEditModal").classList.remove("hidden");
    $("drawerBackdrop").classList.remove("hidden");
    $("inpEditItemText").focus();
  };

  const openHaModal = (cw) => {
    closeAllDrawers();
    const drawer = $("widgetExpandDrawer");
    const titleEl = $("widgetExpandTitle");
    const actionBtn = $("widgetExpandAction");
    const body = $("widgetExpandBody");
    titleEl.textContent = cw.title || "Home Assistant";
    actionBtn.textContent = "Refresh";
    actionBtn.classList.remove("hidden");
    actionBtn.onclick = async () => {
      await pollWidgets();
      const fresh = ((state.lastWidgetData && state.lastWidgetData.connector_widgets) || [])
        .find((x) => x.id === cw.id);
      if (fresh) openHaModal(fresh);
    };
    body.innerHTML = "";
    const summ = cw.details || {};
    const hero = document.createElement("div");
    hero.className = "tool-row";
    hero.textContent = `${summ.headline || cw.value || "Connected"} · ${summ.sub || cw.sub || ""}`;
    body.appendChild(hero);

    const cats = summ.categories || {};
    const sections = [
      ["lights", "Lights"],
      ["media", "TV / Media"],
      ["switches", "Switches"],
      ["climate", "Climate"],
      ["covers_locks", "Covers & Locks"],
      ["sensors", "Sensors"],
    ];
    sections.forEach(([key, label]) => {
      const items = Array.isArray(cats[key]) ? cats[key] : [];
      if (!items.length) return;
      const hdr = document.createElement("div");
      hdr.className = "widget-label";
      hdr.style.marginTop = "10px";
      hdr.textContent = `${label} (${items.length})`;
      body.appendChild(hdr);
      items.forEach((item) => {
        const row = document.createElement("div");
        row.className = "tool-row";
        row.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:8px;";
        const left = document.createElement("div");
        left.style.cssText = "flex:1;min-width:0;";
        const nm = document.createElement("div");
        nm.style.cssText = "font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";
        nm.textContent = item.name || item.entity_id;
        const st = document.createElement("div");
        st.className = "hint";
        st.textContent = `${item.entity_id} · ${item.state || "unknown"}`;
        left.appendChild(nm); left.appendChild(st);
        row.appendChild(left);
        if (item.controllable) {
          const isOn = String(item.state || "").toLowerCase() === "on";
          const btn = mkMiniBtn(isOn ? "Turn Off" : "Turn On", async () => {
            btn.disabled = true;
            const resp = await fetch("/nadia/ui/ha/action", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                entity_id: item.entity_id,
                action: isOn ? "turn_off" : "turn_on",
              }),
            });
            if (resp.ok) {
              await pollWidgets();
              const fresh = ((state.lastWidgetData && state.lastWidgetData.connector_widgets) || [])
                .find((x) => x.id === cw.id);
              if (fresh) openHaModal(fresh);
            } else {
              btn.disabled = false;
            }
          });
          row.appendChild(btn);
        }
        body.appendChild(row);
      });
    });

    drawer.classList.remove("hidden");
    $("drawerBackdrop").classList.remove("hidden");
  };

  // --- Expandable Floating Widget Windows (Calendar / Tasks / Weather) ---
  const openWidgetExpand = async (kind) => {
    closeAllDrawers();
    const drawer = $("widgetExpandDrawer");
    const titleEl = $("widgetExpandTitle");
    const actionBtn = $("widgetExpandAction");
    const body = $("widgetExpandBody");
    body.innerHTML = "<p class='hint'>Loading…</p>";
    actionBtn.classList.add("hidden");
    drawer.classList.remove("hidden");
    $("drawerBackdrop").classList.remove("hidden");

    if (kind === "weather") {
      titleEl.textContent = "Weather Forecast";
      const w = (state.lastWidgetData && state.lastWidgetData.weather) || null;
      if (!w || !w.configured) {
        body.innerHTML = "<p class='hint'>Set your city in Settings → Widgets to see live weather and 5-day forecast.</p>";
        actionBtn.textContent = "Open Settings";
        actionBtn.classList.remove("hidden");
        actionBtn.onclick = () => openSettings("widgets");
        return;
      }
      titleEl.textContent = w.city || "Weather";
      body.innerHTML = "";
      const hero = document.createElement("div");
      hero.className = "wx-hero-card";
      const hcv = document.createElement("canvas");
      renderPixelWeather(hcv, w.icon_state || "sunny");
      const hInfo = document.createElement("div");
      const hTemp = document.createElement("div");
      hTemp.className = "wx-hero-temp";
      hTemp.textContent = w.temp_c != null ? `${w.temp_c.toFixed(1)}°C` : "—";
      const hSub = document.createElement("div");
      hSub.className = "hint";
      hSub.textContent = `${w.condition || ""} · H ${w.high_c ?? "—"}° / L ${w.low_c ?? "—"}°`;
      hInfo.appendChild(hTemp); hInfo.appendChild(hSub);
      hero.appendChild(hcv); hero.appendChild(hInfo);
      body.appendChild(hero);

      const stats = document.createElement("div");
      stats.className = "wx-stats-grid";
      [
        ["Feels like", w.feels_like_c != null ? `${w.feels_like_c.toFixed(1)}°C` : "—"],
        ["Rain chance", w.rain_prob != null ? `${w.rain_prob}%` : "—"],
        ["Wind", w.wind_kmh != null ? `${w.wind_kmh.toFixed(1)} km/h` : "—"],
      ].forEach(([lbl, val]) => {
        const b = document.createElement("div");
        b.className = "wx-stat-box";
        const l = document.createElement("div"); l.className = "wx-stat-label"; l.textContent = lbl;
        const v = document.createElement("div"); v.className = "wx-stat-val"; v.textContent = val;
        b.appendChild(l); b.appendChild(v); stats.appendChild(b);
      });
      body.appendChild(stats);

      if (w.umbrella_advice) {
        const adv = document.createElement("div");
        adv.className = "tool-row";
        adv.textContent = w.umbrella_advice;
        body.appendChild(adv);
      }

      const fc = Array.isArray(w.forecast) ? w.forecast : [];
      if (fc.length) {
        const hdr = document.createElement("div");
        hdr.className = "group-header";
        hdr.textContent = "Upcoming Days";
        body.appendChild(hdr);
        const list = document.createElement("div");
        list.className = "wx-forecast-list";
        fc.forEach((d, idx) => {
          const row = document.createElement("div");
          row.className = "wx-forecast-row";
          const day = document.createElement("div");
          day.className = "wx-forecast-day";
          day.textContent = idx === 0 ? "Today" : (d.day || d.date);
          const cv = document.createElement("canvas");
          renderPixelWeather(cv, d.icon_state || "sunny");
          const cond = document.createElement("div");
          cond.className = "wx-forecast-cond";
          cond.textContent = d.condition || "";
          const rain = document.createElement("div");
          rain.className = "wx-forecast-rain";
          rain.textContent = `${d.rain_prob ?? 0}%`;
          const rng = document.createElement("div");
          rng.className = "wx-forecast-range";
          rng.textContent = `${Math.round(d.low_c)}° / ${Math.round(d.high_c)}°`;
          row.appendChild(day); row.appendChild(cv); row.appendChild(cond); row.appendChild(rain); row.appendChild(rng);
          list.appendChild(row);
        });
        body.appendChild(list);
      }
      return;
    }

    if (kind === "calendar") {
      titleEl.textContent = "Upcoming Events";
      actionBtn.textContent = "Open Calendar →";
      actionBtn.classList.remove("hidden");
      actionBtn.onclick = () => { closeAllDrawers(); switchView("calendar"); };
      const data = await (await fetch("/nadia/ui/calendar/events?range_desc=upcoming")).json();
      body.innerHTML = "";
      const evs = data.events || [];
      if (!evs.length) {
        body.innerHTML = "<p class='hint'>No upcoming events in the next 30 days.</p>";
        return;
      }
      evs.forEach((ev) => {
        const card = document.createElement("div");
        card.className = "event-card";
        const main = document.createElement("div");
        main.className = "event-main";
        const tm = document.createElement("div"); tm.className = "event-time";
        tm.textContent = `${(ev.start_iso || "").replace("T", " ")} → ${(ev.end_iso || "").slice(11, 16)}`;
        const ti = document.createElement("div"); ti.className = "event-title"; ti.textContent = ev.title || "Untitled";
        const sub = document.createElement("div"); sub.className = "hint";
        sub.textContent = [ev.calendar || "local", ev.location || ""].filter(Boolean).join(" · ");
        main.appendChild(tm); main.appendChild(ti);
        if (sub.textContent) main.appendChild(sub);
        card.appendChild(main);
        body.appendChild(card);
      });
      return;
    }

    if (kind === "tasks") {
      titleEl.textContent = "Tasks & Reminders";
      actionBtn.textContent = "Open Tasks →";
      actionBtn.classList.remove("hidden");
      actionBtn.onclick = () => { closeAllDrawers(); switchView("tasks"); };
      const data = await (await fetch("/nadia/ui/tasks")).json();
      body.innerHTML = "";
      const combined = [
        ...(data.todos || []).map((x) => ({ ...x, kind: "todo", label: "Task" })),
        ...(data.reminders || []).map((x) => ({ ...x, kind: "reminder", label: "Reminder" })),
        ...(data.shopping || []).map((x) => ({ ...x, kind: "shopping", label: "Shopping" })),
      ];
      if (!combined.length && !(data.notes || []).length) {
        body.innerHTML = "<p class='hint'>All clear! No pending tasks or notes.</p>";
        return;
      }
      combined.forEach((it) => {
        const row = document.createElement("div");
        row.className = "task-item expandable" + (it.done ? " done" : "");
        const chk = document.createElement("button");
        chk.type = "button";
        chk.className = "task-check-btn";
        setPressed(chk, Boolean(it.done));
        chk.textContent = it.done ? "✓" : "";
        chk.addEventListener("click", async (e) => {
          e.stopPropagation();
          await fetch("/nadia/ui/tasks/toggle", {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: it.kind, id: it.id }),
          });
          openWidgetExpand("tasks");
          pollWidgets();
        });
        const main = document.createElement("div"); main.className = "task-main";
        const txt = document.createElement("div"); txt.className = "task-text"; renderMessageText(txt, it.text || "");
        const badge = document.createElement("span"); badge.className = "mini-badge"; badge.textContent = it.when ? `${it.label} · ${it.when}` : it.label;
        main.appendChild(txt); main.appendChild(badge);
        main.addEventListener("click", () => row.classList.toggle("expanded"));
        const exp = document.createElement("button"); exp.type = "button"; exp.className = "widget-mini-btn"; exp.textContent = "View";
        exp.addEventListener("click", (e) => { e.stopPropagation(); openItemDetailDrawer(it); });
        row.appendChild(chk); row.appendChild(main); row.appendChild(exp);
        body.appendChild(row);
      });
      if ((data.notes || []).length) {
        const hdr = document.createElement("div"); hdr.className = "group-header"; hdr.textContent = "Notes";
        body.appendChild(hdr);
        data.notes.slice().reverse().forEach((n) => {
          const row = document.createElement("div"); row.className = "task-item expandable";
          const main = document.createElement("div"); main.className = "task-main";
          const txt = document.createElement("div"); txt.className = "task-text"; renderMessageText(txt, n.text || "");
          main.appendChild(txt);
          main.addEventListener("click", () => row.classList.toggle("expanded"));
          const exp = document.createElement("button"); exp.type = "button"; exp.className = "widget-mini-btn"; exp.textContent = "View";
          exp.addEventListener("click", (e) => { e.stopPropagation(); openItemDetailDrawer({ ...n, kind: "note", label: "Note" }); });
          row.appendChild(main); row.appendChild(exp);
          body.appendChild(row);
        });
      }
    }
  };

  // --- Shared Models Loader (Search, Sort by Params/Disk/Context, Task Filters & Best-For Tooltips) ---
  const formatCtxTokens = (n) => {
    const v = Number(n) || 0;
    if (v >= 1000000) return `${Math.round(v / 1048576) || 1}M`;
    if (v >= 1024) return `${Math.round(v / 1024)}K`;
    return v > 0 ? String(v) : "—";
  };

  const formatParamsLabel = (m) => {
    if (m.cloud) return "Cloud API";
    const tot = Number(m.total_params_b) || 0;
    const act = Number(m.active_params_b) || 0;
    if (tot <= 0) return "";
    return act > 0 && act < tot ? `${tot}B (${act}B act)` : `${tot}B`;
  };

  const renderModelsList = (box, noteEl, mode = "settings") => {
    const data = state.modelsData;
    if (!data) return;
    const isView = mode === "view";
    const query = String(isView ? state.viewModelsQuery : state.modelsQuery).trim().toLowerCase();
    const sortBy = isView ? state.viewModelsSort : state.modelsSort;
    const sortDir = isView ? state.viewModelsSortDir : state.modelsSortDir;
    const taskFilter = isView ? state.viewModelsTask : state.modelsTask;
    const countEl = $(isView ? "viewModelsCount" : "modelsCount");
    const allModels = Array.isArray(data.models) ? data.models : [];

    const filtered = allModels.filter((m) => {
      if (taskFilter === "ready") {
        if (!(m.active || m.downloaded)) return false;
      } else if (taskFilter !== "all") {
        const tasks = Array.isArray(m.tasks) ? m.tasks.map((t) => String(t).toLowerCase()) : [];
        if (!tasks.includes(taskFilter)) return false;
      }
      if (!query) return true;
      const hay = [
        m.id,
        m.name,
        m.backend,
        m.arch,
        ...(Array.isArray(m.tasks) ? m.tasks : []),
        m.notes,
        m.best_for,
      ].filter(Boolean).join(" ").toLowerCase();
      return hay.includes(query);
    });

    if (sortBy !== "default") {
      const mul = sortDir === "asc" ? 1 : -1;
      filtered.sort((a, b) => {
        if (sortBy === "params") return ((Number(a.total_params_b) || 0) - (Number(b.total_params_b) || 0)) * mul;
        if (sortBy === "disk") return ((Number(a.disk_gb) || 0) - (Number(b.disk_gb) || 0)) * mul;
        if (sortBy === "context") return ((Number(a.max_context) || 0) - (Number(b.max_context) || 0)) * mul;
        return 0;
      });
    }

    if (countEl) countEl.textContent = `${filtered.length} / ${allModels.length}`;
    box.innerHTML = "";
    if (!filtered.length) {
      box.innerHTML = "<p class='hint'>No models match your search or task filter.</p>";
      return;
    }

    filtered.forEach((m) => {
      const row = document.createElement("div"); row.className = "tool-row";
      const main = document.createElement("div"); main.className = "tool-row-main";
      const title = document.createElement("div"); title.className = "tool-row-title";
      title.appendChild(document.createTextNode(m.name));
      if (m.active) { const b = document.createElement("span"); b.className = "mini-badge ok"; b.textContent = "active"; title.appendChild(b); }
      else if (m.downloaded) { const b = document.createElement("span"); b.className = "mini-badge cold"; b.textContent = "ready"; title.appendChild(b); }
      if (m.arch === "moe") { const b = document.createElement("span"); b.className = "mini-badge hot"; b.textContent = "MoE"; title.appendChild(b); }
      const desc = document.createElement("div"); desc.className = "tool-row-desc";
      const metaParts = [m.id];
      const pLbl = formatParamsLabel(m);
      if (pLbl) metaParts.push(pLbl);
      if (!m.cloud) metaParts.push(`${m.disk_gb} GB disk`);
      if (m.max_context) metaParts.push(`${formatCtxTokens(m.max_context)} ctx`);
      metaParts.push(m.backend);
      if (!m.cloud) metaParts.push(`${m.active_ram_gb} GB RAM`);
      desc.textContent = metaParts.join(" · ");
      main.appendChild(title); main.appendChild(desc);
      if (Array.isArray(m.tasks) && m.tasks.length) {
        const tWrap = document.createElement("div"); tWrap.className = "model-task-badges";
        m.tasks.forEach((t) => {
          const tb = document.createElement("span");
          tb.className = "mini-badge";
          tb.textContent = String(t);
          tWrap.appendChild(tb);
        });
        main.appendChild(tWrap);
      }

      const actions = document.createElement("div"); actions.className = "tool-row-actions";
      const tipText = m.best_for || m.notes || "General purpose local model.";
      const infoBtn = document.createElement("button");
      infoBtn.type = "button";
      infoBtn.className = "model-info-tip has-tip tip-align-right";
      infoBtn.dataset.tip = tipText;
      infoBtn.title = tipText;
      infoBtn.setAttribute("aria-label", `Best for: ${m.name}`);
      infoBtn.textContent = "i";
      actions.appendChild(infoBtn);

      if (m.active) { const b = document.createElement("span"); b.className = "pill"; b.textContent = "In use"; actions.appendChild(b); }
      else if (m.cloud) {
        const sw = document.createElement("button"); sw.type = "button"; sw.className = "pill-btn primary-soft"; sw.textContent = "Use Cloud";
        sw.addEventListener("click", () => {
          state.activeModel = m.id;
          if ($("quickModelLabel")) $("quickModelLabel").textContent = m.id;
          noteEl.textContent = `Switched chat target to ${m.id} (per-request cloud API).`;
        });
        actions.appendChild(sw);
      }
      else if (m.downloaded) {
        const sw = document.createElement("button"); sw.type = "button"; sw.className = "pill-btn primary-soft"; sw.textContent = "Switch";
        sw.addEventListener("click", async () => {
          sw.textContent = "Switching…"; sw.disabled = true;
          const r = await fetch("/nadia/ui/models/select", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ model_id: m.id }) });
          const res = await r.json();
          if (r.ok && res.status === "switched") { await loadModelsInto(box, noteEl, mode); pollWidgets(); }
          else { noteEl.textContent = res.command ? `Run: ${res.command}` : `Switch failed: ${res.detail || r.status}`; sw.textContent = "Switch"; sw.disabled = false; }
        });
        actions.appendChild(sw);
        if (state.poolData && state.poolData.multi_model_capable) {
          const slotBtn = document.createElement("button");
          slotBtn.type = "button";
          slotBtn.className = "pill-btn";
          slotBtn.textContent = "Load in Slot";
          slotBtn.addEventListener("click", async () => {
            slotBtn.textContent = "Loading…"; slotBtn.disabled = true;
            const role = Array.isArray(m.tasks) && m.tasks.includes("coding") ? "coding" : "general";
            const r = await fetch("/nadia/models/pool/load", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ model_id: m.id, role }),
            });
            await loadModelPool();
            if (!r.ok) {
              const err = await r.json().catch(() => ({}));
              noteEl.textContent = `Slot load failed: ${err.detail || r.status}`;
            }
            slotBtn.textContent = "Load in Slot"; slotBtn.disabled = false;
          });
          actions.appendChild(slotBtn);
        }
      } else {
        const dl = document.createElement("span");
        dl.className = "mini-badge";
        dl.textContent = `${m.disk_gb} GB`;
        actions.appendChild(dl);
        if (m.downloadable !== false) {
          const dlBtn = document.createElement("button");
          dlBtn.type = "button";
          dlBtn.className = "pill-btn primary-soft";
          dlBtn.textContent = "Download";
          dlBtn.addEventListener("click", async () => {
            dlBtn.textContent = "Downloading…";
            dlBtn.disabled = true;
            if (noteEl) noteEl.textContent = `Downloading ${m.name} (${m.disk_gb} GB)… this may take a few minutes.`;
            try {
              const r = await fetch("/nadia/ui/models/download", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ model_id: m.id }),
              });
              const res = await r.json().catch(() => ({}));
              if (r.ok) {
                await loadModelsInto(box, noteEl, mode);
                if (noteEl) noteEl.textContent = `Downloaded ${m.name}. Click Switch to activate it.`;
              } else {
                if (noteEl) noteEl.textContent = `Download failed: ${res.detail || r.status}`;
                dlBtn.textContent = "Download";
                dlBtn.disabled = false;
              }
            } catch (err) {
              if (noteEl) noteEl.textContent = `Download failed: ${err.message || err}`;
              dlBtn.textContent = "Download";
              dlBtn.disabled = false;
            }
          });
          actions.appendChild(dlBtn);
        } else {
          const man = document.createElement("span");
          man.className = "mini-badge";
          man.textContent = "Manual";
          man.title = "Download manually and register via 'nadia models add'.";
          actions.appendChild(man);
        }
      }
      row.appendChild(main); row.appendChild(actions); box.appendChild(row);
    });
  };

  const renderModelPool = () => {
    const card = $("modelPoolCard");
    const box = $("modelPoolSlots");
    const budgetEl = $("modelPoolBudget");
    const pool = state.poolData;
    if (!card || !box) return;
    const slots = (pool && Array.isArray(pool.slots)) ? pool.slots : [];
    const show = Boolean(pool && (pool.multi_model_capable || slots.length > 1));
    card.classList.toggle("hidden", !show);
    if (!show) return;
    if (budgetEl) {
      const vTxt = pool.vram_budget_gb ? ` · VRAM ${pool.vram_used_gb || 0}/${pool.vram_budget_gb} GB` : "";
      budgetEl.textContent = `RAM ${pool.ram_used_gb || 0}/${pool.ram_budget_gb || 0} GB${vTxt}`;
    }
    box.innerHTML = "";
    if (!slots.length) { box.innerHTML = "<p class='hint'>No active pool slots.</p>"; return; }
    slots.forEach((s) => {
      const row = document.createElement("div"); row.className = "tool-row";
      const main = document.createElement("div"); main.className = "tool-main";
      const head = document.createElement("div"); head.className = "tool-head";
      const nm = document.createElement("strong"); nm.textContent = s.model_id || s.slot_id;
      const badge = document.createElement("span"); badge.className = "mini-badge ok"; badge.textContent = s.role || "general";
      head.appendChild(nm); head.appendChild(badge);
      const sub = document.createElement("div"); sub.className = "hint";
      sub.textContent = `${s.slot_id} · port ${s.port || "-"} · ${s.reserved_ram_gb || "-"} GB`;
      main.appendChild(head); main.appendChild(sub);
      const acts = document.createElement("div"); acts.className = "tool-actions";
      if (s.slot_id !== "primary") {
        const pinBtn = document.createElement("button");
        pinBtn.type = "button"; pinBtn.className = "pill-btn";
        pinBtn.textContent = s.pinned ? "Unpin" : "Pin";
        pinBtn.addEventListener("click", async () => {
          await fetch("/nadia/models/pool/pin", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ slot_id: s.slot_id, pinned: !s.pinned }),
          });
          await loadModelPool();
        });
        const unBtn = document.createElement("button");
        unBtn.type = "button"; unBtn.className = "pill-btn subtle";
        unBtn.textContent = "Unload";
        unBtn.addEventListener("click", async () => {
          await fetch(`/nadia/models/pool/${encodeURIComponent(s.slot_id)}`, { method: "DELETE" });
          await loadModelPool();
        });
        acts.appendChild(pinBtn); acts.appendChild(unBtn);
      }
      row.appendChild(main); row.appendChild(acts); box.appendChild(row);
    });
  };

  const loadModelPool = async () => {
    try {
      const r = await fetch("/nadia/models/pool");
      if (!r.ok) return;
      state.poolData = await r.json();
      renderModelPool();
    } catch (_) {}
  };

  const loadModelsInto = async (box, noteEl, mode = "settings") => {
    box.innerHTML = "<p class='hint'>Loading models…</p>";
    try {
      const data = await (await fetch("/nadia/ui/models")).json();
      state.modelsData = data;
      if (data.active_model) { state.activeModel = data.active_model; if ($("quickModelLabel")) $("quickModelLabel").textContent = data.active_model; }
      const hostTag = data.host_ram_gb ? `${data.count || 0} models compatible with ${data.host_ram_gb} GB (${data.host_ram_tier || ""}) host` : `${data.count || 0} compatible models`;
      noteEl.textContent = data.can_switch
        ? `Active: ${data.active_model || "none"} · ${hostTag} · Click Switch to hot-swap.`
        : `Active: ${data.active_model || "none"} · ${hostTag} · Restart with shown command to switch.`;
      if (mode === "settings") await loadModelPool();
      renderModelsList(box, noteEl, mode);
    } catch (_) { box.innerHTML = "<p class='hint'>Could not load models.</p>"; }
  };

  const toggleQuickModelMenu = async () => {
    const menu = $("quickModelMenu");
    if (!menu.classList.contains("hidden")) { menu.classList.add("hidden"); return; }
    menu.innerHTML = "<div class='hint' style='padding:6px'>Loading models…</div>";
    menu.classList.remove("hidden");
    try {
      const data = await (await fetch("/nadia/ui/models")).json();
      menu.innerHTML = "";
      (data.models || []).filter((m) => m.active || m.downloaded).forEach((m) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "model-opt-btn" + (m.active ? " active" : "");
        const left = document.createElement("span"); left.textContent = m.id;
        const right = document.createElement("span"); right.className = "mini-badge " + (m.active ? "ok" : "cold");
        right.textContent = m.active ? "active" : `${m.active_ram_gb}G`;
        b.appendChild(left); b.appendChild(right);
        b.addEventListener("click", async () => {
          menu.classList.add("hidden");
          if (m.active) return;
          if (m.cloud) {
            state.activeModel = m.id;
            $("quickModelLabel").textContent = m.id;
            return;
          }
          $("quickModelLabel").textContent = "switching…";
          const r = await fetch("/nadia/ui/models/select", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ model_id: m.id }) });
          if (r.ok) pollWidgets();
          else $("quickModelLabel").textContent = state.activeModel;
        });
        menu.appendChild(b);
      });
    } catch (_) { menu.innerHTML = "<div class='hint' style='padding:6px'>Failed to load models.</div>"; }
  };

  // --- Google Calendar Default UI (Month / Week / Day / Schedule) ---
  const calSourceColor = (name) => {
    const idx = Math.max(0, state.calSourcesCache.findIndex((s) => s.name === name));
    return CAL_COLORS[idx % CAL_COLORS.length];
  };

  const openCalCreateForDate = (dateStr, hour = "09:00") => {
    $("calCreatePanel").classList.remove("hidden");
    $("inpNewEvStart").value = `${dateStr} ${hour}`;
    $("inpNewEvTitle").focus();
  };

  const showCalEventPopover = (ev) => {
    $("calPopTitle").textContent = ev.title || "Untitled";
    $("calPopTime").textContent = `${(ev.start_iso || "").replace("T", " ")} → ${(ev.end_iso || "").slice(11, 16)}`;
    $("calPopMeta").textContent = [ev.calendar || "local", ev.location || "", ev.description || ""].filter(Boolean).join(" · ");
    const actions = $("calPopActions");
    actions.innerHTML = "";
    if ((ev.provider || "local") === "local" || (state.allowCalendarWrites && (ev.provider === "google" || ev.provider === "caldav"))) {
      const del = document.createElement("button");
      del.type = "button";
      del.className = "pill-btn";
      del.textContent = "Delete Event";
      del.addEventListener("click", async () => {
        const calQ = encodeURIComponent(ev.calendar || "local");
        await fetch(`/nadia/ui/calendar/events/${encodeURIComponent(ev.id)}?calendar=${calQ}`, { method: "DELETE" });
        $("calEventPopover").classList.add("hidden");
        loadCalendarView();
        pollWidgets();
      });
      actions.appendChild(del);
    }
    $("calEventPopover").classList.remove("hidden");
  };

  const makeEvPill = (ev, showTime = true) => {
    const color = calSourceColor(ev.calendar || "local");
    const pill = document.createElement("button");
    pill.type = "button";
    pill.className = "gcal-ev-pill";
    pill.style.borderLeftColor = color;
    const tPrefix = showTime ? `${(ev.start_iso || "").slice(11, 16)} ` : "";
    pill.textContent = `${tPrefix}${ev.title || "Untitled"}`;
    pill.addEventListener("click", (e) => { e.stopPropagation(); showCalEventPopover(ev); });
    return pill;
  };

  const getCalWindow = () => {
    const c = state.calCursor;
    if (state.calMode === "month") {
      const first = new Date(c.getFullYear(), c.getMonth(), 1);
      const offset = (first.getDay() + 6) % 7; // Monday-first like user's Google Calendar!
      const start = new Date(first);
      start.setDate(first.getDate() - offset);
      const end = new Date(start);
      end.setDate(start.getDate() + 41);
      return { start, end, title: c.toLocaleDateString("en-US", { month: "long", year: "numeric" }) };
    }
    if (state.calMode === "week") {
      const offset = (c.getDay() + 6) % 7;
      const start = new Date(c.getFullYear(), c.getMonth(), c.getDate() - offset);
      const end = new Date(start);
      end.setDate(start.getDate() + 6);
      return {
        start, end,
        title: `${start.toLocaleDateString("en-US", { month: "short", day: "numeric" })} – ${end.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}`,
      };
    }
    if (state.calMode === "day") {
      const d = new Date(c.getFullYear(), c.getMonth(), c.getDate());
      return { start: d, end: d, title: d.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric", year: "numeric" }) };
    }
    const start = new Date(c.getFullYear(), c.getMonth(), c.getDate());
    const end = new Date(start);
    end.setDate(start.getDate() + 30);
    return { start, end, title: "Schedule · Next 30 Days" };
  };

  const renderCalendarStage = () => {
    const stage = $("calGridStage");
    stage.innerHTML = "";
    const { start, end } = getCalWindow();
    const todayStr = isoDate(new Date());
    const visibleEvents = state.calEventsCache.filter((ev) => !state.calHiddenSources.has(ev.calendar || "local"));
    const byDate = new Map();
    visibleEvents.forEach((ev) => {
      const dk = String(ev.start_iso || "").slice(0, 10);
      if (!byDate.has(dk)) byDate.set(dk, []);
      byDate.get(dk).push(ev);
    });

    if (state.calMode === "month") {
      const head = document.createElement("div");
      head.className = "gcal-month-head";
      ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"].forEach((dow) => {
        const el = document.createElement("div"); el.className = "gcal-month-dow"; el.textContent = dow; head.appendChild(el);
      });
      stage.appendChild(head);
      const grid = document.createElement("div");
      grid.className = "gcal-month-grid";
      const curMonth = state.calCursor.getMonth();
      for (let i = 0; i < 42; i += 1) {
        const day = new Date(start); day.setDate(start.getDate() + i);
        const dk = isoDate(day);
        const cell = document.createElement("div");
        cell.className = "gcal-day-cell" + (day.getMonth() !== curMonth ? " other-month" : "") + (dk === todayStr ? " today" : "");
        const num = document.createElement("div");
        num.className = "gcal-day-num";
        num.textContent = day.getDate() === 1 ? day.toLocaleDateString("en-US", { month: "short", day: "numeric" }) : String(day.getDate());
        cell.appendChild(num);
        const dayEvs = byDate.get(dk) || [];
        dayEvs.slice(0, 3).forEach((ev) => cell.appendChild(makeEvPill(ev, true)));
        if (dayEvs.length > 3) {
          const more = document.createElement("div");
          more.className = "gcal-ev-more";
          more.textContent = `+${dayEvs.length - 3} more`;
          cell.appendChild(more);
        }
        cell.addEventListener("click", () => openCalCreateForDate(dk, "09:00"));
        grid.appendChild(cell);
      }
      stage.appendChild(grid);
      return;
    }

    if (state.calMode === "week" || state.calMode === "day") {
      const days = [];
      for (let d = new Date(start); d <= end; d.setDate(d.getDate() + 1)) days.push(new Date(d));
      const scroll = document.createElement("div");
      scroll.className = "gcal-time-scroll";
      const head = document.createElement("div");
      head.className = `gcal-time-head ${state.calMode}`;
      head.appendChild(document.createElement("div"));
      days.forEach((d) => {
        const dk = isoDate(d);
        const c = document.createElement("div");
        c.className = "gcal-time-head-cell" + (dk === todayStr ? " today" : "");
        c.textContent = d.toLocaleDateString("en-US", { weekday: "short", day: "numeric" });
        head.appendChild(c);
      });
      scroll.appendChild(head);
      for (let hr = 7; hr <= 22; hr += 1) {
        const row = document.createElement("div");
        row.className = `gcal-time-row ${state.calMode}`;
        const hLbl = document.createElement("div");
        hLbl.className = "gcal-hour-label";
        hLbl.textContent = `${pad2(hr)}:00`;
        row.appendChild(hLbl);
        days.forEach((d) => {
          const dk = isoDate(d);
          const cell = document.createElement("div");
          cell.className = "gcal-hour-cell";
          const evs = (byDate.get(dk) || []).filter((e) => Number((e.start_iso || "").slice(11, 13)) === hr);
          evs.forEach((ev) => cell.appendChild(makeEvPill(ev, true)));
          cell.addEventListener("click", () => openCalCreateForDate(dk, `${pad2(hr)}:00`));
          row.appendChild(cell);
        });
        scroll.appendChild(row);
      }
      stage.appendChild(scroll);
      return;
    }

    // Schedule (Agenda) view
    const scroll = document.createElement("div");
    scroll.className = "gcal-schedule-scroll";
    const keys = Array.from(byDate.keys()).sort();
    if (!keys.length) {
      scroll.innerHTML = "<p class='hint'>No upcoming events scheduled. Click '+ Create' or ask in Chat!</p>";
    } else {
      keys.forEach((dk) => {
        const row = document.createElement("div");
        row.className = "gcal-sched-day";
        const dEl = document.createElement("div");
        dEl.className = "gcal-sched-date";
        const dObj = new Date(`${dk}T00:00:00`);
        dEl.textContent = dObj.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
        const list = document.createElement("div");
        list.className = "gcal-sched-events";
        (byDate.get(dk) || []).forEach((ev) => list.appendChild(makeEvPill(ev, true)));
        row.appendChild(dEl); row.appendChild(list);
        scroll.appendChild(row);
      });
    }
    stage.appendChild(scroll);
  };

  const loadCalendarView = async () => {
    const win = getCalWindow();
    $("calPeriodTitle").textContent = win.title;
    try {
      const qs = `start_date=${encodeURIComponent(isoDate(win.start))}&end_date=${encodeURIComponent(isoDate(win.end))}`;
      const data = await (await fetch(`/nadia/ui/calendar/events?${qs}`)).json();
      state.calEventsCache = data.events || [];
      state.calSourcesCache = data.sources || [];
      $("calViewStatus").textContent = `${state.calEventsCache.length} event(s)`;
      if ($("badgeNavCal")) {
        $("badgeNavCal").textContent = state.calEventsCache.length ? `${state.calEventsCache.length}` : "";
        $("badgeNavCal").classList.toggle("hidden", !state.calEventsCache.length);
      }

      const srcsBox = $("calViewSources");
      srcsBox.innerHTML = "";
      state.calSourcesCache.forEach((s) => {
        const hidden = state.calHiddenSources.has(s.name);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "pill-toggle cal-src-chip";
        setPressed(btn, !hidden);
        const dot = document.createElement("span");
        dot.className = "cal-src-dot";
        dot.style.background = calSourceColor(s.name);
        btn.appendChild(dot);
        btn.appendChild(document.createTextNode(s.name));
        btn.addEventListener("click", () => {
          if (state.calHiddenSources.has(s.name)) state.calHiddenSources.delete(s.name);
          else state.calHiddenSources.add(s.name);
          setPressed(btn, !state.calHiddenSources.has(s.name));
          renderCalendarStage();
        });
        srcsBox.appendChild(btn);
      });
      renderCalendarStage();
    } catch (_) {
      $("calGridStage").innerHTML = "<p class='hint' style='padding:14px'>Could not load calendar events.</p>";
    }
  };

  // --- Tasks & Notes / Memory Views ---
  const loadTasksView = async () => {
    const tList = $("tasksViewList");
    const nList = $("notesViewList");
    tList.innerHTML = "<p class='hint'>Loading…</p>";
    nList.innerHTML = "<p class='hint'>Loading…</p>";
    try {
      const data = await (await fetch("/nadia/ui/tasks")).json();
      const combined = [
        ...(data.todos || []).map((x) => ({ ...x, kind: "todo", label: "Task" })),
        ...(data.reminders || []).map((x) => ({ ...x, kind: "reminder", label: "Reminder" })),
        ...(data.shopping || []).map((x) => ({ ...x, kind: "shopping", label: "Shopping" })),
      ];
      const pending = combined.filter((x) => !x.done).length;
      $("tasksViewStatus").textContent = `${pending} pending · ${(data.notes || []).length} note(s)`;
      if ($("badgeNavTasks")) {
        $("badgeNavTasks").textContent = pending ? `${pending}` : "";
        $("badgeNavTasks").classList.toggle("hidden", !pending);
      }

      tList.innerHTML = "";
      if (!combined.length) tList.innerHTML = "<p class='hint'>No tasks or reminders yet. Add one above!</p>";
      else combined.forEach((it) => {
        const row = document.createElement("div"); row.className = "task-item expandable" + (it.done ? " done" : "");
        const chk = document.createElement("button"); chk.type = "button"; chk.className = "task-check-btn";
        setPressed(chk, Boolean(it.done)); chk.textContent = it.done ? "✓" : "";
        chk.addEventListener("click", async (e) => {
          e.stopPropagation();
          await fetch("/nadia/ui/tasks/toggle", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: it.kind, id: it.id }) });
          loadTasksView(); pollWidgets();
        });
        const main = document.createElement("div"); main.className = "task-main";
        const txt = document.createElement("div"); txt.className = "task-text"; renderMessageText(txt, it.text || "");
        const badge = document.createElement("span"); badge.className = "mini-badge"; badge.textContent = it.when ? `${it.label} · ${it.when}` : it.label;
        main.appendChild(txt); main.appendChild(badge);
        main.title = "Click to expand / collapse";
        main.addEventListener("click", () => row.classList.toggle("expanded"));
        const acts = document.createElement("div"); acts.className = "task-actions";
        const exp = document.createElement("button"); exp.type = "button"; exp.className = "widget-mini-btn"; exp.textContent = "Expand";
        exp.addEventListener("click", (e) => { e.stopPropagation(); openItemDetailDrawer(it); });
        const del = document.createElement("button"); del.type = "button"; del.className = "icon-btn"; del.textContent = "✕";
        del.addEventListener("click", async (e) => {
          e.stopPropagation();
          await fetch(`/nadia/ui/tasks/${encodeURIComponent(it.kind)}/${encodeURIComponent(it.id)}`, { method: "DELETE" });
          loadTasksView(); pollWidgets();
        });
        acts.appendChild(exp); acts.appendChild(del);
        row.appendChild(chk); row.appendChild(main); row.appendChild(acts); tList.appendChild(row);
      });

      nList.innerHTML = "";
      const notes = data.notes || [];
      if (!notes.length) nList.innerHTML = "<p class='hint'>No saved notes yet.</p>";
      else notes.slice().reverse().forEach((n) => {
        const row = document.createElement("div"); row.className = "task-item expandable";
        const main = document.createElement("div"); main.className = "task-main";
        const txt = document.createElement("div"); txt.className = "task-text"; renderMessageText(txt, n.text || "");
        const sub = document.createElement("div"); sub.className = "hint"; sub.textContent = (n.created_at || "").replace("T", " ");
        main.appendChild(txt); if (sub.textContent) main.appendChild(sub);
        main.title = "Click to expand / collapse";
        main.addEventListener("click", () => row.classList.toggle("expanded"));
        const acts = document.createElement("div"); acts.className = "task-actions";
        const exp = document.createElement("button"); exp.type = "button"; exp.className = "widget-mini-btn"; exp.textContent = "Expand";
        exp.addEventListener("click", (e) => { e.stopPropagation(); openItemDetailDrawer({ ...n, kind: "note", label: "Note" }); });
        const del = document.createElement("button"); del.type = "button"; del.className = "icon-btn"; del.textContent = "✕";
        del.addEventListener("click", async (e) => {
          e.stopPropagation();
          await fetch(`/nadia/ui/tasks/note/${encodeURIComponent(n.id)}`, { method: "DELETE" });
          loadTasksView(); pollWidgets();
        });
        acts.appendChild(exp); acts.appendChild(del);
        row.appendChild(main); row.appendChild(acts); nList.appendChild(row);
      });
    } catch (_) { tList.innerHTML = "<p class='hint'>Could not load tasks.</p>"; }
  };

  const renderAttachChips = () => {
    const wrap = $("attachChips");
    if (!wrap) return;
    wrap.innerHTML = "";
    const hasAny = state.pendingImages.length > 0 || state.pendingDocs.length > 0;
    wrap.classList.toggle("hidden", !hasAny);
    state.pendingImages.forEach((img, i) => {
      const chip = document.createElement("span");
      chip.className = "attach-chip";
      const el = document.createElement("img");
      el.src = img.dataUrl;
      el.alt = img.name || "image";
      const nm = document.createElement("span");
      nm.className = "chip-name";
      nm.textContent = img.name || "image";
      const rm = document.createElement("button");
      rm.type = "button";
      rm.textContent = "×";
      rm.addEventListener("click", () => { state.pendingImages.splice(i, 1); renderAttachChips(); });
      chip.appendChild(el); chip.appendChild(nm); chip.appendChild(rm);
      wrap.appendChild(chip);
    });
    state.pendingDocs.forEach((d, i) => {
      const chip = document.createElement("span");
      chip.className = "attach-chip";
      const nm = document.createElement("span");
      nm.className = "chip-name";
      nm.textContent = `Doc: ${d.filename} (${d.chunk_count})`;
      const rm = document.createElement("button");
      rm.type = "button";
      rm.textContent = "×";
      rm.addEventListener("click", () => { state.pendingDocs.splice(i, 1); renderAttachChips(); });
      chip.appendChild(nm); chip.appendChild(rm);
      wrap.appendChild(chip);
    });
  };

  const readImageResized = (file) => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Could not read image"));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => resolve(String(reader.result));
      img.onload = () => {
        const maxEdge = 1024;
        const scale = Math.min(1, maxEdge / Math.max(img.width || 1, img.height || 1));
        if (scale >= 1 && file.size <= 1.5 * 1024 * 1024) {
          resolve(String(reader.result));
          return;
        }
        const cv = document.createElement("canvas");
        cv.width = Math.max(1, Math.round(img.width * scale));
        cv.height = Math.max(1, Math.round(img.height * scale));
        const ctx = cv.getContext("2d");
        ctx.drawImage(img, 0, 0, cv.width, cv.height);
        resolve(cv.toDataURL("image/png"));
      };
      img.src = String(reader.result);
    };
    reader.readAsDataURL(file);
  });

  const handleAttachedFiles = async (fileList, { addChip = true } = {}) => {
    const files = Array.from(fileList || []);
    for (const file of files) {
      if (file.type && file.type.startsWith("image/") && addChip) {
        try {
          const dataUrl = await readImageResized(file);
          state.pendingImages.push({ name: file.name || "pasted.png", dataUrl });
          renderAttachChips();
        } catch (err) {
          addMessage("system-note", `Image attach error: ${err.message}`);
        }
        continue;
      }
      if (file.size > 12 * 1024 * 1024) {
        addMessage("system-note", `${file.name} exceeds the 12 MB upload cap.`);
        continue;
      }
      try {
        const b64 = await new Promise((resolve, reject) => {
          const r = new FileReader();
          r.onerror = () => reject(new Error("Read failed"));
          r.onload = () => resolve(String(r.result || ""));
          r.readAsDataURL(file);
        });
        const resp = await fetch("/nadia/ui/docs/upload", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filename: file.name, content_b64: b64, ocr: true }),
        });
        const d = await resp.json();
        if (!resp.ok) {
          addMessage("system-note", `Upload error (${file.name}): ${d.detail || resp.status}`);
          continue;
        }
        if (addChip && d.document) {
          state.pendingDocs.push(d.document);
          state.docRag = true;
          setPressed($("btnDocRag"), true);
          renderAttachChips();
        }
        if (state.activeView === "memory") loadLocalDocsPanel();
      } catch (err) {
        addMessage("system-note", `Upload failed (${file.name}): ${err.message}`);
      }
    }
  };

  const loadLocalDocsPanel = async () => {
    const listBox = $("localDocsList");
    const statsEl = $("localDocsStats");
    if (!listBox) return;
    try {
      const data = await (await fetch("/nadia/ui/docs")).json();
      const st = data.stats || {};
      if (statsEl) statsEl.textContent = `${st.total_docs || 0} doc(s) · ${st.total_chunks || 0} chunks · ${st.db_size_kb || 0} KB · 0 MB RAM`;
      listBox.innerHTML = "";
      const docs = data.documents || [];
      if (!docs.length) {
        listBox.innerHTML = "<p class='hint'>No indexed documents yet. Upload a PDF, Markdown, CSV, DOCX, or image.</p>";
        return;
      }
      docs.forEach((doc) => {
        const card = document.createElement("div"); card.className = "mem-card";
        const main = document.createElement("div"); main.className = "mem-main";
        const ti = document.createElement("div"); ti.className = "mem-title";
        ti.textContent = `${doc.filename} [${doc.doc_id}]`;
        const sub = document.createElement("div"); sub.className = "tool-row-desc";
        sub.textContent = `${doc.chunk_count} chunks · ${(Number(doc.size_bytes || 0) / 1024).toFixed(1)} KB · ${doc.collection}`;
        main.appendChild(ti); main.appendChild(sub);
        const del = document.createElement("button"); del.type = "button"; del.className = "widget-mini-btn"; del.textContent = "Delete";
        del.addEventListener("click", async () => {
          await fetch(`/nadia/ui/docs/${encodeURIComponent(doc.doc_id)}`, { method: "DELETE" });
          loadLocalDocsPanel();
        });
        card.appendChild(main); card.appendChild(del); listBox.appendChild(card);
      });
    } catch (_) { listBox.innerHTML = "<p class='hint'>Could not load local documents.</p>"; }
  };

  const loadMemoryView = async () => {
    loadLocalDocsPanel();
    const box = $("viewMemoryList");
    box.innerHTML = "<p class='hint'>Loading archived optical memory…</p>";
    try {
      const data = await (await fetch("/nadia/ui/memory")).json();
      if ($("badgeNavMem")) {
        $("badgeNavMem").textContent = data.count ? `${data.count}` : "";
        $("badgeNavMem").classList.toggle("hidden", !data.count);
      }
      box.innerHTML = "";
      if (!data.pages || !data.pages.length) {
        box.innerHTML = "<p class='hint'>No archived optical pages yet. Click 'Archive Current Chat' to create tiny PNG snapshots!</p>";
        return;
      }
      data.pages.forEach((p) => {
        const card = document.createElement("div"); card.className = "mem-card";
        const main = document.createElement("div"); main.className = "mem-main";
        const ti = document.createElement("div"); ti.className = "mem-title";
        ti.textContent = `${p.page_id || "page"} · session ${p.session_id || "local"} (turns ${p.turn_range || "?"})`;
        const sum = document.createElement("div"); sum.className = "tool-row-desc"; sum.textContent = p.summary || "";
        main.appendChild(ti); main.appendChild(sum);
        if (Array.isArray(p.tags) && p.tags.length) {
          const strip = document.createElement("div"); strip.className = "msg-meta";
          p.tags.slice(0, 5).forEach((tg) => { const pill = document.createElement("span"); pill.className = "mini-badge"; pill.textContent = tg; strip.appendChild(pill); });
          main.appendChild(strip);
        }
        card.appendChild(main); box.appendChild(card);
      });
    } catch (_) { box.innerHTML = "<p class='hint'>Could not load optical memory.</p>"; }
  };

  // --- Grouped Settings -> Widgets Tab ---
  const moveWidget = async (wid, delta) => {
    const idx = state.widgets.indexOf(wid);
    if (idx < 0) return;
    const nextIdx = idx + delta;
    if (nextIdx < 0 || nextIdx >= state.widgets.length) return;
    const arr = [...state.widgets];
    const [item] = arr.splice(idx, 1);
    arr.splice(nextIdx, 0, item);
    state.widgets = arr;
    state.autoSortWidgets = false;
    setPressed($("btnAutoSortWidgets"), false);
    await persistLayoutPrefs();
    renderSettingsWidgetsTab();
    if (state.lastWidgetData) renderWidgets(state.lastWidgetData);
    else pollWidgets();
  };

  const renderSettingsWidgetsTab = () => {
    const list = $("settingsWidgetsList");
    const q = (state.widgetsSearchQuery || "").trim().toLowerCase();
    const items = WIDGET_CATALOG.filter((w) => !q || `${w.name} ${w.id} ${w.category} ${w.desc}`.toLowerCase().includes(q));
    list.innerHTML = "";
    if (!items.length) { list.innerHTML = "<p class='hint'>No widgets match your search.</p>"; return; }

    WIDGET_GROUPS.forEach((grp) => {
      const grpItems = items.filter((w) => w.category === grp);
      if (!grpItems.length) return;
      const gh = document.createElement("div");
      gh.className = "group-header";
      const gt = document.createElement("span"); gt.textContent = grp;
      const gb = document.createElement("span"); gb.className = "mini-badge"; gb.textContent = `${grpItems.length}`;
      gh.appendChild(gt); gh.appendChild(gb); list.appendChild(gh);

      grpItems.forEach((w) => {
        const activeIdx = state.widgets.indexOf(w.id);
        const active = activeIdx >= 0;
        const presetSize = getWidgetPresetSize(w.id);
        const hasPresetToggle = Array.isArray(w.allowedSizes) && w.allowedSizes.length > 1;
        const row = document.createElement("div"); row.className = "tool-row";
        const main = document.createElement("div"); main.className = "tool-row-main";
        const title = document.createElement("div"); title.className = "tool-row-title";
        title.appendChild(document.createTextNode(w.name));
        const szBadge = document.createElement("span");
        szBadge.className = "mini-badge " + (hasPresetToggle ? "ok" : "cold");
        szBadge.textContent = hasPresetToggle ? `${presetSize.replace("x", "×")} preset` : `${presetSize.replace("x", "×")} fixed`;
        title.appendChild(szBadge);
        const desc = document.createElement("div"); desc.className = "tool-row-desc"; desc.textContent = w.desc;
        main.appendChild(title); main.appendChild(desc);

        const actions = document.createElement("div"); actions.className = "tool-row-actions";
        if (active) {
          const upBtn = document.createElement("button"); upBtn.type = "button"; upBtn.className = "widget-mini-btn";
          upBtn.textContent = "↑"; upBtn.title = "Move widget earlier"; upBtn.disabled = activeIdx === 0;
          upBtn.addEventListener("click", () => moveWidget(w.id, -1));
          const dnBtn = document.createElement("button"); dnBtn.type = "button"; dnBtn.className = "widget-mini-btn";
          dnBtn.textContent = "↓"; dnBtn.title = "Move widget later"; dnBtn.disabled = activeIdx === state.widgets.length - 1;
          dnBtn.addEventListener("click", () => moveWidget(w.id, 1));
          actions.appendChild(upBtn); actions.appendChild(dnBtn);
        }
        if (hasPresetToggle) {
          const curIdx = w.allowedSizes.indexOf(presetSize);
          const nextSize = w.allowedSizes[(curIdx + 1) % w.allowedSizes.length];
          const sizeBtn = document.createElement("button"); sizeBtn.type = "button"; sizeBtn.className = "pill-btn";
          sizeBtn.textContent = `${presetSize.replace("x", "×")} → ${nextSize.replace("x", "×")}`;
          sizeBtn.title = "Switch preset grid size";
          sizeBtn.addEventListener("click", async () => {
            state.widgetSizes[w.id] = { span: 2, size: nextSize };
            await persistLayoutPrefs(); renderSettingsWidgetsTab(); pollWidgets();
          });
          actions.appendChild(sizeBtn);
        }
        const toggle = document.createElement("button"); toggle.type = "button"; toggle.className = "pill-toggle";
        setPressed(toggle, active); toggle.textContent = active ? "On" : "Off";
        toggle.addEventListener("click", async () => {
          if (state.widgets.includes(w.id)) state.widgets = state.widgets.filter((x) => x !== w.id);
          else state.widgets.push(w.id);
          await persistLayoutPrefs(); renderSettingsWidgetsTab(); pollWidgets(w.id === "weather");
        });
        actions.appendChild(toggle);
        row.appendChild(main); row.appendChild(actions); list.appendChild(row);
      });
    });
  };

  const loadAuditTab = async () => {
    const body = $("auditBody"); body.innerHTML = "<p class='hint'>Loading audit trail…</p>";
    try {
      const data = await (await fetch("/nadia/tools/audit?limit=40")).json();
      body.innerHTML = "";
      if (!data.entries || !data.entries.length) { body.innerHTML = "<p class='hint'>No tool executions recorded yet.</p>"; return; }
      data.entries.slice().reverse().forEach((e) => {
        const row = document.createElement("div"); row.className = "audit-row";
        const badge = document.createElement("span"); badge.className = e.allowed && e.ok ? "ok" : "blocked";
        badge.textContent = e.allowed ? (e.ok ? "OK" : "ERR") : "BLOCKED";
        row.appendChild(badge); row.appendChild(document.createTextNode(` · ${e.tool} (${e.tier}) · ${e.elapsed_ms} ms`));
        const reason = document.createElement("div"); reason.textContent = e.reason || ""; row.appendChild(reason);
        body.appendChild(row);
      });
    } catch (_) { body.innerHTML = "<p class='hint'>Could not load audit log.</p>"; }
  };

  const loadCalendarSources = async () => {
    const box = $("calSourcesList");
    try {
      const data = await (await fetch("/nadia/ui/calendars")).json();
      box.innerHTML = "";
      (data.sources || []).forEach((s) => {
        const row = document.createElement("div"); row.className = "cal-src-row";
        row.appendChild(document.createTextNode(`${s.name} (${s.provider})`));
        if (s.name !== "local") {
          const rm = document.createElement("button"); rm.type = "button"; rm.className = "icon-btn"; rm.textContent = "✕";
          rm.addEventListener("click", async () => { await fetch(`/nadia/ui/calendars/${encodeURIComponent(s.name)}`, { method: "DELETE" }); loadCalendarSources(); pollWidgets(); });
          row.appendChild(rm);
        }
        box.appendChild(row);
      });
    } catch (_) { box.innerHTML = "<p class='hint'>Could not load calendars.</p>"; }
  };

  const loadConnectors = async () => {
    const box = $("connectorsList");
    if (!box) return;
    try {
      const data = await (await fetch("/nadia/ui/connectors")).json();
      box.innerHTML = "";
      const items = data.connectors || [];
      if (!items.length) {
        box.innerHTML = "<p class='hint'>No connected services yet. Discover a self-hosted service below (e.g., <code>sure</code>, <code>mealie</code>, <code>n8n</code>).</p>";
        return;
      }
      items.forEach((c) => {
        const card = document.createElement("div");
        card.className = "connector-card";
        const top = document.createElement("div");
        top.className = "connector-head";
        const title = document.createElement("div");
        title.className = "connector-title";
        title.textContent = `${c.name} (${c.id})`;
        top.appendChild(title);
        const badges = document.createElement("div");
        badges.className = "connector-badges";
        const mkBadge = (txt, cls) => {
          const s = document.createElement("span");
          s.className = `mini-badge ${cls}`;
          s.textContent = txt;
          return s;
        };
        badges.appendChild(mkBadge(c.enabled ? "Active" : "Draft", c.enabled ? "hot" : "cold"));
        badges.appendChild(mkBadge(c.allow_writes ? "Read+Write" : "Read-Only", c.allow_writes ? "hot" : "cold"));
        const hasKey = Boolean(c.auth && c.auth.has_secret);
        badges.appendChild(mkBadge(hasKey ? "Key Set" : "No Key", hasKey ? "hot" : "cold"));
        badges.appendChild(mkBadge(`${c.action_count || 0} actions`, "cold"));
        top.appendChild(badges);
        card.appendChild(top);

        const desc = document.createElement("div");
        desc.className = "connector-desc";
        desc.textContent = `${c.base_url || ""}${c.description ? " — " + c.description : ""}`;
        card.appendChild(desc);

        // Inline API Key / Token row (stored locally 0600, never exposed back)
        const keyRow = document.createElement("div");
        keyRow.className = "connector-key-row";
        const keyInp = document.createElement("input");
        keyInp.type = "password";
        keyInp.autocomplete = "off";
        keyInp.placeholder = hasKey ? "Replace API key / token (0600 vault)…" : "Paste API key / token (stored 0600)…";
        const keyBtn = document.createElement("button");
        keyBtn.type = "button";
        keyBtn.className = "pill-btn primary-soft";
        keyBtn.textContent = hasKey ? "Update Key" : "Save Key";
        keyBtn.addEventListener("click", async () => {
          const val = (keyInp.value || "").trim();
          if (!val) {
            if ($("connStatus")) $("connStatus").textContent = `Paste a key/token for '${c.id}' first.`;
            return;
          }
          const r = await fetch(`/nadia/ui/connectors/${encodeURIComponent(c.id)}/secret`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ secret_value: val }),
          });
          keyInp.value = "";
          if ($("connStatus")) {
            $("connStatus").textContent = r.ok
              ? `Saved API key for '${c.id}' (stored locally 0600). Click Test to verify!`
              : `Failed to save key for '${c.id}'.`;
          }
          await loadConnectors();
        });
        keyRow.appendChild(keyInp);
        keyRow.appendChild(keyBtn);
        card.appendChild(keyRow);

        const acts = document.createElement("div");
        acts.className = "connector-actions";
        const mkBtn = (txt, cls, fn) => {
          const b = document.createElement("button");
          b.type = "button";
          b.className = `pill-btn ${cls}`;
          b.textContent = txt;
          b.addEventListener("click", fn);
          return b;
        };
        acts.appendChild(mkBtn("Test", "", async () => {
          if ($("connStatus")) $("connStatus").textContent = `Testing ${c.id}…`;
          const r = await fetch(`/nadia/ui/connectors/${encodeURIComponent(c.id)}/test`, { method: "POST" });
          const d = await r.json();
          if ($("connStatus")) {
            $("connStatus").textContent = r.ok
              ? `Test ${c.id}: HTTP ${d.status_code || "OK"} (${d.ok ? "reachable" : d.error || "check auth"})`
              : `Test failed: ${d.detail || r.status}`;
          }
        }));
        acts.appendChild(mkBtn(c.enabled ? "Disable" : "Enable", c.enabled ? "" : "primary-soft", async () => {
          await fetch(`/nadia/ui/connectors/${encodeURIComponent(c.id)}/toggle`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled: !c.enabled }),
          });
          await loadConnectors();
          pollWidgets();
        }));
        acts.appendChild(mkBtn(c.allow_writes ? "Writes On" : "Writes Off", c.allow_writes ? "primary-soft" : "", async () => {
          await fetch(`/nadia/ui/connectors/${encodeURIComponent(c.id)}/toggle`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ allow_writes: !c.allow_writes }),
          });
          await loadConnectors();
          pollWidgets();
        }));
        const wEnabled = Boolean(c.widget && c.widget.enabled);
        acts.appendChild(mkBtn(wEnabled ? "Widget On" : "Widget Off", wEnabled ? "primary-soft" : "", async () => {
          const readAct = (c.actions || []).find((a) => a.method === "GET");
          const action_name = (c.widget && c.widget.action_name) || (readAct ? readAct.name : "");
          if (!wEnabled && !action_name) {
            if ($("connStatus")) $("connStatus").textContent = `No read-only GET action available for '${c.id}' widget.`;
            return;
          }
          await fetch(`/nadia/ui/connectors/${encodeURIComponent(c.id)}/widget`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              enabled: !wEnabled,
              action_name,
              title: (c.widget && c.widget.title) || c.name,
              value_path: (c.widget && c.widget.value_path) || "",
              sub_path: (c.widget && c.widget.sub_path) || "",
              refresh_s: (c.widget && c.widget.refresh_s) || 60,
            }),
          });
          await loadConnectors();
          pollWidgets();
        }));
        acts.appendChild(mkBtn("Remove", "danger-outline", async () => {
          await fetch(`/nadia/ui/connectors/${encodeURIComponent(c.id)}`, { method: "DELETE" });
          await loadConnectors();
          pollWidgets();
        }));
        card.appendChild(acts);
        box.appendChild(card);
      });
    } catch (_) {
      box.innerHTML = "<p class='hint'>Could not load connected services.</p>";
    }
  };

  const switchSettingsTab = (tab) => {
    $("settingsTabs").querySelectorAll(".seg-btn").forEach((b) => setPressed(b, b.dataset.tab === tab));
    $("tabModels").classList.toggle("hidden", tab !== "models");
    $("tabTools").classList.toggle("hidden", tab !== "tools");
    $("tabWidgets").classList.toggle("hidden", tab !== "widgets");
    $("tabAudit").classList.toggle("hidden", tab !== "audit");
    $("tabIntegrations").classList.toggle("hidden", tab !== "integrations");
    if (tab === "models") loadModelsInto($("modelsList"), $("modelsStatusNote"));
    if (tab === "tools") renderToolsInto($("settingsToolsList"), state.settingsToolsFilter, state.settingsToolsQuery, $("settingsToolsCount"), true);
    if (tab === "widgets") renderSettingsWidgetsTab();
    if (tab === "audit") loadAuditTab();
    if (tab === "integrations") { loadCalendarSources(); loadConnectors(); loadCloudProviders(); }
  };

  const openSettings = (tab = "models") => {
    closeAllDrawers();
    $("settingsDrawer").classList.remove("hidden");
    $("drawerBackdrop").classList.remove("hidden");
    switchSettingsTab(tab);
  };

  // --- Smart Dense Fixed-Preset Grid Widgets (Auto-Sort & Drag-and-Drop Reorder; zero manual resize) ---
  const attachWidgetDrag = (card, wid) => {
    card.draggable = true;
    card.addEventListener("dragstart", (e) => {
      if (e.target.closest("button")) {
        e.preventDefault();
        return;
      }
      state.draggingWidget = wid;
      card.classList.add("dragging-card");
      if (e.dataTransfer) { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", wid); }
    });
    card.addEventListener("dragover", (e) => {
      if (!state.draggingWidget || state.draggingWidget === wid) return;
      e.preventDefault();
      card.classList.add("drag-over");
    });
    card.addEventListener("dragleave", () => card.classList.remove("drag-over"));
    card.addEventListener("drop", async (e) => {
      e.preventDefault();
      card.classList.remove("drag-over");
      const src = state.draggingWidget;
      if (!src || src === wid) return;
      const fromIdx = state.widgets.indexOf(src);
      const toIdx = state.widgets.indexOf(wid);
      if (fromIdx < 0 || toIdx < 0) return;
      const nextOrder = [...state.widgets];
      const [moved] = nextOrder.splice(fromIdx, 1);
      nextOrder.splice(toIdx, 0, moved);
      state.widgets = nextOrder;
      state.autoSortWidgets = false;
      setPressed($("btnAutoSortWidgets"), false);
      state.draggingWidget = null;
      await persistLayoutPrefs();
      if (!$("tabWidgets").classList.contains("hidden")) renderSettingsWidgetsTab();
      if (state.lastWidgetData) renderWidgets(state.lastWidgetData);
    });
    card.addEventListener("dragend", () => {
      state.draggingWidget = null;
      card.classList.remove("dragging-card");
      document.querySelectorAll(".widget-card.drag-over").forEach((el) => el.classList.remove("drag-over"));
    });
  };

  const renderWidgets = (data) => {
    state.lastWidgetData = data;
    if (data.context && typeof data.context === "object") {
      state.ctxInfo = data.context;
      updateCtxMeter();
    }
    if (data.widget_sizes && typeof data.widget_sizes === "object") state.widgetSizes = data.widget_sizes;
    const msInfo = data.model_speed || {};
    const modelName = msInfo.model || "local";
    state.activeModel = modelName;
    if ($("quickModelLabel")) $("quickModelLabel").textContent = modelName;
    if ($("heroModelPill")) {
      $("heroModelPill").textContent = msInfo.tok_s ? `${modelName} · ${msInfo.tok_s} tok/s · ${msInfo.backend}` : `${modelName} · ${msInfo.backend || "local"}`;
    }

    const dock = $("widgetDock"); dock.innerHTML = "";
    const hiddenModel = document.createElement("span"); hiddenModel.id = "telModel"; hiddenModel.className = "hidden"; hiddenModel.textContent = modelName;
    dock.appendChild(hiddenModel);

    // Filter to active widgets with data available, then compute smart dense layout
    const activeEntries = state.widgets.filter((wid) => {
      if (wid === "model_speed") return Boolean(data.model_speed);
      if (wid === "ram") return Boolean(data.ram);
      if (wid === "cpu") return Boolean(data.cpu);
      if (wid === "weather") return Boolean(data.weather);
      if (wid === "location") return Boolean(data.location);
      if (wid === "calendar_next") return Boolean(data.calendar_next);
      if (wid === "tasks") return Boolean(data.tasks);
      if (wid === "tools_status") return Boolean(data.tools_status);
      return false;
    });
    const getEffectiveBaseSpan = (wid) => {
      const presetSize = getWidgetPresetSize(wid);
      return presetSize.startsWith("2x") ? 2 : 1;
    };
    const orderedWidgets = state.autoSortWidgets
      ? [
        ...activeEntries.filter((wid) => getEffectiveBaseSpan(wid) === 1),
        ...activeEntries.filter((wid) => getEffectiveBaseSpan(wid) === 2),
      ]
      : [...activeEntries];
    // Zero-blank-space pass: stretch any odd trailing 1x1 card in a consecutive run to span-2
    const autoFillSpan = new Set();
    let run = [];
    orderedWidgets.forEach((wid) => {
      if (getEffectiveBaseSpan(wid) === 1) { run.push(wid); }
      else {
        if (run.length % 2 === 1) autoFillSpan.add(run[run.length - 1]);
        run = [];
      }
    });
    if (run.length % 2 === 1) autoFillSpan.add(run[run.length - 1]);

    const makeCard = (wid, label, value, sub, extra = {}) => {
      const meta = getWidgetMeta(wid);
      const presetSize = getWidgetPresetSize(wid);
      const baseSpan = getEffectiveBaseSpan(wid);
      const span = autoFillSpan.has(wid) ? 2 : baseSpan;
      const hasPresetToggle = Array.isArray(meta.allowedSizes) && meta.allowedSizes.length > 1;
      const card = document.createElement("div");
      card.className = `widget-card size-${presetSize}` + (span === 2 ? " span-2" : "");
      card.dataset.widget = wid;

      const lbl = document.createElement("div"); lbl.className = "widget-label";
      const lblTxt = document.createElement("span"); lblTxt.className = "widget-label-text"; lblTxt.textContent = label;
      lbl.appendChild(lblTxt);
      const actBox = document.createElement("span"); actBox.className = "widget-head-actions";
      if (extra.actionEl) actBox.appendChild(extra.actionEl);
      if (hasPresetToggle) {
        const curIdx = meta.allowedSizes.indexOf(presetSize);
        const nextSize = meta.allowedSizes[(curIdx + 1) % meta.allowedSizes.length];
        const szBtn = document.createElement("button"); szBtn.type = "button"; szBtn.className = "widget-size-btn";
        szBtn.textContent = presetSize.replace("x", "×"); szBtn.title = `Switch preset grid size (${meta.allowedSizes.map((s) => s.replace("x", "×")).join(" / ")})`;
        szBtn.addEventListener("click", async (e) => {
          e.stopPropagation();
          state.widgetSizes[wid] = { span: 2, size: nextSize };
          await persistLayoutPrefs(); if (!$("tabWidgets").classList.contains("hidden")) renderSettingsWidgetsTab(); pollWidgets();
        });
        actBox.appendChild(szBtn);
      }
      if (actBox.childNodes.length) lbl.appendChild(actBox);
      card.appendChild(lbl);

      if (value !== null) { const val = document.createElement("div"); val.className = "widget-value"; val.textContent = value; card.appendChild(val); }
      if (sub) { const s = document.createElement("div"); s.className = "widget-sub"; s.textContent = sub; card.appendChild(s); }
      if (typeof extra.barPct === "number") {
        const bar = document.createElement("div"); bar.className = "widget-bar";
        const fill = document.createElement("div"); fill.style.width = `${Math.max(2, Math.min(100, extra.barPct))}%`;
        bar.appendChild(fill); card.appendChild(bar);
      }
      if (extra.bodyEl) card.appendChild(extra.bodyEl);
      if (typeof extra.onBodyClick === "function") {
        card.classList.add("widget-clickable");
        card.addEventListener("click", (e) => {
          if (e.target.closest("button")) return;
          extra.onBodyClick();
        });
      }
      attachWidgetDrag(card, wid);
      dock.appendChild(card);
    };

    const mkMiniBtn = (txt, fn) => {
      const b = document.createElement("button"); b.type = "button"; b.className = "widget-mini-btn"; b.textContent = txt;
      b.addEventListener("click", (e) => { e.stopPropagation(); fn(); });
      return b;
    };

    orderedWidgets.forEach((wid) => {
      if (wid === "model_speed" && data.model_speed) {
        const ms = data.model_speed;
        makeCard(wid, "Model", ms.model, ms.tok_s ? `${ms.tok_s} tok/s · ${ms.backend}` : ms.backend);
      } else if (wid === "ram" && data.ram) {
        const rm = data.ram;
        const usedBit = rm.used_gb != null ? `${rm.used_gb}/${rm.total_gb} GB` : `${rm.percent}% used`;
        makeCard(wid, "RAM Free", `${rm.available_gb} GB`, rm.backend_rss_gb != null ? `${usedBit} · RSS ${rm.backend_rss_gb} GiB` : usedBit, { barPct: rm.percent });
      } else if (wid === "cpu" && data.cpu) {
        const loadBit = data.cpu.load_avg_1m != null ? ` · load ${data.cpu.load_avg_1m}` : "";
        makeCard(wid, "CPU", `${data.cpu.percent}%`, `${data.cpu.cores} physical cores${loadBit}`, { barPct: data.cpu.percent });
      } else if (wid === "weather" && data.weather) {
        const w = data.weather;
        if (!w.configured) makeCard(wid, "Weather", "Set city", "Settings → Widgets");
        else {
          const outer = document.createElement("div");
          const wrap = document.createElement("div"); wrap.className = "weather-row";
          const cv = document.createElement("canvas"); cv.className = "weather-canvas";
          renderPixelWeather(cv, w.icon_state || "sunny");
          const info = document.createElement("div"); info.className = "weather-info";
          const val = document.createElement("div"); val.className = "widget-value"; val.textContent = w.temp_c != null ? `${w.temp_c.toFixed(1)}°C` : "—";
          const sub = document.createElement("div"); sub.className = "widget-sub";
          sub.textContent = `${w.condition || ""}${w.rain_prob != null ? ` · ${w.rain_prob}% rain` : ""}`;
          info.appendChild(val); info.appendChild(sub); wrap.appendChild(cv); wrap.appendChild(info);
          outer.appendChild(wrap);
          const presetSize = getWidgetPresetSize(wid);
          if (presetSize === "2x2" && Array.isArray(w.forecast) && w.forecast.length > 1) {
            const strip = document.createElement("div"); strip.className = "wx-mini-strip";
            w.forecast.slice(1, 5).forEach((d) => {
              const cell = document.createElement("div"); cell.className = "wx-mini-day";
              const dl = document.createElement("span"); dl.textContent = d.day || "";
              const dcv = document.createElement("canvas"); renderPixelWeather(dcv, d.icon_state || "sunny");
              const dt = document.createElement("span"); dt.className = "wx-mini-temp"; dt.textContent = `${Math.round(d.low_c)}°/${Math.round(d.high_c)}°`;
              cell.appendChild(dl); cell.appendChild(dcv); cell.appendChild(dt); strip.appendChild(cell);
            });
            outer.appendChild(strip);
          }
          makeCard(wid, w.city || "Weather", null, null, { span2: true, actionEl: mkMiniBtn("Expand", () => openWidgetExpand("weather")), bodyEl: outer, onBodyClick: () => openWidgetExpand("weather") });
        }
      } else if (wid === "location" && data.location) {
        makeCard(wid, "Location", data.location.time, `${data.location.city} · ${data.location.date}`);
      } else if (wid === "calendar_next" && data.calendar_next) {
        const cal = data.calendar_next;
        const wrap = document.createElement("div"); wrap.className = "widget-events";
        if (!cal.events || !cal.events.length) { const empty = document.createElement("div"); empty.className = "widget-sub"; empty.textContent = "No upcoming events"; wrap.appendChild(empty); }
        else {
          const presetSize = getWidgetPresetSize(wid);
          cal.events.slice(0, presetSize === "2x2" ? 5 : 3).forEach((ev) => {
            const line = document.createElement("div"); line.className = "widget-ev";
            const tm = document.createElement("span"); tm.className = "widget-ev-time"; tm.textContent = (ev.start_iso || "").slice(5, 16).replace("T", " ");
            const ti = document.createElement("span"); ti.textContent = ev.title;
            line.appendChild(tm); line.appendChild(ti); wrap.appendChild(line);
          });
        }
        const acts = document.createElement("span"); acts.style.display = "inline-flex"; acts.style.gap = "4px";
        acts.appendChild(mkMiniBtn("Expand", () => openWidgetExpand("calendar")));
        acts.appendChild(mkMiniBtn("Open", () => switchView("calendar")));
        makeCard(wid, `Calendar (${cal.sources_count})`, null, null, { span2: true, actionEl: acts, bodyEl: wrap, onBodyClick: () => openWidgetExpand("calendar") });
      } else if (wid === "tasks" && data.tasks) {
        const t = data.tasks;
        const wrap = document.createElement("div"); wrap.className = "widget-events";
        const todos = Array.isArray(t.todo_items) ? t.todo_items : [];
        const presetSize = getWidgetPresetSize(wid);
        if (todos.length) {
          todos.slice(0, presetSize === "2x2" ? 4 : 2).forEach((txt) => {
            const line = document.createElement("div"); line.className = "widget-ev";
            const dot = document.createElement("span"); dot.className = "widget-ev-time"; dot.textContent = "□";
            const ti = document.createElement("span"); ti.textContent = txt;
            line.appendChild(dot); line.appendChild(ti); wrap.appendChild(line);
          });
        }
        const acts = document.createElement("span"); acts.style.display = "inline-flex"; acts.style.gap = "4px";
        acts.appendChild(mkMiniBtn("Expand", () => openWidgetExpand("tasks")));
        acts.appendChild(mkMiniBtn("Open", () => switchView("tasks")));
        makeCard(wid, "Tasks", `${t.reminders} rem · ${t.checklists_pending} todo`, `${t.notes} note(s)`, { span2: true, actionEl: acts, onBodyClick: () => openWidgetExpand("tasks"), ...(wrap.childNodes.length ? { bodyEl: wrap } : {}) });
      } else if (wid === "tools_status" && data.tools_status) {
        const ts = data.tools_status;
        const actWrap = document.createElement("span"); actWrap.style.display = "inline-flex"; actWrap.style.gap = "4px";
        actWrap.appendChild(mkMiniBtn("Expand", openToolsDrawer));
        actWrap.appendChild(mkMiniBtn("Unload", async () => { await fetch("/nadia/tools/unload", { method: "POST" }); pollWidgets(); }));
        makeCard(wid, "Tools", `${ts.hot} HOT · ${ts.cold} COLD`, `${ts.cold_loaded} cold loaded`, { span2: true, actionEl: actWrap });
      }
    });
    if (Array.isArray(data.connector_widgets) && data.connector_widgets.length) {
      data.connector_widgets.forEach((cw) => {
        const isHa = cw.kind === "homeassistant" && cw.details;
        const card = document.createElement("div");
        card.className = isHa ? "widget-card span-2" : "widget-card";
        card.dataset.widget = `connector_${cw.id}`;
        const lbl = document.createElement("div"); lbl.className = "widget-label";
        const lblTxt = document.createElement("span"); lblTxt.className = "widget-label-text"; lblTxt.textContent = cw.title || cw.id;
        lbl.appendChild(lblTxt);
        if (isHa) {
          lbl.appendChild(mkMiniBtn("Expand", () => openHaModal(cw)));
        }
        card.appendChild(lbl);
        const val = document.createElement("div"); val.className = "widget-value"; val.textContent = cw.value || "—";
        card.appendChild(val);
        if (cw.sub) { const s = document.createElement("div"); s.className = "widget-sub"; s.textContent = cw.sub; card.appendChild(s); }
        if (isHa && cw.details.categories) {
          const preview = [
            ...(cw.details.categories.lights || []),
            ...(cw.details.categories.media || []),
          ].slice(0, 3);
          if (preview.length) {
            const list = document.createElement("div");
            list.className = "widget-mini-list";
            preview.forEach((item) => {
              const row = document.createElement("div");
              row.className = "widget-mini-row";
              row.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:6px;";
              const nameEl = document.createElement("span");
              nameEl.style.cssText = "overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;";
              nameEl.textContent = item.name || item.entity_id;
              const isOn = String(item.state || "").toLowerCase() === "on";
              const btn = mkMiniBtn(isOn ? "ON" : String(item.state || "OFF").toUpperCase(), async () => {
                btn.disabled = true;
                await fetch("/nadia/ui/ha/action", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ entity_id: item.entity_id, action: "toggle" }),
                });
                pollWidgets();
              });
              row.appendChild(nameEl); row.appendChild(btn);
              list.appendChild(row);
            });
            card.appendChild(list);
          }
        }
        dock.appendChild(card);
      });
    }
  };

  const pollWidgets = async (refreshWeather = false) => {
    // Never freeze live CPU/RAM telemetry during inference (only skip when tab is hidden).
    if (document.hidden && !refreshWeather) return;
    try {
      const qs = refreshWeather ? "?refresh_weather=true" : "";
      const wRes = await fetch(`/nadia/ui/widgets${qs}`);
      if (wRes.ok) {
        const data = await wRes.json();
        renderWidgets(data);
        const t = data.telemetry || {};
        $("healthDot").className = t.swap_pressure_warning ? "dot warn" : "dot ok";
        const idleSec = (Date.now() - state.lastActivity) / 1000;
        const limit = Number($("inpSleep").value) || 90;
        if (!state.busy && !mic.recording && !state.speakingAudio && !state.previewing) {
          if (t.swap_pressure_warning || idleSec > limit) setMascotState("sleep");
        }
      }
    } catch (_) { $("healthDot").className = "dot"; }
  };

  // --- Chat Send ---
  const sendMessage = async (rawText) => {
    const text = (rawText || "").trim();
    const pendingImgs = state.pendingImages.slice();
    const docIds = state.pendingDocs.map((d) => d.doc_id).filter(Boolean);
    if ((!text && !pendingImgs.length) || state.busy) return;
    if (state.activeView !== "chat") switchView("chat");
    const preCtx = updateCtxMeter(text);
    if (preCtx.pct >= state.autoCompactPct && state.messages.length >= 6) {
      await compactContextWithVision(true);
    }
    state.lastActivity = Date.now(); state.previewing = false; state.busy = true;
    speech.stop(); $("btnStop").classList.remove("hidden"); $("btnSend").disabled = true;

    const displayLabel = pendingImgs.length
      ? `${text || "Analyze attached image(s)."} [${pendingImgs.length} image(s)]`
      : text;
    addMessage("user", displayLabel);
    const userMsgContent = pendingImgs.length
      ? [
          { type: "text", text: text || "Describe and read any text in the attached image(s)." },
          ...pendingImgs.map((im) => ({ type: "image_url", image_url: { url: im.dataUrl } })),
        ]
      : text;
    const msgsToSend = [...state.messages, { role: "user", content: userMsgContent }];
    state.messages.push({ role: "user", content: displayLabel });
    if (pendingImgs.length) { state.pendingImages = []; renderAttachChips(); }

    const assistantEl = addMessage("assistant", "");
    const textNode = document.createTextNode("");
    assistantEl.textContent = ""; assistantEl.appendChild(textNode);

    const addon = ($("inpPersonaAddon").value || "").trim();
    const apiMessages = addon ? [{ role: "system", content: `Your name is ${$("personaTitle").textContent}. ${addon}` }, ...msgsToSend] : msgsToSend;
    setMascotState("thinking");
    let full = ""; let speakBuf = ""; const autoSpeak = state.autoSpeak;
    const ctrl = new AbortController(); state.abortCtrl = ctrl;

    try {
      const resp = await fetch("/v1/chat/completions", {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: ctrl.signal,
        body: JSON.stringify({
          model: ($("telModel") && $("telModel").textContent) || state.activeModel || "local",
          messages: apiMessages, stream: true, web_search: state.searchMode, assistant_tools: true,
          use_default_prompt: !addon, optical_recall: state.opticalRecall, optical_ocr: state.opticalOcr,
          optical_session_id: "companion", doc_rag: state.docRag || docIds.length > 0,
          doc_ids: docIds, nadia_agent: state.activeAgentId || undefined, nadia_ui_events: true,
        }),
      });
      if (!resp.ok || !resp.body) { textNode.nodeValue = `Error (${resp.status}): ${(await resp.text()).slice(0, 240)}`; return; }
      const reader = resp.body.getReader(); const decoder = new TextDecoder(); let pending = "";
      let pendingRender = false;
      let renderRafId = null;
      const flushRender = () => {
        pendingRender = false;
        renderRafId = null;
        textNode.nodeValue = full;
        const sc = $("chatScroll");
        if (sc) sc.scrollTop = sc.scrollHeight;
      };
      const scheduleRender = () => {
        if (pendingRender) return;
        pendingRender = true;
        renderRafId = requestAnimationFrame(flushRender);
      };
      while (true) {
        const { done, value } = await reader.read(); if (done) break;
        pending += decoder.decode(value, { stream: true });
        const lines = pending.split("\n"); pending = lines.pop() || "";
        for (const rawLine of lines) {
          const line = rawLine.trim(); if (!line.startsWith("data: ")) continue;
          const payload = line.slice(6).trim(); if (payload === "[DONE]") continue;
          let obj = null; try { obj = JSON.parse(payload); } catch (_) { continue; }
          if (obj.nadia_state) { setMascotState(obj.nadia_state, obj.detail); continue; }
          if (obj.nadia_meta) { appendMeta(assistantEl, obj.nadia_meta); continue; }
          if (obj.nadia_tool_call) {
            const tcName = String(obj.nadia_tool_call);
            appendMeta(assistantEl, { tool: { tool: tcName } });
            if (["create_custom_tool", "delete_custom_tool", "create_connector_draft", "discover_and_draft_connector"].includes(tcName)) {
              state.toolsCache = [];
              loadConnectors();
              pollWidgets();
              if ($("toolsModalList") && $("toolsDrawer") && !$("toolsDrawer").classList.contains("hidden")) {
                renderToolsInto($("toolsModalList"), state.toolsFilter, state.toolsModalQuery, $("toolsModalCount"), true);
              }
            } else if (tcName === "configure_dashboard_widget") {
              fetch("/nadia/ui/prefs").then((r) => r.json()).then((p) => {
                if (Array.isArray(p.widgets)) state.widgets = p.widgets;
                if (p.widget_sizes && typeof p.widget_sizes === "object") state.widgetSizes = p.widget_sizes;
                pollWidgets();
              }).catch(() => {});
            } else if (["create_agent_persona", "update_agent_persona", "delete_agent_persona", "install_prebuilt_agent"].includes(tcName)) {
              refreshChatPersonaPicker();
              if (typeof loadAgents === "function") loadAgents();
            } else if (["delegate_agent_task", "schedule_agent_task", "save_research_report", "cancel_agent_task"].includes(tcName)) {
              refreshAgentTaskBadge();
              if (window.NadiaAgentsDocker && state.activeView === "agents") {
                window.NadiaAgentsDocker.loadAgentTasksMonitor();
                window.NadiaAgentsDocker.loadAgentArtifactsView();
              }
            }
            continue;
          }
          const delta = obj.choices && obj.choices[0] && obj.choices[0].delta && obj.choices[0].delta.content;
          if (delta) {
            full += delta; scheduleRender();
            if (autoSpeak) { speakBuf += delta; let s = null; [s, speakBuf] = extractSentence(speakBuf); if (s) speech.enqueue(s); }
          }
        }
      }
      if (renderRafId !== null) cancelAnimationFrame(renderRafId);
      if (pendingRender) flushRender();
      if (autoSpeak && speakBuf.trim()) speech.enqueue(speakBuf.trim());
      if (full) {
        const metaEl = assistantEl.querySelector(".msg-meta");
        const a2uiEls = Array.from(assistantEl.querySelectorAll(".a2ui-surface"));
        renderMessageText(assistantEl, full);
        a2uiEls.forEach((n) => assistantEl.appendChild(n));
        if (metaEl) assistantEl.appendChild(metaEl);
        state.messages.push({ role: "assistant", content: full });
        await persistCurrentConversation(); updateCtxMeter(); pollWidgets();
      }
    } catch (err) {
      if (err.name === "AbortError") textNode.nodeValue = full || "(Stopped)";
      else textNode.nodeValue = `Request error: ${err.message}`;
    } finally {
      state.busy = false; state.abortCtrl = null; state.lastActivity = Date.now();
      $("btnStop").classList.add("hidden"); $("btnSend").disabled = false;
      if (!state.speakingAudio && !mic.recording) setMascotState("idle");
    }
  };

  const archiveCurrentChat = async () => {
    if (!state.messages.length) return addMessage("system-note", "Nothing to archive yet.");
    setMascotState("searching", "Archiving chat to PNG…");
    try {
      const r = await fetch("/nadia/archive/render", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: "companion", turn_range: `1-${state.messages.length}`, turns: state.messages,
          tags: ["companion", "chat", state.currentConvTitle.toLowerCase()],
          summary: state.messages.map((m) => m.content).join(" | ").slice(0, 500),
        }),
      });
      const d = await r.json();
      addMessage("system-note", `Archived ${d.count || 0} PNG page(s) to optical memory.`);
      if (state.activeView === "memory") loadMemoryView();
    } catch (err) { addMessage("system-note", `Archive error: ${err.message}`); }
    finally { setMascotState("idle"); }
  };

  const savePrefs = async () => {
    const payload = {
      mascot_id: $("selMascot").value, theme_id: $("selTheme").value, accessory: $("selAccessory").value,
      persona_name: ($("inpPersonaName").value || "Mochi").trim(),
      persona_prompt_addon: ($("inpPersonaAddon").value || "").trim(),
      auto_speak: state.autoSpeak, web_search_mode: state.searchMode,
      voice_id: ($("selVoice") && $("selVoice").value) || state.voiceId || "auto",
      voice_gender: state.voiceGender || "female",
      voice_speed: Number(state.voiceSpeed) || 1.0,
      optical_recall: state.opticalRecall, optical_ocr: state.opticalOcr,
      sleep_after_s: Number($("inpSleep").value) || 90,
      widgets: state.widgets, widget_sizes: state.widgetSizes,
      auto_sort_widgets: state.autoSortWidgets,
      widget_location: ($("inpWidgetCity").value || "").trim(),
      right_dock_open: state.rightDockOpen, chat_companion_open: state.chatCompanionOpen,
      left_rail_collapsed: state.leftRailCollapsed, always_show_mascot: state.alwaysShowMascot,
      ui_tier: state.uiTier, voice_silence_s: state.voiceSilenceS, auto_compact_pct: state.autoCompactPct,
    };
    const r = await fetch("/nadia/ui/prefs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    if (r.ok) { setPersonaName(payload.persona_name); applyLayoutState(); closeAllDrawers(); pollWidgets(true); }
  };

  const init = async () => {
    const [thData, mData, pr] = await Promise.all([
      fetch("/nadia/ui/themes").then((r) => r.json()),
      fetch("/nadia/ui/mascots").then((r) => r.json()),
      fetch("/nadia/ui/prefs").then((r) => r.json()),
    ]);
    state.themes = thData.themes || []; state.accessories = thData.accessories || [];
    state.mascots = mData.mascots || []; state.prefs = pr;
    state.mascots.forEach((m) => $("selMascot").add(new Option(m.builtin ? m.name : `${m.name} (custom)`, m.id)));
    state.themes.forEach((t) => $("selTheme").add(new Option(t.name, t.id)));
    state.accessories.forEach((a) => $("selAccessory").add(new Option(a.name, a.id)));

    $("selMascot").value = pr.mascot_id || "shiba-default";
    $("selTheme").value = pr.theme_id || "pumpkin-spice-mochi";
    $("selAccessory").value = pr.accessory || "none";
    $("inpPersonaName").value = pr.persona_name || "Mochi";
    setPersonaName(pr.persona_name || "Mochi");
    $("inpPersonaAddon").value = pr.persona_prompt_addon || "";
    state.autoSpeak = Boolean(pr.auto_speak); state.opticalRecall = Boolean(pr.optical_recall); state.opticalOcr = Boolean(pr.optical_ocr);
    state.widgets = Array.isArray(pr.widgets) && pr.widgets.length ? pr.widgets : ["model_speed", "ram", "cpu", "calendar_next"];
    state.widgetSizes = (pr.widget_sizes && typeof pr.widget_sizes === "object") ? pr.widget_sizes : {};
    state.autoSortWidgets = pr.auto_sort_widgets !== false;
    state.rightDockOpen = pr.right_dock_open !== false;
    state.chatCompanionOpen = pr.chat_companion_open !== false;
    state.leftRailCollapsed = Boolean(pr.left_rail_collapsed);
    state.alwaysShowMascot = pr.always_show_mascot !== false;
    state.uiTier = pr.ui_tier || "auto";
    state.hostRamTier = pr.host_ram_tier || "16gb";
    state.effectiveUiTier = pr.effective_ui_tier || (state.uiTier === "lite" ? "lite" : "full");
    state.voiceSilenceS = Math.max(2, Math.min(30, Number(pr.voice_silence_s) || 5));
    state.voiceId = pr.voice_id || "auto";
    state.voiceGender = pr.voice_gender === "male" ? "male" : "female";
    state.voiceSpeed = Math.max(0.75, Math.min(1.35, Number(pr.voice_speed) || 1.0));
    if (typeof speech.setVoiceOptions === "function") {
      speech.setVoiceOptions({ voice: state.voiceId, gender: state.voiceGender, speed: state.voiceSpeed });
    }
    if ($("rngVoiceSpeed")) $("rngVoiceSpeed").value = String(state.voiceSpeed);
    if ($("voiceSpeedVal")) $("voiceSpeedVal").textContent = `${state.voiceSpeed.toFixed(2)}×`;
    setPressed($("btnVoiceFemale"), state.voiceGender !== "male");
    setPressed($("btnVoiceMale"), state.voiceGender === "male");
    state.autoCompactPct = Math.max(50, Math.min(95, Number(pr.auto_compact_pct) || 82));
    state.allowCalendarWrites = Boolean(pr.allow_calendar_writes);
    setPressed($("btnAllowCalWrites"), state.allowCalendarWrites);
    if ($("inpVoiceSilence")) $("inpVoiceSilence").value = state.voiceSilenceS;
    $("inpWidgetCity").value = pr.widget_location || "";
    $("inpSleep").value = pr.sleep_after_s || 90;

    setPressed($("btnAutoSpeak"), state.autoSpeak);
    setPressed($("btnOptical"), state.opticalRecall);
    setPressed($("btnOcr"), state.opticalOcr);
    setSearchMode(pr.web_search_mode || "auto");
    applyTheme($("selTheme").value);

    const qp = new URLSearchParams(window.location.search);
    if (qp.get("ui") === "lite" || qp.get("ui") === "full") state.effectiveUiTier = qp.get("ui");
    applyLayoutState();
    mascot.setAccessory($("selAccessory").value);
    await loadPackAndApply($("selMascot").value);

    if (qp.get("mascot")) { $("selMascot").value = qp.get("mascot"); await loadPackAndApply(qp.get("mascot")); }
    if (qp.get("theme")) { $("selTheme").value = qp.get("theme"); applyTheme(qp.get("theme")); }
    if (qp.get("acc")) { $("selAccessory").value = qp.get("acc"); mascot.setAccessory(qp.get("acc")); }
    if (qp.get("persona")) setPersonaName(qp.get("persona"));
    if (qp.get("state")) { state.previewing = true; setMascotState(qp.get("state"), qp.get("detail") || undefined); }

    syncHeroVisibility();
    await refreshConversations();
    refreshChatPersonaPicker();
    refreshAgentTaskBadge();
    pollWidgets();
    restartPollTimer();
    if (qp.get("view")) switchView(qp.get("view"));
    if (qp.get("quickchat") === "1" && state.activeView !== "chat") toggleFloatingChat();
    if (qp.get("settings")) openSettings(qp.get("settings"));
    if (qp.get("customize") === "1") openCustomize();
    if (qp.get("ask")) sendMessage(qp.get("ask"));
    renderCustomizePickers();
  };

  // --- Tab-Aware Default Personas for Floating Quick-Chat ---
  const TAB_DEFAULT_AGENTS = {
    docker: ["docker-expert", "podman-expert"],
    tools: ["nadia-dev"],
    models: ["nadia-support", "nadia-dev"],
    memory: ["research-expert"],
    agents: ["nadia-dev", "nadia-support"],
  };

  const resolveFloatTabAgent = (viewName) => {
    const candidates = TAB_DEFAULT_AGENTS[viewName] || [];
    const list = Array.isArray(state.enabledAgents) ? state.enabledAgents : [];
    for (const cid of candidates) {
      const found = list.find((a) => a.id === cid && a.enabled);
      if (found) return found;
    }
    return null;
  };

  const syncFloatingChatPersona = (viewName) => {
    const defName = (state.prefs && state.prefs.persona_name) || "Mochi";
    const defMascot = (state.prefs && state.prefs.mascot_id) || "shiba-default";
    const targetAgent = viewName === "chat" ? null : resolveFloatTabAgent(viewName);
    const targetId = targetAgent ? targetAgent.id : null;
    if (targetId !== state.floatAgentId) {
      state.floatAgentId = targetId;
      state.floatMessages = [];
      const log = $("floatChatLog");
      if (log) log.textContent = "";
    }
    const displayName = targetAgent ? (targetAgent.persona_name || targetAgent.name || targetAgent.id) : defName;
    if ($("floatChatTitle")) $("floatChatTitle").textContent = `Quick Ask · ${displayName}`;
    if ($("floatChatInput")) {
      $("floatChatInput").placeholder = targetAgent
        ? `Ask ${displayName}…`
        : "Add event, task, note, or ask…";
    }
    const floatEl = $("floatingMascot");
    if (floatEl) floatEl.title = `Click to ask ${displayName} (drag to move)`;
    if (viewName !== "chat") {
      loadPackAndApply(targetAgent && targetAgent.mascot_id ? targetAgent.mascot_id : defMascot);
    } else {
      const activeChatAgent = (state.enabledAgents || []).find((a) => a.id === state.activeAgentId);
      loadPackAndApply(activeChatAgent && activeChatAgent.mascot_id ? activeChatAgent.mascot_id : defMascot);
    }
  };

  // --- Floating Quick-Chat Window (Non-Chat Tabs) ---
  const appendFloatMsg = (role, text, meta) => {
    const log = $("floatChatLog");
    const div = document.createElement("div");
    div.className = `msg ${role}`;
    if (role === "assistant" && text) renderMessageText(div, text);
    else div.textContent = text;
    if (meta) appendMeta(div, meta);
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    return div;
  };

  const toggleFloatingChat = () => {
    const pop = $("floatingChatPop");
    if (!pop) return;
    const willOpen = pop.classList.contains("hidden");
    pop.classList.toggle("hidden", !willOpen);
    if (willOpen) {
      syncFloatingChatPersona(state.activeView);
      positionFloatChatNearMascot();
      const log = $("floatChatLog");
      if (!log.children.length) {
        const activeTabAgent = resolveFloatTabAgent(state.activeView);
        if (activeTabAgent) {
          const dn = activeTabAgent.persona_name || activeTabAgent.name;
          appendFloatMsg("system-note", `Default persona for this tab: ${dn} (${activeTabAgent.name}).`);
        } else {
          appendFloatMsg("system-note", "Quick-add events, tasks, reminders, or notes without leaving this page.");
        }
      }
      $("floatChatInput").focus();
    }
  };

  const sendQuickMessage = async (rawText) => {
    const text = (rawText || "").trim();
    if (!text || state.busy) return;
    state.lastActivity = Date.now();
    state.previewing = false;
    state.busy = true;
    appendFloatMsg("user", text);
    const msgsToSend = [...state.floatMessages, { role: "user", content: text }];
    state.floatMessages.push({ role: "user", content: text });
    const aEl = appendFloatMsg("assistant", "");
    const tNode = document.createTextNode("");
    aEl.textContent = "";
    aEl.appendChild(tNode);
    setMascotState("thinking");
    let full = "";
    try {
      const resp = await fetch("/v1/chat/completions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model: ($("telModel") && $("telModel").textContent) || state.activeModel || "local",
          messages: msgsToSend,
          stream: true,
          web_search: state.searchMode,
          assistant_tools: true,
          use_default_prompt: !state.floatAgentId,
          nadia_agent: state.floatAgentId || undefined,
          nadia_ui_events: true,
        }),
      });
      if (!resp.ok || !resp.body) { tNode.nodeValue = `Error (${resp.status})`; return; }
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
          if (obj.nadia_meta) { appendMeta(aEl, obj.nadia_meta); continue; }
          const delta = obj.choices && obj.choices[0] && obj.choices[0].delta && obj.choices[0].delta.content;
          if (delta) { full += delta; tNode.nodeValue = full; $("floatChatLog").scrollTop = $("floatChatLog").scrollHeight; }
        }
      }
      if (full) {
        const metaEl = aEl.querySelector(".msg-meta");
        const a2uiEls = Array.from(aEl.querySelectorAll(".a2ui-surface"));
        renderMessageText(aEl, full);
        a2uiEls.forEach((n) => aEl.appendChild(n));
        if (metaEl) aEl.appendChild(metaEl);
        state.floatMessages.push({ role: "assistant", content: full });
        // Refresh the current tab live behind the quick-chat window!
        if (state.activeView === "calendar") loadCalendarView();
        else if (state.activeView === "tasks") loadTasksView();
        else if (state.activeView === "memory") loadMemoryView();
        else if (state.activeView === "docker" && window.NadiaAgentsDocker) {
          window.NadiaAgentsDocker.loadDockerView({});
        }
        pollWidgets();
      }
    } catch (err) {
      tNode.nodeValue = `Error: ${err.message}`;
    } finally {
      state.busy = false;
      state.lastActivity = Date.now();
      if (!state.speakingAudio && !mic.recording) setMascotState("idle");
    }
  };

  // --- Wire Navigation, Draggable Mascot, Quick-Chat, Calendar, Tasks & Drawers ---
  document.querySelectorAll(".rail-nav .rail-item").forEach((btn) => btn.addEventListener("click", () => switchView(btn.dataset.view)));
  $("btnToggleLeftRail").addEventListener("click", () => { state.leftRailCollapsed = !state.leftRailCollapsed; applyLayoutState(); persistLayoutPrefs(); });
  $("btnMobileMenu").addEventListener("click", () => $("leftRail").classList.toggle("mobile-open"));
  $("btnCloseRightDock").addEventListener("click", () => {
    if (window.innerWidth <= 960) {
      state.smallScreenDockOverride = false;
      applyLayoutState();
    } else {
      state.chatCompanionOpen = false;
      applyLayoutState();
      persistLayoutPrefs();
    }
  });
  if ($("btnChatDockShow")) $("btnChatDockShow").addEventListener("click", () => {
    if (window.innerWidth <= 960) {
      state.smallScreenDockOverride = true;
      applyLayoutState();
    } else {
      state.chatCompanionOpen = true;
      applyLayoutState();
      persistLayoutPrefs();
    }
  });
  window.addEventListener("resize", () => applyLayoutState());
  const toggleAlwaysMascot = async () => { state.alwaysShowMascot = !state.alwaysShowMascot; applyLayoutState(); await persistLayoutPrefs(); };
  $("btnAlwaysMascot").addEventListener("click", toggleAlwaysMascot);
  $("btnAlwaysMascotWidgets").addEventListener("click", toggleAlwaysMascot);
  if ($("segUiTier")) {
    $("segUiTier").querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", async () => {
      state.uiTier = b.dataset.tier;
      state.effectiveUiTier = (state.uiTier === "lite" || (state.uiTier === "auto" && state.hostRamTier === "4gb")) ? "lite" : "full";
      applyLayoutState();
      restartPollTimer();
      await persistLayoutPrefs();
    }));
  }

  // Floating Edit Modal actions (Save / Mark Done / Two-Step Delete)
  $("btnCloseItemEdit").addEventListener("click", closeAllDrawers);
  $("btnItemEditOpenTab").addEventListener("click", () => { closeAllDrawers(); switchView("tasks"); });
  $("btnSaveItemEdit").addEventListener("click", async () => {
    const it = state.editingItem;
    if (!it) return;
    const body = { text: $("inpEditItemText").value };
    if (it.kind === "reminder") body.when = $("inpEditItemWhen").value;
    const r = await fetch(`/nadia/ui/tasks/${encodeURIComponent(it.kind)}/${encodeURIComponent(it.id)}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (r.ok) {
      closeAllDrawers();
      if (state.activeView === "tasks") loadTasksView();
      pollWidgets();
    }
  });
  $("btnToggleItemEditDone").addEventListener("click", async () => {
    const it = state.editingItem;
    if (!it || it.kind === "note") return;
    const r = await fetch(`/nadia/ui/tasks/${encodeURIComponent(it.kind)}/${encodeURIComponent(it.id)}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ done: !it.done }),
    });
    if (r.ok) {
      it.done = !it.done;
      openItemDetailDrawer(it);
      if (state.activeView === "tasks") loadTasksView();
      pollWidgets();
    }
  });
  $("btnDeleteItemEdit").addEventListener("click", async () => {
    const it = state.editingItem;
    if (!it) return;
    const btn = $("btnDeleteItemEdit");
    if (!state.deleteArmed) {
      state.deleteArmed = true;
      btn.textContent = "Confirm Delete?";
      btn.classList.add("confirming");
      return;
    }
    await fetch(`/nadia/ui/tasks/${encodeURIComponent(it.kind)}/${encodeURIComponent(it.id)}`, { method: "DELETE" });
    closeAllDrawers();
    if (state.activeView === "tasks") loadTasksView();
    pollWidgets();
  });

  // Draggable floating mascot (drag > 6px moves & persists; click toggles floating quick-chat!)
  if ($("floatingMascot")) {
    const buddy = $("floatingMascot");
    buddy.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      const startX = e.clientX;
      const startY = e.clientY;
      const rect = buddy.getBoundingClientRect();
      let moved = false;
      buddy.setPointerCapture(e.pointerId);
      const onMove = (ev) => {
        const dx = ev.clientX - startX;
        const dy = ev.clientY - startY;
        if (!moved && Math.hypot(dx, dy) > 6) {
          moved = true;
          buddy.classList.add("dragging");
        }
        if (moved) {
          const c = clampFloatPos(rect.left + dx, rect.top + dy);
          buddy.style.left = `${c.left}px`;
          buddy.style.top = `${c.top}px`;
          buddy.style.right = "auto";
          buddy.style.bottom = "auto";
          positionFloatChatNearMascot();
        }
      };
      const onUp = (ev) => {
        buddy.removeEventListener("pointermove", onMove);
        buddy.removeEventListener("pointerup", onUp);
        buddy.removeEventListener("pointercancel", onUp);
        buddy.classList.remove("dragging");
        try { buddy.releasePointerCapture(ev.pointerId); } catch (_) {}
        if (moved) {
          const r = buddy.getBoundingClientRect();
          try { localStorage.setItem(FLOAT_POS_KEY, JSON.stringify({ left: Math.round(r.left), top: Math.round(r.top) })); } catch (_) {}
        } else {
          petMascot();
          toggleFloatingChat();
        }
      };
      buddy.addEventListener("pointermove", onMove);
      buddy.addEventListener("pointerup", onUp);
      buddy.addEventListener("pointercancel", onUp);
    });
    window.addEventListener("resize", () => { if (!buddy.classList.contains("hidden")) applySavedFloatPos(); });
  }

  $("btnCloseFloatChat").addEventListener("click", () => $("floatingChatPop").classList.add("hidden"));
  $("btnFloatOpenFullChat").addEventListener("click", () => { $("floatingChatPop").classList.add("hidden"); switchView("chat"); });
  $("floatChatForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const v = $("floatChatInput").value;
    $("floatChatInput").value = "";
    sendQuickMessage(v);
  });
  const MIC_SVG = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/></svg>';
  const runMicCapture = async (btn, onText, onError) => {
    const finishAndTranscribe = async () => {
      if (!mic.recording) return;
      btn.classList.remove("recording");
      btn.innerHTML = MIC_SVG;
      setMascotState("thinking", "Transcribing speech…");
      const wav = await mic.stop();
      if (!wav) return setMascotState("idle");
      try {
        const r = await fetch("/nadia/voice/transcribe-bytes", { method: "POST", headers: { "Content-Type": "audio/wav" }, body: wav });
        const data = await r.json();
        if (!r.ok) { onError(`STT unavailable: ${data.detail || r.status}`); return setMascotState("idle"); }
        if (!data.speech_detected || !data.text) return setMascotState("idle", "No speech detected.");
        onText(data.text);
      } catch (err) {
        onError(`STT error: ${err.message}`);
        setMascotState("idle");
      }
    };
    if (mic.recording) {
      await finishAndTranscribe();
      return;
    }
    speech.stop();
    try {
      btn.classList.add("recording");
      setMascotState("listening", `Listening… auto-sends after ${state.voiceSilenceS}s silence`);
      await mic.start({
        silenceTimeoutMs: state.voiceSilenceS * 1000,
        onCountdown: (rem, heard) => {
          btn.textContent = heard ? `${rem}s` : `${rem}`;
        },
        onSilence: () => { finishAndTranscribe(); },
      });
    } catch (err) {
      btn.classList.remove("recording");
      btn.innerHTML = MIC_SVG;
      onError(`Mic error: ${err.message}`);
    }
  };

  $("btnFloatMic").addEventListener("click", () => runMicCapture($("btnFloatMic"), sendQuickMessage, (m) => appendFloatMsg("system-note", m)));

  $("btnQuickTheme").addEventListener("click", async () => {
    if (!state.themes.length) return;
    const curIdx = state.themes.findIndex((t) => t.id === $("selTheme").value);
    const next = state.themes[(curIdx + 1) % state.themes.length];
    $("selTheme").value = next.id; applyTheme(next.id); await persistLayoutPrefs({ theme_id: next.id });
  });
  $("inpRailSearch").addEventListener("input", () => { state.railSearchQuery = $("inpRailSearch").value; renderRailChats(); });
  document.querySelectorAll(".starter-chip").forEach((b) => b.addEventListener("click", () => sendMessage(b.dataset.prompt)));

  // Composer
  $("promptInput").addEventListener("input", () => { const ta = $("promptInput"); ta.style.height = "auto"; ta.style.height = `${Math.min(140, ta.scrollHeight)}px`; });
  $("chatForm").addEventListener("submit", (e) => { e.preventDefault(); const v = $("promptInput").value; $("promptInput").value = ""; $("promptInput").style.height = "auto"; sendMessage(v); });
  $("promptInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); const v = $("promptInput").value; $("promptInput").value = ""; $("promptInput").style.height = "auto"; sendMessage(v); }
  });
  $("btnStop").addEventListener("click", () => { if (state.abortCtrl) state.abortCtrl.abort(); speech.stop(); });
  $("btnQuickModel").addEventListener("click", (e) => { e.stopPropagation(); toggleQuickModelMenu(); });
  if ($("btnQuickPersona")) {
    $("btnQuickPersona").addEventListener("click", (e) => {
      e.stopPropagation();
      const menu = $("quickPersonaMenu");
      if (!menu) return;
      const wasHidden = menu.classList.contains("hidden");
      menu.classList.toggle("hidden", !wasHidden);
      if (wasHidden) refreshChatPersonaPicker();
    });
    document.addEventListener("click", (e) => {
      const wrap = $("personaPickerWrap");
      const menu = $("quickPersonaMenu");
      if (wrap && menu && !wrap.contains(e.target)) menu.classList.add("hidden");
    });
  }
  // Context Window Pill & Optimizer
  if ($("btnCtxPill")) {
    $("btnCtxPill").addEventListener("click", (e) => {
      e.stopPropagation();
      $("ctxPopover").classList.toggle("hidden");
      updateCtxMeter();
    });
  }
  if ($("btnCompactNow")) $("btnCompactNow").addEventListener("click", async () => { $("ctxPopover").classList.add("hidden"); await compactContextWithVision(false); });
  if ($("btnOptimizeCtx")) {
    $("btnOptimizeCtx").addEventListener("click", async () => {
      const btn = $("btnOptimizeCtx");
      btn.textContent = "Optimizing…";
      btn.disabled = true;
      try {
        const r = await (await fetch("/nadia/ui/context/optimize", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })).json();
        $("ctxOptNote").textContent = r.status === "optimized"
          ? `Applied ${r.ctx_tokens.toLocaleString()} tokens (${r.kv_quant}).`
          : `${r.reason} Run: ${r.command}`;
        pollWidgets();
      } catch (err) {
        $("ctxOptNote").textContent = `Optimize error: ${err.message}`;
      } finally {
        btn.textContent = "Optimize Context";
        btn.disabled = false;
      }
    });
  }
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".model-picker-wrap")) $("quickModelMenu").classList.add("hidden");
    if (!e.target.closest(".ctx-picker-wrap") && $("ctxPopover")) $("ctxPopover").classList.add("hidden");
  });

  // Generic draggable header helper for floating windows (#itemEditModal & #floatingChatPop)
  const makeDraggableWindow = (winEl, handleEl) => {
    if (!winEl || !handleEl) return;
    handleEl.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || e.target.closest("button, input, textarea, select, a")) return;
      e.preventDefault();
      const sx = e.clientX;
      const sy = e.clientY;
      const rect = winEl.getBoundingClientRect();
      winEl.style.transform = "none";
      winEl.style.left = `${Math.round(rect.left)}px`;
      winEl.style.top = `${Math.round(rect.top)}px`;
      winEl.style.right = "auto";
      winEl.style.bottom = "auto";
      winEl.classList.add("dragging");
      handleEl.setPointerCapture(e.pointerId);
      const onMove = (ev) => {
        const w = rect.width;
        const nl = Math.max(8, Math.min(window.innerWidth - Math.min(w, 180) - 8, rect.left + (ev.clientX - sx)));
        const nt = Math.max(8, Math.min(window.innerHeight - 52, rect.top + (ev.clientY - sy)));
        winEl.style.left = `${Math.round(nl)}px`;
        winEl.style.top = `${Math.round(nt)}px`;
      };
      const onUp = (ev) => {
        handleEl.removeEventListener("pointermove", onMove);
        handleEl.removeEventListener("pointerup", onUp);
        handleEl.removeEventListener("pointercancel", onUp);
        winEl.classList.remove("dragging");
        try { handleEl.releasePointerCapture(ev.pointerId); } catch (_) {}
      };
      handleEl.addEventListener("pointermove", onMove);
      handleEl.addEventListener("pointerup", onUp);
      handleEl.addEventListener("pointercancel", onUp);
    });
  };
  makeDraggableWindow($("itemEditModal"), $("itemEditHeader"));
  makeDraggableWindow($("floatingChatPop"), $("floatingChatPop") && $("floatingChatPop").querySelector(".float-chat-head"));

  // Calendar write permission toggle & Google OAuth read+write wizard
  if ($("btnAllowCalWrites")) {
    $("btnAllowCalWrites").addEventListener("click", async () => {
      const nextVal = !state.allowCalendarWrites;
      const r = await fetch("/nadia/ui/calendars/permission", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ allow_writes: nextVal }),
      });
      if (r.ok) {
        state.allowCalendarWrites = nextVal;
        setPressed($("btnAllowCalWrites"), nextVal);
      }
    });
  }
  if ($("btnGcalAuthUrl")) {
    $("btnGcalAuthUrl").addEventListener("click", async () => {
      const cid = ($("inpGcalClientId").value || "").trim();
      if (!cid) { $("gcalAuthStatus").textContent = "Enter your Google Desktop OAuth Client ID first."; return; }
      const r = await fetch("/nadia/ui/calendars/google/oauth-url", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: cid }),
      });
      const d = await r.json();
      if (r.ok && d.auth_url) renderMessageText($("gcalAuthStatus"), `Open this link, authorize, then paste the code above: ${d.auth_url}`);
      else $("gcalAuthStatus").textContent = `Error: ${d.detail || r.status}`;
    });
  }
  if ($("btnGcalExchange")) {
    $("btnGcalExchange").addEventListener("click", async () => {
      const client_id = ($("inpGcalClientId").value || "").trim();
      const client_secret = ($("inpGcalClientSecret").value || "").trim();
      const code = ($("inpGcalCode").value || "").trim();
      if (!client_id || !client_secret || !code) {
        $("gcalAuthStatus").textContent = "Provide Client ID, Client Secret, and the authorization code.";
        return;
      }
      const r = await fetch("/nadia/ui/calendars/google/exchange", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id, client_secret, code, name: "google" }),
      });
      const d = await r.json();
      if (r.ok) {
        $("gcalAuthStatus").textContent = "Connected Google Calendar with read + write access!";
        loadCalendarSources();
        pollWidgets();
      } else {
        $("gcalAuthStatus").textContent = `Error: ${d.detail || r.status}`;
      }
    });
  }

  // Resizable Floating Edit Modal (#itemModalResizeHandle)
  if ($("itemModalResizeHandle")) {
    const mHandle = $("itemModalResizeHandle");
    const modal = $("itemEditModal");
    mHandle.addEventListener("pointerdown", (e) => {
      e.preventDefault(); e.stopPropagation();
      const sx = e.clientX; const sy = e.clientY;
      const rect = modal.getBoundingClientRect();
      modal.style.transform = "none";
      modal.style.left = `${rect.left}px`;
      modal.style.top = `${rect.top}px`;
      mHandle.setPointerCapture(e.pointerId);
      const onMove = (ev) => {
        const nw = Math.max(340, Math.min(window.innerWidth - rect.left - 12, rect.width + (ev.clientX - sx)));
        const nh = Math.max(280, Math.min(window.innerHeight - rect.top - 12, rect.height + (ev.clientY - sy)));
        modal.style.width = `${Math.round(nw)}px`;
        modal.style.height = `${Math.round(nh)}px`;
      };
      const onUp = (ev) => {
        mHandle.removeEventListener("pointermove", onMove);
        mHandle.removeEventListener("pointerup", onUp);
        mHandle.removeEventListener("pointercancel", onUp);
        try { mHandle.releasePointerCapture(ev.pointerId); } catch (_) {}
      };
      mHandle.addEventListener("pointermove", onMove);
      mHandle.addEventListener("pointerup", onUp);
      mHandle.addEventListener("pointercancel", onUp);
    });
  }

  if ($("inpVoiceSilence")) {
    $("inpVoiceSilence").addEventListener("change", async () => {
      state.voiceSilenceS = Math.max(2, Math.min(30, Number($("inpVoiceSilence").value) || 5));
      $("inpVoiceSilence").value = state.voiceSilenceS;
      await persistLayoutPrefs();
    });
  }

  if ($("btnHibernate")) {
    $("btnHibernate").addEventListener("click", async () => {
      try {
        const r = await (await fetch("/nadia/hibernate", { method: "POST" })).json();
        addMessage("system-note", `Hibernate status: ${r.status} (est. idle RAM ~${r.est_idle_ram_mb || 60} MB).`);
        setMascotState("sleep", "Hibernated to free RAM.");
      } catch (err) { addMessage("system-note", `Hibernate error: ${err.message}`); }
    });
  }
  if ($("btnRefreshDocker")) {
    $("btnRefreshDocker").addEventListener("click", () => {
      if (window.NadiaAgentsDocker) {
        window.NadiaAgentsDocker.loadDockerView({
          onAskChat: (prompt) => {
            switchView("chat");
            sendMessage(prompt);
          },
        });
      }
    });
  }
  if ($("btnDockerSimpleSetup")) {
    $("btnDockerSimpleSetup").addEventListener("click", () => {
      switchView("chat");
      sendMessage("Explain Docker and home apps in plain English and walk me through setting it up safely step by step.");
    });
  }
  if ($("simpleAgentTemplates")) {
    let selectedSimpleTools = "";
    $("simpleAgentTemplates").querySelectorAll("button[data-tpl-name]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if ($("inpSimpleAgentName")) $("inpSimpleAgentName").value = btn.dataset.tplName || "";
        if ($("inpSimpleAgentGoal")) $("inpSimpleAgentGoal").value = btn.dataset.tplGoal || "";
        if ($("selSimpleAgentGender")) $("selSimpleAgentGender").value = btn.dataset.tplGender || "female";
        selectedSimpleTools = btn.dataset.tplTools || "";
      });
    });
    if ($("btnSimpleCreateAgent")) {
      $("btnSimpleCreateAgent").addEventListener("click", async () => {
        const name = ($("inpSimpleAgentName").value || "").trim();
        const goal = ($("inpSimpleAgentGoal").value || "").trim();
        const status = $("simpleAgentStatus");
        if (!name) {
          if (status) status.textContent = "Please give your helper a name first.";
          return;
        }
        const id = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || `helper-${Date.now()}`;
        const tools = selectedSimpleTools.split(",").map((s) => s.trim()).filter(Boolean);
        const sys = goal ? `You are ${name}. ${goal}` : `You are ${name}, a friendly, plain-English local helper.`;
        const gender = ($("selSimpleAgentGender") && $("selSimpleAgentGender").value) || "female";
        const r = await fetch("/nadia/ui/agents", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id, name, description: goal, system_prompt: sys, allowed_tools: tools, voice_gender: gender }),
        });
        if (r.ok) {
          $("inpSimpleAgentName").value = "";
          $("inpSimpleAgentGoal").value = "";
          selectedSimpleTools = "";
          if (status) status.textContent = `Created helper "${name}"! Tap "Use in Chat" below.`;
          if (window.NadiaAgentsDocker) window.NadiaAgentsDocker.loadAgentsView();
        } else if (status) {
          status.textContent = "Could not create helper. Try a different name.";
        }
      });
    }
  }
  if ($("btnSimpleAskBuildAgent")) {
    $("btnSimpleAskBuildAgent").addEventListener("click", () => {
      switchView("chat");
      sendMessage("Help me design a custom friendly assistant for my daily tasks in plain English.");
    });
  }
  if ($("activeAgentBadge")) {
    $("activeAgentBadge").style.cursor = "pointer";
    $("activeAgentBadge").addEventListener("click", async () => {
      if (!state.activeAgentId) return;
      await selectAgentForChat(null, { freshChat: true });
    });
  }
  if ($("btnCreateAgent")) {
    $("btnCreateAgent").addEventListener("click", async () => {
      const id = ($("inpNewAgentId").value || "").trim().toLowerCase();
      const name = ($("inpNewAgentName").value || "").trim() || id;
      const tools = ($("inpNewAgentTools").value || "").split(",").map((s) => s.trim()).filter(Boolean);
      const sys = ($("inpNewAgentPrompt").value || "").trim() || `You are ${name}, a helpful local assistant.`;
      const gender = ($("selNewAgentGender") && $("selNewAgentGender").value) || "female";
      if (!id) return addMessage("system-note", "Provide an agent ID (e.g. meal-planner).");
      const r = await fetch("/nadia/ui/agents", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id, name, system_prompt: sys, allowed_tools: tools, voice_gender: gender }),
      });
      if (r.ok) {
        $("inpNewAgentId").value = ""; $("inpNewAgentName").value = "";
        $("inpNewAgentTools").value = ""; $("inpNewAgentPrompt").value = "";
        if (window.NadiaAgentsDocker) window.NadiaAgentsDocker.loadAgentsView();
      }
    });
  }
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/ui/sw.js").catch(() => {});
  }
  $("btnAutoSpeak").addEventListener("click", () => { state.autoSpeak = !state.autoSpeak; setPressed($("btnAutoSpeak"), state.autoSpeak); });
  if ($("btnDocRag")) $("btnDocRag").addEventListener("click", () => { state.docRag = !state.docRag; setPressed($("btnDocRag"), state.docRag); });
  if ($("btnAttach") && $("inpAttachFile")) {
    $("btnAttach").addEventListener("click", () => $("inpAttachFile").click());
    $("inpAttachFile").addEventListener("change", (e) => {
      handleAttachedFiles(e.target.files, { addChip: state.activeView !== "memory" });
      e.target.value = "";
    });
  }
  if ($("btnDocsUpload") && $("inpAttachFile")) {
    $("btnDocsUpload").addEventListener("click", () => $("inpAttachFile").click());
  }
  if ($("btnDocsSearch") && $("inpDocsSearch")) {
    const runDocSearch = async () => {
      const q = ($("inpDocsSearch").value || "").trim();
      const box = $("localDocsSearchResults");
      if (!q || !box) return;
      box.innerHTML = "<p class='hint'>Searching…</p>";
      try {
        const res = await (await fetch("/nadia/ui/docs/search", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query: q, limit: 5 }),
        })).json();
        box.innerHTML = "";
        if (!res.hits || !res.hits.length) {
          box.innerHTML = "<p class='hint'>No matching passages.</p>";
          return;
        }
        res.hits.forEach((h) => {
          const card = document.createElement("div"); card.className = "mem-card";
          const main = document.createElement("div"); main.className = "mem-main";
          const ti = document.createElement("div"); ti.className = "mem-title"; ti.textContent = h.citation;
          const body = document.createElement("div"); body.className = "tool-row-desc"; body.textContent = h.content.slice(0, 320);
          main.appendChild(ti); main.appendChild(body); card.appendChild(main); box.appendChild(card);
        });
      } catch (_) { box.innerHTML = "<p class='hint'>Search failed.</p>"; }
    };
    $("btnDocsSearch").addEventListener("click", runDocSearch);
    $("inpDocsSearch").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); runDocSearch(); } });
  }
  const composerCard = $("chatForm");
  if (composerCard) {
    composerCard.addEventListener("dragover", (e) => { e.preventDefault(); composerCard.classList.add("drag-over"); });
    composerCard.addEventListener("dragleave", () => composerCard.classList.remove("drag-over"));
    composerCard.addEventListener("drop", (e) => {
      e.preventDefault();
      composerCard.classList.remove("drag-over");
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
        handleAttachedFiles(e.dataTransfer.files, { addChip: true });
      }
    });
  }
  if ($("promptInput")) {
    $("promptInput").addEventListener("paste", (e) => {
      const items = (e.clipboardData && e.clipboardData.items) || [];
      const imgFiles = [];
      for (const it of items) {
        if (it.kind === "file" && it.type && it.type.startsWith("image/")) {
          const f = it.getAsFile();
          if (f) imgFiles.push(f);
        }
      }
      if (imgFiles.length) handleAttachedFiles(imgFiles, { addChip: true });
    });
  }
  $("btnOptical").addEventListener("click", () => { state.opticalRecall = !state.opticalRecall; setPressed($("btnOptical"), state.opticalRecall); });
  $("btnOcr").addEventListener("click", () => { state.opticalOcr = !state.opticalOcr; setPressed($("btnOcr"), state.opticalOcr); });
  $("segSearch").querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", () => setSearchMode(b.dataset.mode)));

  // Google Calendar controls
  $("btnCalToggleCreate").addEventListener("click", () => {
    $("calCreatePanel").classList.toggle("hidden");
    if (!$("calCreatePanel").classList.contains("hidden") && !$("inpNewEvStart").value) {
      $("inpNewEvStart").value = `${isoDate(new Date())} 09:00`;
      $("inpNewEvTitle").focus();
    }
  });
  $("btnCalCancelCreate").addEventListener("click", () => $("calCreatePanel").classList.add("hidden"));
  $("btnCloseCalPop").addEventListener("click", () => $("calEventPopover").classList.add("hidden"));
  $("btnCalToday").addEventListener("click", () => { state.calCursor = new Date(); loadCalendarView(); });
  $("btnCalPrev").addEventListener("click", () => {
    const c = state.calCursor;
    if (state.calMode === "month") state.calCursor = new Date(c.getFullYear(), c.getMonth() - 1, 1);
    else if (state.calMode === "week") state.calCursor = new Date(c.getFullYear(), c.getMonth(), c.getDate() - 7);
    else state.calCursor = new Date(c.getFullYear(), c.getMonth(), c.getDate() - 1);
    loadCalendarView();
  });
  $("btnCalNext").addEventListener("click", () => {
    const c = state.calCursor;
    if (state.calMode === "month") state.calCursor = new Date(c.getFullYear(), c.getMonth() + 1, 1);
    else if (state.calMode === "week") state.calCursor = new Date(c.getFullYear(), c.getMonth(), c.getDate() + 7);
    else state.calCursor = new Date(c.getFullYear(), c.getMonth(), c.getDate() + 1);
    loadCalendarView();
  });
  $("calViewModeBar").querySelectorAll(".seg-btn").forEach((b) => {
    b.addEventListener("click", () => {
      state.calMode = b.dataset.mode;
      $("calViewModeBar").querySelectorAll(".seg-btn").forEach((x) => setPressed(x, x.dataset.mode === state.calMode));
      loadCalendarView();
    });
  });
  $("formAddCalEvent").addEventListener("submit", async (e) => {
    e.preventDefault();
    const title = $("inpNewEvTitle").value.trim(); const start = $("inpNewEvStart").value.trim();
    const duration_minutes = Number($("inpNewEvDur").value) || 60;
    const location = ($("inpNewEvLoc").value || "").trim();
    if (!title || !start) return;
    await fetch("/nadia/ui/calendar/events", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title, start, duration_minutes, location }) });
    $("inpNewEvTitle").value = ""; $("inpNewEvStart").value = ""; $("inpNewEvLoc").value = "";
    $("calCreatePanel").classList.add("hidden");
    loadCalendarView(); pollWidgets();
  });
  $("btnCalOpenIntegrations").addEventListener("click", () => openSettings("integrations"));

  // Tasks & Notes View
  $("formAddTask").addEventListener("submit", async (e) => {
    e.preventDefault(); const text = $("inpNewTask").value.trim(); const kind = $("selNewTaskKind").value; if (!text) return;
    await fetch("/nadia/ui/tasks", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind, text }) });
    $("inpNewTask").value = ""; loadTasksView(); pollWidgets();
  });
  $("formAddNote").addEventListener("submit", async (e) => {
    e.preventDefault(); const text = $("inpNewNote").value.trim(); if (!text) return;
    await fetch("/nadia/ui/tasks", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: "note", text }) });
    $("inpNewNote").value = ""; loadTasksView(); pollWidgets();
  });

  // Tools, Models & Memory Views
  $("inpViewToolsSearch").addEventListener("input", () => { state.viewToolsQuery = $("inpViewToolsSearch").value; renderToolsInto($("viewToolsList"), state.viewToolsFilter, state.viewToolsQuery, $("viewToolsCount"), false); });
  $("viewToolsFilterBar").querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", () => {
    state.viewToolsFilter = b.dataset.filter;
    $("viewToolsFilterBar").querySelectorAll(".seg-btn").forEach((x) => setPressed(x, x.dataset.filter === state.viewToolsFilter));
    renderToolsInto($("viewToolsList"), state.viewToolsFilter, state.viewToolsQuery, $("viewToolsCount"), false);
  }));
  $("btnViewUnloadCold").addEventListener("click", async () => { await fetch("/nadia/tools/unload", { method: "POST" }); renderToolsInto($("viewToolsList"), state.viewToolsFilter, state.viewToolsQuery, $("viewToolsCount"), true); pollWidgets(); });
  $("btnViewAddTool").addEventListener("click", () => openSettings("tools"));
  $("btnRefreshModels").addEventListener("click", () => loadModelsInto($("viewModelsList"), $("viewModelsNote"), "view"));
  const wireModelToolbar = (mode, searchId, sortBarId, dirBtnId, taskBarId, boxId, noteId) => {
    const isView = mode === "view";
    const sInp = $(searchId);
    if (sInp) {
      sInp.addEventListener("input", () => {
        if (isView) state.viewModelsQuery = sInp.value; else state.modelsQuery = sInp.value;
        renderModelsList($(boxId), $(noteId), mode);
      });
    }
    const sortBar = $(sortBarId);
    if (sortBar) {
      sortBar.querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", () => {
        if (isView) state.viewModelsSort = b.dataset.sort; else state.modelsSort = b.dataset.sort;
        sortBar.querySelectorAll(".seg-btn").forEach((x) => setPressed(x, x === b));
        renderModelsList($(boxId), $(noteId), mode);
      }));
    }
    const dirBtn = $(dirBtnId);
    if (dirBtn) {
      dirBtn.addEventListener("click", () => {
        const cur = isView ? state.viewModelsSortDir : state.modelsSortDir;
        const next = cur === "desc" ? "asc" : "desc";
        if (isView) state.viewModelsSortDir = next; else state.modelsSortDir = next;
        dirBtn.textContent = next === "desc" ? "↓" : "↑";
        renderModelsList($(boxId), $(noteId), mode);
      });
    }
    const taskBar = $(taskBarId);
    if (taskBar) {
      taskBar.querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", () => {
        if (isView) state.viewModelsTask = b.dataset.task; else state.modelsTask = b.dataset.task;
        taskBar.querySelectorAll(".seg-btn").forEach((x) => setPressed(x, x === b));
        renderModelsList($(boxId), $(noteId), mode);
      }));
    }
  };
  wireModelToolbar("settings", "inpModelsSearch", "modelsSortBar", "btnModelsSortDir", "modelsTaskBar", "modelsList", "modelsStatusNote");
  wireModelToolbar("view", "inpViewModelsSearch", "viewModelsSortBar", "btnViewModelsSortDir", "viewModelsTaskBar", "viewModelsList", "viewModelsNote");
  $("btnMemArchive").addEventListener("click", archiveCurrentChat);

  // Drawer Tools & Widgets search
  $("inpToolsModalSearch").addEventListener("input", () => { state.toolsModalQuery = $("inpToolsModalSearch").value; renderToolsInto($("toolsModalList"), state.toolsFilter, state.toolsModalQuery, $("toolsModalCount"), false); });
  $("inpSettingsToolsSearch").addEventListener("input", () => { state.settingsToolsQuery = $("inpSettingsToolsSearch").value; renderToolsInto($("settingsToolsList"), state.settingsToolsFilter, state.settingsToolsQuery, $("settingsToolsCount"), false); });
  $("settingsToolsFilterBar").querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", () => {
    state.settingsToolsFilter = b.dataset.filter;
    $("settingsToolsFilterBar").querySelectorAll(".seg-btn").forEach((x) => setPressed(x, x.dataset.filter === state.settingsToolsFilter));
    renderToolsInto($("settingsToolsList"), state.settingsToolsFilter, state.settingsToolsQuery, $("settingsToolsCount"), false);
  }));
  $("inpWidgetsSearch").addEventListener("input", () => { state.widgetsSearchQuery = $("inpWidgetsSearch").value; renderSettingsWidgetsTab(); });
  if ($("btnAutoSortWidgets")) {
    $("btnAutoSortWidgets").addEventListener("click", async () => {
      state.autoSortWidgets = !state.autoSortWidgets;
      setPressed($("btnAutoSortWidgets"), state.autoSortWidgets);
      await persistLayoutPrefs();
      if (state.lastWidgetData) renderWidgets(state.lastWidgetData);
    });
  }
  $("btnSaveWidgetCity").addEventListener("click", async () => { await persistLayoutPrefs(); pollWidgets(true); addMessage("system-note", `Weather city updated to '${($("inpWidgetCity").value || "").trim() || "auto"}'.`); });
  $("btnResetWidgetSizes").addEventListener("click", async () => { state.widgetSizes = {}; state.autoSortWidgets = true; setPressed($("btnAutoSortWidgets"), true); await persistLayoutPrefs(); renderSettingsWidgetsTab(); pollWidgets(); });

  // Voice (main chat mic icon beside Send)
  $("btnMic").addEventListener("click", () => runMicCapture($("btnMic"), sendMessage, (m) => addMessage("system-note", m)));

  const petMascot = () => {
    state.lastActivity = Date.now(); state.previewing = false;
    $("mascotCard").classList.add("wiggle"); setTimeout(() => $("mascotCard").classList.remove("wiggle"), 220);
    if (mascot.state === "sleep") setMascotState("idle", "Awake and ready!");
  };
  $("mascotCard").addEventListener("click", petMascot);
  if ($("heroMascotCanvas")) $("heroMascotCanvas").addEventListener("click", petMascot);

  // Drawers
  const syncCustomizeHeader = () => {
    const pName = ($("inpPersonaName") && $("inpPersonaName").value.trim()) || "Mochi";
    const tObj = state.themes.find((t) => t.id === $("selTheme").value);
    const mObj = state.mascots.find((m) => m.id === $("selMascot").value);
    if ($("customizePreviewName")) $("customizePreviewName").textContent = pName;
    if ($("customizePreviewSub")) {
      const parts = [];
      if (mObj) parts.push(mObj.name);
      if (tObj) parts.push(tObj.name);
      $("customizePreviewSub").textContent = parts.join(" · ") || "Companion";
    }
  };

  const renderCustomizePickers = () => {
    const mGrid = $("mascotPickerGrid");
    if (mGrid) {
      mGrid.innerHTML = "";
      const curM = $("selMascot").value;
      state.mascots.forEach((m) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "picker-tile";
        btn.dataset.mascotId = m.id;
        btn.setAttribute("aria-pressed", String(m.id === curM));
        const lbl = document.createElement("span");
        lbl.className = "picker-tile-label";
        lbl.textContent = m.builtin ? m.name : `${m.name} (custom)`;
        btn.appendChild(lbl);
        btn.addEventListener("click", () => {
          $("selMascot").value = m.id;
          $("selMascot").dispatchEvent(new Event("change"));
        });
        mGrid.appendChild(btn);
      });
    }

    const tGrid = $("themePickerGrid");
    if (tGrid) {
      tGrid.innerHTML = "";
      const curT = $("selTheme").value;
      state.themes.forEach((t) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "picker-tile";
        btn.dataset.themeId = t.id;
        btn.setAttribute("aria-pressed", String(t.id === curT));
        const sw = document.createElement("span");
        sw.className = "theme-swatches";
        [t.bg, t.panel, t.accent].forEach((c) => {
          const dot = document.createElement("span");
          dot.className = "theme-dot";
          dot.style.background = c || "transparent";
          sw.appendChild(dot);
        });
        const lbl = document.createElement("span");
        lbl.className = "picker-tile-label";
        lbl.textContent = t.name;
        btn.appendChild(sw);
        btn.appendChild(lbl);
        btn.addEventListener("click", () => {
          $("selTheme").value = t.id;
          $("selTheme").dispatchEvent(new Event("change"));
        });
        tGrid.appendChild(btn);
      });
    }

    const aGrid = $("accessoryPickerGrid");
    if (aGrid) {
      aGrid.innerHTML = "";
      const curA = $("selAccessory").value;
      state.accessories.forEach((a) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "mini-btn";
        btn.dataset.accId = a.id;
        btn.setAttribute("aria-pressed", String(a.id === curA));
        btn.textContent = a.name;
        btn.addEventListener("click", () => {
          $("selAccessory").value = a.id;
          $("selAccessory").dispatchEvent(new Event("change"));
        });
        aGrid.appendChild(btn);
      });
    }
    syncCustomizeHeader();
  };

  const renderVoiceSelect = () => {
    const sel = $("selVoice");
    if (!sel) return;
    const g = state.voiceGender === "male" ? "male" : "female";
    const list = Array.isArray(state.voicePresets) ? state.voicePresets : [];
    const curVal = state.voiceId || "auto";
    sel.innerHTML = "";
    sel.add(new Option(`Auto (${g === "male" ? "Male" : "Female"} tier default)`, "auto"));
    list.filter((v) => v.gender === g).forEach((v) => {
      const tag = v.installed ? "installed" : `~${v.disk_mb} MB download`;
      sel.add(new Option(`${v.name} — ${v.engine} [${tag}]`, v.id));
    });
    const hasCur = Array.from(sel.options).some((o) => o.value === curVal);
    sel.value = hasCur ? curVal : "auto";
    state.voiceId = sel.value;
    const chosen = list.find((v) => v.id === sel.value);
    const btnInst = $("btnInstallVoice");
    if (btnInst) {
      if (chosen && !chosen.installed) {
        btnInst.classList.remove("hidden");
        btnInst.textContent = `Download (~${chosen.disk_mb} MB)`;
      } else {
        btnInst.classList.add("hidden");
      }
    }
    if (typeof speech.setVoiceOptions === "function") {
      speech.setVoiceOptions({ voice: state.voiceId, gender: state.voiceGender, speed: state.voiceSpeed });
    }
  };

  const loadVoicePresets = async () => {
    try {
      const r = await fetch("/nadia/voice/voices");
      if (!r.ok) return;
      const d = await r.json();
      state.voicePresets = d.voices || [];
      renderVoiceSelect();
    } catch (_) {}
  };

  const openCustomize = () => {
    closeAllDrawers();
    renderCustomizePickers();
    loadVoicePresets();
    $("drawer").classList.remove("hidden");
    $("drawerBackdrop").classList.remove("hidden");
    mascot.render();
    if (typeof requestAnimationFrame === "function") {
      requestAnimationFrame(() => mascot.render());
    }
  };
  if ($("btnVoiceFemale")) $("btnVoiceFemale").addEventListener("click", () => {
    state.voiceGender = "female"; state.voiceId = "auto";
    setPressed($("btnVoiceFemale"), true); setPressed($("btnVoiceMale"), false);
    renderVoiceSelect();
  });
  if ($("btnVoiceMale")) $("btnVoiceMale").addEventListener("click", () => {
    state.voiceGender = "male"; state.voiceId = "auto";
    setPressed($("btnVoiceFemale"), false); setPressed($("btnVoiceMale"), true);
    renderVoiceSelect();
  });
  if ($("selVoice")) $("selVoice").addEventListener("change", () => {
    state.voiceId = $("selVoice").value;
    renderVoiceSelect();
  });
  if ($("rngVoiceSpeed")) $("rngVoiceSpeed").addEventListener("input", () => {
    state.voiceSpeed = Number($("rngVoiceSpeed").value) || 1.0;
    if ($("voiceSpeedVal")) $("voiceSpeedVal").textContent = `${state.voiceSpeed.toFixed(2)}×`;
    if (typeof speech.setVoiceOptions === "function") {
      speech.setVoiceOptions({ voice: state.voiceId, gender: state.voiceGender, speed: state.voiceSpeed });
    }
  });
  if ($("btnInstallVoice")) $("btnInstallVoice").addEventListener("click", async () => {
    const chosen = (state.voicePresets || []).find((v) => v.id === state.voiceId);
    if (!chosen) return;
    const st = $("voicePresetStatus");
    if (st) st.textContent = `Downloading ${chosen.name}...`;
    $("btnInstallVoice").disabled = true;
    try {
      const r = await fetch("/nadia/voice/install", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sidecar: chosen.tts_sidecar }),
      });
      if (st) st.textContent = r.ok ? `Installed ${chosen.name}!` : "Voice download failed.";
      await loadVoicePresets();
    } catch (err) {
      if (st) st.textContent = `Download error: ${err.message}`;
    } finally {
      $("btnInstallVoice").disabled = false;
    }
  });
  if ($("btnTestVoice")) $("btnTestVoice").addEventListener("click", () => {
    if (typeof speech.setVoiceOptions === "function") {
      speech.setVoiceOptions({ voice: state.voiceId, gender: state.voiceGender, speed: state.voiceSpeed });
    }
    speech.enqueue("Hello! I am ready to help.");
  });
  $("btnCustomize").addEventListener("click", openCustomize);
  $("btnCustomizeDock").addEventListener("click", openCustomize);
  $("btnCloseDrawer").addEventListener("click", closeAllDrawers);
  $("btnSettings").addEventListener("click", () => openSettings("models"));
  $("btnDockWidgets").addEventListener("click", () => openSettings("widgets"));
  $("btnCloseSettings").addEventListener("click", closeAllDrawers);
  $("btnChats").addEventListener("click", openChatsDrawer);
  $("btnCloseChats").addEventListener("click", closeAllDrawers);
  $("btnCloseTools").addEventListener("click", closeAllDrawers);
  $("btnCloseWidgetExpand").addEventListener("click", closeAllDrawers);
  $("drawerBackdrop").addEventListener("click", closeAllDrawers);
  $("btnNewTop").addEventListener("click", startNewConversation);
  $("btnNewChatRail").addEventListener("click", startNewConversation);
  $("btnNewInDrawer").addEventListener("click", () => { startNewConversation(); closeAllDrawers(); });
  if ($("btnClear")) $("btnClear").addEventListener("click", startNewConversation);
  $("btnArchive").addEventListener("click", archiveCurrentChat);
  $("btnRefreshAudit").addEventListener("click", loadAuditTab);

  $("settingsTabs").querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", () => switchSettingsTab(b.dataset.tab)));
  $("toolsFilterBar").querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", () => {
    state.toolsFilter = b.dataset.filter;
    $("toolsFilterBar").querySelectorAll(".seg-btn").forEach((x) => setPressed(x, x.dataset.filter === state.toolsFilter));
    renderToolsInto($("toolsModalList"), state.toolsFilter, state.toolsModalQuery, $("toolsModalCount"), false);
  }));
  $("btnUnloadAllModal").addEventListener("click", async () => { await fetch("/nadia/tools/unload", { method: "POST" }); renderToolsInto($("toolsModalList"), state.toolsFilter, state.toolsModalQuery, $("toolsModalCount"), true); pollWidgets(); });
  $("btnOpenAddTool").addEventListener("click", () => openSettings("tools"));

  // Custom tools & AI generator
  $("btnSaveCt").addEventListener("click", async () => {
    const payload = {
      name: ($("inpCtName").value || "").trim(), kind: $("selCtKind").value,
      description: ($("inpCtDesc").value || "").trim() || "Custom tool",
      params: ($("inpCtParams").value || "").split(",").map((x) => x.trim()).filter(Boolean),
      expression: $("selCtKind").value === "formula" ? ($("inpCtExpr").value || "").trim() : "",
      url_template: $("selCtKind").value === "http_get" ? ($("inpCtExpr").value || "").trim() : "",
      template: ($("inpCtTemplate").value || "").trim(),
      keywords: [($("inpCtName").value || "").trim().replace(/_/g, " ")].filter(Boolean),
    };
    const r = await fetch("/nadia/ui/tools/custom", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const d = await r.json();
    $("genToolStatus").textContent = r.ok ? `Saved custom tool '${d.tool.name}'!` : `Error: ${d.detail}`;
    if (r.ok) { renderToolsInto($("settingsToolsList"), state.settingsToolsFilter, state.settingsToolsQuery, $("settingsToolsCount"), true); pollWidgets(); }
  });
  $("btnGenTool").addEventListener("click", async () => {
    const idea = ($("inpToolIdea").value || "").trim(); if (!idea) return;
    $("genToolStatus").textContent = "Generating safe tool draft with local model…";
    try {
      const r = await fetch("/nadia/ui/tools/generate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ idea }) });
      const d = await r.json();
      if (!r.ok) { $("genToolStatus").textContent = `Draft failed: ${d.detail}`; return; }
      const t = d.tool;
      $("inpCtName").value = t.name || ""; $("selCtKind").value = t.kind || "formula"; $("inpCtDesc").value = t.description || "";
      $("inpCtParams").value = (t.params || []).join(", ");
      $("inpCtExpr").value = t.kind === "http_get" ? (t.url_template || "") : (t.expression || "");
      $("inpCtTemplate").value = t.template || "";
      $("genToolStatus").textContent = `Draft ready for '${t.name}' — review and click Save Custom Tool!`;
    } catch (err) { $("genToolStatus").textContent = `Error: ${err.message}`; }
  });

  $("selMascot").addEventListener("change", async () => {
    const id = $("selMascot").value; await loadPackAndApply(id);
    const meta = state.mascots.find((m) => m.id === id);
    if (meta) {
      if (meta.default_theme) { $("selTheme").value = meta.default_theme; applyTheme(meta.default_theme); }
      if (meta.persona_name) { $("inpPersonaName").value = meta.persona_name; setPersonaName(meta.persona_name); }
    }
    renderCustomizePickers();
  });
  $("selTheme").addEventListener("change", () => { applyTheme($("selTheme").value); renderCustomizePickers(); });
  $("selAccessory").addEventListener("change", () => { mascot.setAccessory($("selAccessory").value); renderCustomizePickers(); });
  $("inpPersonaName").addEventListener("input", syncCustomizeHeader);
  $("btnSavePrefs").addEventListener("click", savePrefs);

  $("btnAddCal").addEventListener("click", async () => {
    const name = ($("inpCalName").value || "").trim(); const provider = $("selCalProvider").value; const url = ($("inpCalUrl").value || "").trim();
    if (!name) return;
    const r = await fetch("/nadia/ui/calendars", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, provider, url }) });
    if (r.ok) { $("inpCalName").value = ""; $("inpCalUrl").value = ""; loadCalendarSources(); pollWidgets(); addMessage("system-note", `Connected calendar '${name}' (${provider}).`); }
  });
  $("btnCalGuide").addEventListener("click", () => { closeAllDrawers(); sendMessage("Can you help me connect to my Google Calendar?"); });

  // Connected Services ("Integrate Your Service" — Phase 7)
  state.connAllowLan = false;
  if ($("btnConnAllowLan")) {
    $("btnConnAllowLan").addEventListener("click", () => {
      state.connAllowLan = !state.connAllowLan;
      setPressed($("btnConnAllowLan"), state.connAllowLan);
    });
  }
  if ($("btnConnOpenApiToggle")) {
    $("btnConnOpenApiToggle").addEventListener("click", () => {
      $("connOpenApiBox").classList.toggle("hidden");
    });
  }
  if ($("btnConnDiscover")) {
    $("btnConnDiscover").addEventListener("click", async () => {
      const service = ($("inpConnService").value || "").trim();
      const base_url = ($("inpConnUrl").value || "").trim();
      const secret = ($("inpConnSecret").value || "").trim();
      if (!service) { $("connStatus").textContent = "Enter a service name or blueprint (e.g., sure)."; return; }
      $("connStatus").textContent = `Discovering endpoints for '${service}'…`;
      try {
        const r = await fetch("/nadia/ui/connectors/discover", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ service, base_url, allow_lan: state.connAllowLan, probe_live: true, save_draft: true }),
        });
        const d = await r.json();
        if (!r.ok) { $("connStatus").textContent = `Discovery failed: ${d.detail || r.status}`; return; }
        const cid = d.service_id || service.toLowerCase();
        if (secret) {
          await fetch(`/nadia/ui/connectors/${encodeURIComponent(cid)}/secret`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ secret_value: secret }),
          });
          $("inpConnSecret").value = "";
        }
        const authTxt = (d.auth_hint && d.auth_hint.header) ? ` · auth: ${d.auth_hint.header}` : "";
        const liveTxt = Array.isArray(d.live_probes) ? ` · ${d.live_probes.length} live probes` : "";
        $("connStatus").textContent = `Discovered ${d.endpoint_count || (d.endpoints || []).length} endpoints for '${cid}'${authTxt}${liveTxt}. Draft saved (disabled, read-only).`;
        await loadConnectors();
      } catch (err) {
        $("connStatus").textContent = `Error: ${err.message}`;
      }
    });
  }
  if ($("btnConnSave")) {
    $("btnConnSave").addEventListener("click", async () => {
      const service = ($("inpConnService").value || "").trim();
      const base_url = ($("inpConnUrl").value || "").trim();
      const secret_value = ($("inpConnSecret").value || "").trim();
      if (!service) { $("connStatus").textContent = "Enter a service name or blueprint."; return; }
      try {
        let r = await fetch("/nadia/ui/connectors", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ blueprint: service.toLowerCase(), base_url, allow_lan: state.connAllowLan, secret_value }),
        });
        if (!r.ok) {
          r = await fetch("/nadia/ui/connectors/discover", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ service, base_url, allow_lan: state.connAllowLan, probe_live: true, save_draft: true }),
          });
        }
        const d = await r.json();
        if (!r.ok) { $("connStatus").textContent = `Save failed: ${d.detail || r.status}`; return; }
        $("inpConnSecret").value = "";
        $("connStatus").textContent = `Saved '${service}' draft. Test connectivity and click Enable when ready.`;
        await loadConnectors();
      } catch (err) {
        $("connStatus").textContent = `Error: ${err.message}`;
      }
    });
  }
  if ($("btnConnImportOpenApi")) {
    $("btnConnImportOpenApi").addEventListener("click", async () => {
      const spec = ($("inpConnOpenApi").value || "").trim();
      const id = ($("inpConnService").value || "").trim();
      const base_url = ($("inpConnUrl").value || "").trim();
      if (!spec) { $("connStatus").textContent = "Paste an OpenAPI YAML or JSON spec first."; return; }
      try {
        const r = await fetch("/nadia/ui/connectors/import-openapi", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ spec, id, base_url, allow_lan: state.connAllowLan }),
        });
        const d = await r.json();
        if (!r.ok) { $("connStatus").textContent = `Import failed: ${d.detail || r.status}`; return; }
        $("connStatus").textContent = `Imported ${d.endpoints} endpoints into draft '${d.connector.id}'.`;
        $("connOpenApiBox").classList.add("hidden");
        await loadConnectors();
      } catch (err) {
        $("connStatus").textContent = `Error: ${err.message}`;
      }
    });
  }

  // --- Phase 5: Recipes Hub, Household Budget, LAN Scan & Cloud Providers ---
  const loadRecipes = async () => {
    const box = $("recipesViewList");
    if (!box) return;
    try {
      const data = await (await fetch("/nadia/ui/recipes")).json();
      box.innerHTML = "";
      const items = data.recipes || [];
      if (!items.length) { box.innerHTML = "<p class='hint'>No saved recipes yet.</p>"; return; }
      items.forEach((r) => {
        const card = document.createElement("div"); card.className = "connector-card";
        const top = document.createElement("div"); top.className = "connector-head";
        const t = document.createElement("div"); t.className = "connector-title";
        t.textContent = `${r.title} (${r.servings} serv${r.prep_time ? " · " + r.prep_time : ""})`;
        top.appendChild(t); card.appendChild(top);
        const desc = document.createElement("div"); desc.className = "connector-desc";
        desc.textContent = (r.ingredients || []).slice(0, 6).join(", ");
        card.appendChild(desc);
        const acts = document.createElement("div"); acts.className = "connector-actions";
        const mkB = (txt, cls, fn) => { const b = document.createElement("button"); b.type = "button"; b.className = `pill-btn ${cls}`; b.textContent = txt; b.addEventListener("click", fn); return b; };
        acts.appendChild(mkB("2× Scale", "", async () => {
          const s = await (await fetch(`/nadia/ui/recipes/${encodeURIComponent(r.id)}/scale`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ servings: Number(r.servings || 1) * 2 }) })).json();
          if (s.recipe) desc.textContent = `Scaled (${s.recipe.servings} serv): ${(s.recipe.ingredients || []).join(", ")}`;
        }));
        acts.appendChild(mkB("+ Shopping List", "primary-soft", async () => {
          await fetch(`/nadia/ui/recipes/${encodeURIComponent(r.id)}/to-shopping`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
          $("tasksViewStatus").textContent = `Added '${r.title}' ingredients to shopping list.`;
        }));
        acts.appendChild(mkB("Delete", "danger-outline", async () => {
          await fetch(`/nadia/ui/recipes/${encodeURIComponent(r.id)}`, { method: "DELETE" });
          loadRecipes();
        }));
        card.appendChild(acts); box.appendChild(card);
      });
    } catch (_) { box.innerHTML = "<p class='hint'>Could not load recipes.</p>"; }
  };

  const loadBudget = async () => {
    const box = $("budgetViewList"); const sumBox = $("budgetSummaryBox");
    if (!box || !sumBox) return;
    try {
      const data = await (await fetch("/nadia/ui/budget")).json();
      const s = data.summary || { total: 0, recurring_total: 0, currency: "EUR", by_category: {} };
      sumBox.innerHTML = `<div class='tool-row'><div class='tool-name'>${s.month || "Month"}: ${Number(s.total).toFixed(2)} ${s.currency}</div><div class='tool-desc'>Recurring: ${Number(s.recurring_total).toFixed(2)} ${s.currency} · ${s.count || 0} entries</div></div>`;
      Object.entries(s.by_category || {}).forEach(([k, v]) => {
        const row = document.createElement("div"); row.className = "tool-row";
        row.innerHTML = `<div class='tool-row-top'><span class='tool-name'></span><span class='mini-badge cold'></span></div>`;
        row.querySelector(".tool-name").textContent = k;
        row.querySelector(".mini-badge").textContent = `${Number(v).toFixed(2)} ${s.currency}`;
        sumBox.appendChild(row);
      });
      box.innerHTML = "";
      (data.expenses || []).slice().reverse().slice(0, 30).forEach((e) => {
        const row = document.createElement("div"); row.className = "tool-row";
        const top = document.createElement("div"); top.className = "tool-row-top";
        const nm = document.createElement("div"); nm.className = "tool-name";
        nm.textContent = `${Number(e.amount).toFixed(2)} ${e.currency} · ${e.category}`;
        top.appendChild(nm);
        const del = document.createElement("button"); del.type = "button"; del.className = "pill-btn danger-outline"; del.textContent = "Delete";
        del.addEventListener("click", async () => { await fetch(`/nadia/ui/budget/${encodeURIComponent(e.id)}`, { method: "DELETE" }); loadBudget(); });
        top.appendChild(del); row.appendChild(top);
        const d = document.createElement("div"); d.className = "tool-desc";
        d.textContent = `${e.date}${e.recurring ? " · recurring" : ""}${e.description ? " — " + e.description : ""}`;
        row.appendChild(d); box.appendChild(row);
      });
    } catch (_) { box.innerHTML = "<p class='hint'>Could not load budget.</p>"; }
  };

  const loadCloudProviders = async () => {
    const box = $("cloudProvidersList");
    if (!box) return;
    try {
      const data = await (await fetch("/nadia/ui/cloud-providers")).json();
      box.innerHTML = "";
      const items = data.providers || [];
      if (!items.length) { box.innerHTML = "<p class='hint'>Local-first only (no cloud API keys configured).</p>"; return; }
      items.forEach((p) => {
        const row = document.createElement("div"); row.className = "tool-row";
        const top = document.createElement("div"); top.className = "tool-row-top";
        const nm = document.createElement("div"); nm.className = "tool-name"; nm.textContent = `${p.id}${p.default_model ? " · " + p.default_model : ""}`;
        top.appendChild(nm);
        const rm = document.createElement("button"); rm.type = "button"; rm.className = "pill-btn danger-outline"; rm.textContent = "Remove";
        rm.addEventListener("click", async () => { await fetch(`/nadia/ui/cloud-providers/${encodeURIComponent(p.id)}`, { method: "DELETE" }); loadCloudProviders(); });
        top.appendChild(rm); row.appendChild(top);
        const desc = document.createElement("div"); desc.className = "tool-desc"; desc.textContent = `${p.base_url} · ${p.has_key ? "Key set" : "No key"}`;
        row.appendChild(desc); box.appendChild(row);
      });
    } catch (_) { box.innerHTML = "<p class='hint'>Could not load cloud providers.</p>"; }
  };

  $("statePreviewRow").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
    state.previewing = true;
    $("statePreviewRow").querySelectorAll("button").forEach((x) => setPressed(x, x === b));
    setMascotState(b.dataset.state, `Preview: ${b.dataset.state}`);
  }));

  if ($("householdSubTabs")) {
    $("householdSubTabs").querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", () => {
      const t = b.dataset.htab;
      $("householdSubTabs").querySelectorAll(".seg-btn").forEach((x) => setPressed(x, x.dataset.htab === t));
      $("paneHouseholdTasks").classList.toggle("hidden", t !== "tasks");
      $("paneHouseholdRecipes").classList.toggle("hidden", t !== "recipes");
      $("paneHouseholdBudget").classList.toggle("hidden", t !== "budget");
      if (t === "recipes") loadRecipes();
      if (t === "budget") loadBudget();
    }));
  }
  if ($("formAddRecipe")) {
    $("formAddRecipe").addEventListener("submit", async (e) => {
      e.preventDefault();
      await fetch("/nadia/ui/recipes", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: $("inpRecTitle").value.trim(), servings: Number($("inpRecServings").value) || 2,
          prep_time: $("inpRecPrep").value.trim(), ingredients: $("inpRecIng").value, instructions: $("inpRecInst").value,
        }),
      });
      $("inpRecTitle").value = ""; $("inpRecPrep").value = ""; $("inpRecIng").value = ""; $("inpRecInst").value = "";
      loadRecipes();
    });
  }
  state.expRecurring = false;
  if ($("btnExpRecurring")) $("btnExpRecurring").addEventListener("click", () => { state.expRecurring = !state.expRecurring; setPressed($("btnExpRecurring"), state.expRecurring); });
  if ($("formAddExpense")) {
    $("formAddExpense").addEventListener("submit", async (e) => {
      e.preventDefault();
      await fetch("/nadia/ui/budget", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          amount: Number($("inpExpAmount").value) || 0, category: $("inpExpCategory").value.trim() || "groceries",
          description: $("inpExpDesc").value.trim(), recurring: state.expRecurring,
        }),
      });
      $("inpExpAmount").value = ""; $("inpExpDesc").value = ""; loadBudget();
    });
  }
  if ($("btnImportReceipt") && $("inpReceiptFile")) {
    $("btnImportReceipt").addEventListener("click", () => $("inpReceiptFile").click());
    $("inpReceiptFile").addEventListener("change", async () => {
      const f = $("inpReceiptFile").files && $("inpReceiptFile").files[0];
      if (!f) return;
      $("tasksViewStatus").textContent = "Scanning receipt with OCR…";
      try {
        const r = await fetch("/nadia/ui/budget/receipt", {
          method: "POST",
          headers: { "Content-Type": f.type || "image/png" },
          body: await f.arrayBuffer(),
        });
        const d = await r.json();
        $("tasksViewStatus").textContent = d.status === "saved"
          ? `Imported ${d.expense.amount} ${d.expense.currency} from receipt.`
          : (d.detail || "No total amount detected in receipt.");
        if (d.status === "saved") loadBudget();
      } catch (err) {
        $("tasksViewStatus").textContent = `Receipt OCR failed: ${err.message}`;
      } finally {
        $("inpReceiptFile").value = "";
      }
    });
  }
  if ($("btnScanLan")) {
    $("btnScanLan").addEventListener("click", async () => {
      $("lanServicesList").innerHTML = "<p class='hint'>Scanning local subnet…</p>";
      try {
        const d = await (await fetch("/nadia/ui/discover-lan")).json();
        const box = $("lanServicesList"); box.innerHTML = "";
        if (!(d.services || []).length) { box.innerHTML = "<p class='hint'>No self-hosted services found in default range.</p>"; return; }
        d.services.forEach((s) => {
          const row = document.createElement("div"); row.className = "tool-row";
          const top = document.createElement("div"); top.className = "tool-row-top";
          const nm = document.createElement("div"); nm.className = "tool-name"; nm.textContent = `${s.label} (${s.base_url})`;
          const useBtn = document.createElement("button"); useBtn.type = "button"; useBtn.className = "pill-btn primary-soft"; useBtn.textContent = "Use";
          useBtn.addEventListener("click", () => {
            $("inpConnService").value = s.service_id; $("inpConnUrl").value = s.base_url;
            state.connAllowLan = true; setPressed($("btnConnAllowLan"), true);
          });
          top.appendChild(nm); top.appendChild(useBtn); row.appendChild(top); box.appendChild(row);
        });
      } catch (err) { $("lanServicesList").innerHTML = `<p class='hint'>Scan failed: ${err.message}</p>`; }
    });
  }
  if ($("btnSaveCloudProvider")) {
    $("btnSaveCloudProvider").addEventListener("click", async () => {
      const r = await fetch("/nadia/ui/cloud-providers", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: $("selCloudProvider").value, default_model: $("inpCloudModel").value.trim(),
          base_url: $("inpCloudBaseUrl").value.trim(), api_key: $("inpCloudKey").value.trim(),
        }),
      });
      const d = await r.json();
      $("inpCloudKey").value = "";
      $("cloudProviderStatus").textContent = r.ok ? `Saved ${d.provider.id} (${d.provider.has_key ? "key stored 0600" : "no key"}).` : `Error: ${d.detail}`;
      loadCloudProviders();
    });
  }

  init();
})();
