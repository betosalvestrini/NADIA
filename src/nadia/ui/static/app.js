/**
 * N.A.D.I.A. Phase 4.5 Interactive Companion UI controller.
 * Zero frameworks, zero external CDNs.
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
    abortCtrl: null,
    lastActivity: Date.now(),
    previewing: false,
    busy: false,
    speakingAudio: false,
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
      const pack = await r.json();
      mascot.setPack(pack);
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
    const autoSpeak = $("chkAutoSpeak").checked;
    const ctrl = new AbortController();
    state.abortCtrl = ctrl;

    try {
      const resp = await fetch("/v1/chat/completions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: ctrl.signal,
        body: JSON.stringify({
          model: $("telModel").textContent || "local",
          messages: apiMessages,
          stream: true,
          web_search: $("selSearch").value,
          assistant_tools: true,
          use_default_prompt: !addon,
          optical_recall: $("chkOptical").checked,
          optical_ocr: $("chkOcr").checked,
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
      if (full) state.messages.push({ role: "assistant", content: full });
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

  const pollTelemetry = async () => {
    if (document.hidden) return;
    try {
      const r = await fetch("/nadia/telemetry");
      if (!r.ok) return;
      const t = await r.json();
      $("telModel").textContent = t.active_model || "catalog";
      $("telRam").textContent = `${t.system_available_ram_gb ?? "?"} GB`;
      $("telRss").textContent = t.backend_rss_gb != null ? `${t.backend_rss_gb} GiB` : "—";
      $("telSpeed").textContent = t.last_tok_s ? `${t.last_tok_s} tok/s` : "—";
      $("healthDot").className = t.swap_pressure_warning ? "dot warn" : "dot ok";
      const idleSec = (Date.now() - state.lastActivity) / 1000;
      const limit = Number($("inpSleep").value) || 90;
      if (!state.busy && !mic.recording && !state.speakingAudio && !state.previewing) {
        if (t.swap_pressure_warning || idleSec > limit) setMascotState("sleep");
      }
    } catch (_) {
      $("healthDot").className = "dot";
    }
  };

  const toggleDrawer = (open) => {
    $("drawer").classList.toggle("hidden", !open);
    $("drawerBackdrop").classList.toggle("hidden", !open);
    $("auditPanel").classList.add("hidden");
  };

  const openAudit = async () => {
    $("drawer").classList.add("hidden");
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
      auto_speak: $("chkAutoSpeak").checked,
      web_search_mode: $("selSearch").value,
      optical_recall: $("chkOptical").checked,
      optical_ocr: $("chkOcr").checked,
      sleep_after_s: Number($("inpSleep").value) || 90,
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
      const opt = new Option(m.builtin ? m.name : `${m.name} (custom)`, m.id);
      $("selMascot").add(opt);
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
    $("chkAutoSpeak").checked = Boolean(pr.auto_speak);
    $("selSearch").value = pr.web_search_mode || "auto";
    $("chkOptical").checked = Boolean(pr.optical_recall);
    $("chkOcr").checked = Boolean(pr.optical_ocr);
    $("inpSleep").value = pr.sleep_after_s || 90;

    applyTheme($("selTheme").value);
    mascot.setAccessory($("selAccessory").value);
    await loadPackAndApply($("selMascot").value);

    // Optional URL query params for shareable presets / screenshots (does not overwrite prefs).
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

    addMessage("system-note", "Welcome! Click Talk to speak, type below, or customize your mascot.");
    pollTelemetry();
    setInterval(pollTelemetry, 4000);
    if (qp.get("ask")) sendMessage(qp.get("ask"));
  };

  // Wire UI events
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
  $("btnMic").addEventListener("click", async () => {
    state.lastActivity = Date.now();
    if (!mic.recording) {
      speech.stop();
      try {
        await mic.start();
        $("btnMic").classList.add("recording");
        $("btnMic").textContent = "⏹ Stop";
        setMascotState("listening");
      } catch (err) {
        addMessage("system-note", `Microphone error: ${err.message}`);
      }
      return;
    }
    $("btnMic").classList.remove("recording");
    $("btnMic").textContent = "🎤 Talk";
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

  $("btnCustomize").addEventListener("click", () => toggleDrawer(true));
  $("btnCloseDrawer").addEventListener("click", () => toggleDrawer(false));
  $("btnAudit").addEventListener("click", openAudit);
  $("btnCloseAudit").addEventListener("click", () => {
    $("auditPanel").classList.add("hidden");
    $("drawerBackdrop").classList.add("hidden");
  });
  $("drawerBackdrop").addEventListener("click", () => {
    toggleDrawer(false);
    $("auditPanel").classList.add("hidden");
  });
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

  $("statePreviewRow").querySelectorAll("button").forEach((b) => {
    b.addEventListener("click", () => {
      state.previewing = true;
      setMascotState(b.dataset.state, `Preview: ${b.dataset.state}`);
    });
  });

  $("btnClear").addEventListener("click", () => {
    state.messages = [];
    speech.stop();
    $("chatLog").innerHTML = "";
    addMessage("system-note", "Started a new conversation.");
    setMascotState("idle");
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
          tags: ["companion", "chat"],
          summary: state.messages.slice(-2).map((m) => m.content).join(" ").slice(0, 120),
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
