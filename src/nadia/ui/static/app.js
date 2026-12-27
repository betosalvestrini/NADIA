/**
 * N.A.D.I.A. Companion UI Controller (Phase 4.6+ Modernized)
 * - Highlighted pill toggle buttons (zero checkboxes) & segmented search control
 * - Persistent Conversations switcher
 * - Customizable live Dashboard Widgets under Mochi/Latte
 * - In-UI Calendar Integrations & Setup Guide shortcut
 */
(() => {
  const $ = (id) => document.getElementById(id);

  const mascot = new MascotCanvas($("mascotCanvas"));
  mascot.start();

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
    abortCtrl: null,
    lastActivity: Date.now(),
    previewing: false,
    busy: false,
    speakingAudio: false,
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

  const syncWidgetPicker = () => {
    $("widgetPicker").querySelectorAll(".pill-toggle").forEach((b) => {
      setPressed(b, state.widgets.includes(b.dataset.widget));
    });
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
    div.textContent = text;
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

  // --- Conversations persistence & switcher ---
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
        if (r.ok) {
          const c = await r.json();
          state.currentConvId = c.id;
        }
      } catch (_) { return; }
    }
    try {
      const r = await fetch(`/nadia/ui/conversations/${encodeURIComponent(state.currentConvId)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: state.messages }),
      });
      if (r.ok) {
        const updated = await r.json();
        setActiveConvTitle(updated.title);
      }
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
      if (!state.messages.length) {
        addMessage("system-note", "Empty conversation.");
      } else {
        state.messages.forEach((m) => addMessage(m.role, m.content));
      }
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
      const r = await fetch("/nadia/ui/conversations");
      const data = await r.json();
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
        del.title = "Delete conversation";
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

  // --- Customizable Dashboard Widgets ---
  const renderWidgets = (data) => {
    const dock = $("widgetDock");
    // Preserve hidden #telModel for sendMessage()
    const modelName = (data.model_speed && data.model_speed.model) || "local";
    dock.innerHTML = "";
    const hiddenModel = document.createElement("span");
    hiddenModel.id = "telModel";
    hiddenModel.className = "hidden";
    hiddenModel.textContent = modelName;
    dock.appendChild(hiddenModel);

    const makeCard = (label, value, sub, extra = {}) => {
      const card = document.createElement("div");
      card.className = "widget-card" + (extra.span2 ? " span-2" : "");
      const lbl = document.createElement("div");
      lbl.className = "widget-label";
      lbl.textContent = label;
      if (extra.actionEl) lbl.appendChild(extra.actionEl);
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
      dock.appendChild(card);
    };

    state.widgets.forEach((wid) => {
      if (wid === "model_speed" && data.model_speed) {
        const ms = data.model_speed;
        makeCard("Model", ms.model, ms.tok_s ? `${ms.tok_s} tok/s · ${ms.backend}` : ms.backend);
      } else if (wid === "ram" && data.ram) {
        const rm = data.ram;
        const sub = rm.backend_rss_gb != null ? `RSS ${rm.backend_rss_gb} GiB` : `${rm.percent}% used`;
        makeCard("RAM Free", `${rm.available_gb} GB`, sub, { barPct: rm.percent });
      } else if (wid === "cpu" && data.cpu) {
        makeCard("CPU", `${data.cpu.percent}%`, `${data.cpu.cores} physical cores`, { barPct: data.cpu.percent });
      } else if (wid === "weather" && data.weather) {
        const w = data.weather;
        if (!w.configured) {
          makeCard("Weather", "Set city", "Customize → City");
        } else {
          const temp = w.temp_c != null ? `${w.temp_c}°C` : "—";
          const rain = w.rain_prob != null ? ` · ${w.rain_prob}% rain` : "";
          makeCard("Weather", temp, `${w.condition || ""}${rain}`);
        }
      } else if (wid === "location" && data.location) {
        makeCard("Location", data.location.time, `${data.location.city} · ${data.location.date}`);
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
          cal.events.forEach((ev) => {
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
        makeCard(`Calendar (${cal.sources_count})`, null, null, { span2: true, bodyEl: wrap });
      } else if (wid === "tasks" && data.tasks) {
        const t = data.tasks;
        makeCard("Tasks", `${t.reminders} rem · ${t.checklists_pending} todo`, `${t.notes} note(s)`);
      } else if (wid === "tools_status" && data.tools_status) {
        const ts = data.tools_status;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "widget-mini-btn";
        btn.textContent = "Unload";
        btn.addEventListener("click", async () => {
          await fetch("/nadia/tools/unload", { method: "POST" });
          pollWidgets();
        });
        makeCard("Tools", `${ts.hot} HOT · ${ts.cold} COLD`, `${ts.cold_loaded} cold loaded`, { actionEl: btn });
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

  // --- Calendar Integrations in Customize Drawer ---
  const loadCalendarSources = async () => {
    const box = $("calSourcesList");
    try {
      const r = await fetch("/nadia/ui/calendars");
      const data = await r.json();
      box.innerHTML = "";
      (data.sources || []).forEach((s) => {
        const row = document.createElement("div");
        row.className = "cal-src-row";
        const info = document.createElement("span");
        info.textContent = `${s.name} (${s.provider})`;
        row.appendChild(info);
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
        const errText = await resp.text();
        textNode.nodeValue = `Error (${resp.status}): ${errText.slice(0, 240)}`;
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
          if (obj.nadia_state) {
            setMascotState(obj.nadia_state, obj.detail);
            continue;
          }
          if (obj.nadia_meta) {
            appendMeta(assistantEl, obj.nadia_meta);
            continue;
          }
          if (obj.nadia_tool_call) {
            appendMeta(assistantEl, { tool: { tool: obj.nadia_tool_call } });
            continue;
          }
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

  // --- Drawers ---
  const closeAllDrawers = () => {
    $("drawer").classList.add("hidden");
    $("chatsDrawer").classList.add("hidden");
    $("auditPanel").classList.add("hidden");
    $("drawerBackdrop").classList.add("hidden");
  };

  const toggleDrawer = (open) => {
    closeAllDrawers();
    if (open) {
      $("drawer").classList.remove("hidden");
      $("drawerBackdrop").classList.remove("hidden");
      loadCalendarSources();
    }
  };

  const openAudit = async () => {
    closeAllDrawers();
    $("drawerBackdrop").classList.remove("hidden");
    $("auditPanel").classList.remove("hidden");
    const body = $("auditBody");
    body.innerHTML = "<p class='hint'>Loading audit trail…</p>";
    try {
      const r = await fetch("/nadia/tools/audit?limit=30");
      const data = await r.json();
      body.innerHTML = "";
      if (!data.entries || !data.entries.length) {
        body.innerHTML = "<p class='hint'>No tool executions recorded yet.</p>";
        return;
      }
      data.entries.slice().reverse().forEach((e) => {
        const row = document.createElement("div");
        row.className = "audit-row";
        const cls = e.allowed && e.ok ? "ok" : "blocked";
        row.innerHTML = `<span class="${cls}">${e.allowed ? (e.ok ? "OK" : "ERR") : "BLOCKED"}</span> · <b>${e.tool}</b> (${e.tier}) · ${e.elapsed_ms} ms<div>${e.reason || ""}</div>`;
        body.appendChild(row);
      });
    } catch (_) {
      body.innerHTML = "<p class='hint'>Could not load audit log.</p>";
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
      toggleDrawer(false);
      pollWidgets(true);
    }
  };

  const init = async () => {
    const [thRes, mRes, pRes] = await Promise.all([
      fetch("/nadia/ui/themes"),
      fetch("/nadia/ui/mascots"),
      fetch("/nadia/ui/prefs"),
    ]);
    const thData = await thRes.json();
    const mData = await mRes.json();
    state.themes = thData.themes || [];
    state.accessories = thData.accessories || [];
    state.mascots = mData.mascots || [];
    state.prefs = await pRes.json();

    state.mascots.forEach((m) => {
      $("selMascot").add(new Option(m.builtin ? m.name : `${m.name} (custom)`, m.id));
    });
    state.themes.forEach((t) => $("selTheme").add(new Option(t.name, t.id)));
    state.accessories.forEach((a) => $("selAccessory").add(new Option(a.name, a.id)));

    const pr = state.prefs;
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
    $("inpWidgetCity").value = pr.widget_location || "";
    $("inpSleep").value = pr.sleep_after_s || 90;

    setPressed($("btnAutoSpeak"), state.autoSpeak);
    setPressed($("btnOptical"), state.opticalRecall);
    setPressed($("btnOcr"), state.opticalOcr);
    setSearchMode(pr.web_search_mode || "auto");
    syncWidgetPicker();

    applyTheme($("selTheme").value);
    mascot.setAccessory($("selAccessory").value);
    await loadPackAndApply($("selMascot").value);

    const qp = new URLSearchParams(window.location.search);
    if (qp.get("mascot")) {
      $("selMascot").value = qp.get("mascot");
      await loadPackAndApply(qp.get("mascot"));
    }
    if (qp.get("theme")) {
      $("selTheme").value = qp.get("theme");
      applyTheme(qp.get("theme"));
    }
    if (qp.get("acc")) {
      $("selAccessory").value = qp.get("acc");
      mascot.setAccessory(qp.get("acc"));
    }
    if (qp.get("persona")) $("personaTitle").textContent = qp.get("persona");
    if (qp.get("state")) {
      state.previewing = true;
      setMascotState(qp.get("state"), qp.get("detail") || undefined);
    }
    if (qp.get("drawer") === "1") toggleDrawer(true);

    addMessage("system-note", "Welcome! Talk, type below, switch saved Chats, or customize your widgets.");
    pollWidgets();
    setInterval(pollWidgets, 5000);
    if (qp.get("ask")) sendMessage(qp.get("ask"));
  };

  // Wire composer events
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
  $("btnStop").addEventListener("click", () => {
    if (state.abortCtrl) state.abortCtrl.abort();
    speech.stop();
  });

  // Highlighted pill toggles (no checkboxes!)
  $("btnAutoSpeak").addEventListener("click", () => {
    state.autoSpeak = !state.autoSpeak;
    setPressed($("btnAutoSpeak"), state.autoSpeak);
  });
  $("btnOptical").addEventListener("click", () => {
    state.opticalRecall = !state.opticalRecall;
    setPressed($("btnOptical"), state.opticalRecall);
  });
  $("btnOcr").addEventListener("click", () => {
    state.opticalOcr = !state.opticalOcr;
    setPressed($("btnOcr"), state.opticalOcr);
  });
  $("segSearch").querySelectorAll(".seg-btn").forEach((b) => {
    b.addEventListener("click", () => setSearchMode(b.dataset.mode));
  });
  $("widgetPicker").querySelectorAll(".pill-toggle").forEach((b) => {
    b.addEventListener("click", () => {
      const wid = b.dataset.widget;
      if (state.widgets.includes(wid)) state.widgets = state.widgets.filter((x) => x !== wid);
      else state.widgets.push(wid);
      syncWidgetPicker();
      pollWidgets();
    });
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
      const r = await fetch("/nadia/voice/transcribe-bytes", {
        method: "POST",
        headers: { "Content-Type": "audio/wav" },
        body: wav,
      });
      const data = await r.json();
      if (!r.ok) {
        addMessage("system-note", `STT unavailable: ${data.detail || r.status}`);
        setMascotState("idle");
        return;
      }
      if (!data.speech_detected || !data.text) {
        setMascotState("idle", "No speech detected (VAD gated).");
        return;
      }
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

  // Drawers & conversations
  $("btnCustomize").addEventListener("click", () => toggleDrawer(true));
  $("btnCloseDrawer").addEventListener("click", () => toggleDrawer(false));
  $("btnChats").addEventListener("click", openChatsDrawer);
  $("btnCloseChats").addEventListener("click", closeAllDrawers);
  $("btnAudit").addEventListener("click", openAudit);
  $("btnCloseAudit").addEventListener("click", closeAllDrawers);
  $("drawerBackdrop").addEventListener("click", closeAllDrawers);
  $("btnNewTop").addEventListener("click", startNewConversation);
  $("btnNewInDrawer").addEventListener("click", () => { startNewConversation(); closeAllDrawers(); });
  $("btnClear").addEventListener("click", startNewConversation);

  $("selMascot").addEventListener("change", async () => {
    const id = $("selMascot").value;
    await loadPackAndApply(id);
    const meta = state.mascots.find((m) => m.id === id);
    if (meta) {
      if (meta.default_theme) {
        $("selTheme").value = meta.default_theme;
        applyTheme(meta.default_theme);
      }
      if (meta.persona_name) {
        $("inpPersonaName").value = meta.persona_name;
        $("personaTitle").textContent = meta.persona_name;
      }
    }
  });
  $("selTheme").addEventListener("change", () => applyTheme($("selTheme").value));
  $("selAccessory").addEventListener("change", () => mascot.setAccessory($("selAccessory").value));
  $("btnSavePrefs").addEventListener("click", savePrefs);

  $("btnAddCal").addEventListener("click", async () => {
    const name = ($("inpCalName").value || "").trim();
    const provider = $("selCalProvider").value;
    const url = ($("inpCalUrl").value || "").trim();
    if (!name) return addMessage("system-note", "Enter a short calendar alias first.");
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
    toggleDrawer(false);
    sendMessage("Can you help me set up the Google Calendar connector?");
  });

  $("statePreviewRow").querySelectorAll("button").forEach((b) => {
    b.addEventListener("click", () => {
      state.previewing = true;
      setMascotState(b.dataset.state, `Preview: ${b.dataset.state}`);
    });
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
