/* Phase 19 Thin-Client Bridge (Web, Tauri v2 Desktop, Capacitor Android/iOS)
 * Zero bundlers, zero CDNs, strictly DOM-safe text rendering.
 */
(function () {
  "use strict";

  const HOST_STORAGE_KEY = "nadia_client_host_v1";
  const DEFAULT_CAPS = "ui=remote,stt=device,tts=device,ocr=device";

  function detectRuntime() {
    if (window.__TAURI_INTERNALS__ || window.__TAURI__) return "tauri";
    if (
      window.Capacitor &&
      typeof window.Capacitor.isNativePlatform === "function" &&
      window.Capacitor.isNativePlatform()
    ) {
      return "capacitor";
    }
    return "web";
  }

  function loadHostConfig() {
    try {
      const raw = window.localStorage.getItem(HOST_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") {
          return {
            mode: parsed.mode === "remote" ? "remote" : "local",
            baseUrl: String(parsed.baseUrl || "").replace(/\/+$/, ""),
            token: String(parsed.token || ""),
            deviceName: String(parsed.deviceName || ""),
            serveOnly: Boolean(parsed.serveOnly),
            deviceVoice: parsed.deviceVoice !== false,
          };
        }
      }
    } catch (_err) { /* ignore storage errors */ }
    return {
      mode: "local",
      baseUrl: "",
      token: "",
      deviceName: "",
      serveOnly: false,
      deviceVoice: true,
    };
  }

  function saveHostConfig(cfg) {
    const clean = {
      mode: cfg.mode === "remote" ? "remote" : "local",
      baseUrl: String(cfg.baseUrl || "").replace(/\/+$/, ""),
      token: String(cfg.token || ""),
      deviceName: String(cfg.deviceName || ""),
      serveOnly: Boolean(cfg.serveOnly),
      deviceVoice: cfg.deviceVoice !== false,
    };
    try {
      window.localStorage.setItem(HOST_STORAGE_KEY, JSON.stringify(clean));
    } catch (_err) { /* ignore */ }
    state.host = clean;
    renderHostStatus();
    return clean;
  }

  const state = {
    runtime: detectRuntime(),
    host: loadHostConfig(),
  };

  function isProxyablePath(pathStr) {
    return (
      pathStr.startsWith("/nadia/") ||
      pathStr.startsWith("/v1/") ||
      pathStr === "/health"
    );
  }

  // Transparently route relative API calls to a paired remote Serve-Only host.
  const nativeFetch = window.fetch.bind(window);
  window.fetch = function nadiaBridgeFetch(input, init) {
    const cfg = state.host;
    let urlStr = typeof input === "string" ? input : (input && input.url ? input.url : "");
    const shouldRewrite =
      cfg.mode === "remote" && cfg.baseUrl && urlStr.startsWith("/") && isProxyablePath(urlStr);

    if (!shouldRewrite && state.runtime === "web") {
      return nativeFetch(input, init);
    }

    const nextInit = Object.assign({}, init || {});
    const headers = new Headers(nextInit.headers || (input && input.headers ? input.headers : undefined));
    if (shouldRewrite) {
      urlStr = cfg.baseUrl + urlStr;
      if (cfg.token) {
        if (!headers.has("X-NADIA-Token")) headers.set("X-NADIA-Token", cfg.token);
        if (!headers.has("Authorization")) headers.set("Authorization", "Bearer " + cfg.token);
      }
      if (!headers.has("X-NADIA-Client-Caps")) headers.set("X-NADIA-Client-Caps", DEFAULT_CAPS);
    } else if (state.runtime !== "web" && urlStr.startsWith("/") && isProxyablePath(urlStr)) {
      if (!headers.has("X-NADIA-Client-Caps")) headers.set("X-NADIA-Client-Caps", DEFAULT_CAPS);
    }
    nextInit.headers = headers;
    return nativeFetch(shouldRewrite ? urlStr : input, nextInit);
  };

  function parsePairingInput(raw) {
    const txt = String(raw || "").trim();
    if (!txt) return null;
    if (txt.toLowerCase().startsWith("nadia://pair")) {
      try {
        const parsed = new URL(txt.replace(/^nadia:\/\/pair/i, "https://nadia.local/pair"));
        const base = String(parsed.searchParams.get("url") || "").replace(/\/+$/, "");
        if (!base) return null;
        return {
          baseUrl: base,
          token: String(parsed.searchParams.get("token") || ""),
          deviceName: String(parsed.searchParams.get("name") || ""),
          serveOnly: parsed.searchParams.get("serve_only") === "1" || parsed.searchParams.get("serve_only") === "true",
        };
      } catch (_err) {
        return null;
      }
    }
    if (/^https?:\/\//i.test(txt)) {
      return { baseUrl: txt.replace(/\/+$/, ""), token: "", deviceName: "", serveOnly: false };
    }
    return null;
  }

  async function pairFromUri(rawUri) {
    const target = parsePairingInput(rawUri);
    if (!target || !target.baseUrl) {
      throw new Error("Enter a valid nadia://pair?... URI or http(s):// host URL.");
    }
    const headers = { "X-NADIA-Client-Caps": DEFAULT_CAPS };
    if (target.token) {
      headers["X-NADIA-Token"] = target.token;
      headers["Authorization"] = "Bearer " + target.token;
    }
    const resp = await nativeFetch(target.baseUrl + "/nadia/pair/verify", {
      method: "POST",
      headers,
    });
    if (!resp.ok) {
      throw new Error("Pairing check failed (HTTP " + resp.status + ").");
    }
    const data = await resp.json();
    const node = data.node || {};
    return saveHostConfig({
      mode: "remote",
      baseUrl: target.baseUrl,
      token: target.token,
      deviceName: node.device_name || target.deviceName || target.baseUrl,
      serveOnly: Boolean(node.serve_only || target.serveOnly),
      deviceVoice: true,
    });
  }

  function useLocalHost() {
    return saveHostConfig({
      mode: "local",
      baseUrl: "",
      token: "",
      deviceName: "",
      serveOnly: false,
      deviceVoice: true,
    });
  }

  async function speakDevice(text) {
    const msg = String(text || "").trim();
    if (!msg) return false;
    const plugins = window.Capacitor && window.Capacitor.Plugins;
    if (plugins && plugins.TextToSpeech && typeof plugins.TextToSpeech.speak === "function") {
      await plugins.TextToSpeech.speak({ text: msg, lang: "en-US", rate: 1.0 });
      return true;
    }
    if (window.speechSynthesis && typeof SpeechSynthesisUtterance !== "undefined") {
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(new SpeechSynthesisUtterance(msg));
      return true;
    }
    return false;
  }

  async function listenDevice() {
    const plugins = window.Capacitor && window.Capacitor.Plugins;
    if (plugins && plugins.SpeechRecognition && typeof plugins.SpeechRecognition.start === "function") {
      const res = await plugins.SpeechRecognition.start({ language: "en-US", maxResults: 1, popup: false });
      return (res && res.matches && res.matches[0]) || "";
    }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return "";
    return new Promise((resolve) => {
      const rec = new SR();
      rec.lang = "en-US";
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      rec.onresult = (ev) => {
        const txt = ev.results && ev.results[0] && ev.results[0][0] ? ev.results[0][0].transcript : "";
        resolve(txt);
      };
      rec.onerror = () => resolve("");
      rec.onend = () => resolve("");
      rec.start();
    });
  }

  async function notifyNative(title, body) {
    if (
      state.runtime === "tauri" &&
      window.__TAURI__ &&
      window.__TAURI__.core &&
      typeof window.__TAURI__.core.invoke === "function"
    ) {
      try {
        await window.__TAURI__.core.invoke("send_native_notification", { title, body });
        return true;
      } catch (_err) { /* fall through */ }
    }
    const plugins = window.Capacitor && window.Capacitor.Plugins;
    if (plugins && plugins.LocalNotifications && typeof plugins.LocalNotifications.schedule === "function") {
      await plugins.LocalNotifications.schedule({
        notifications: [{ title, body, id: Math.floor(Date.now() % 100000) }],
      });
      return true;
    }
    if (typeof Notification !== "undefined" && Notification.permission === "granted") {
      new Notification(title, { body });
      return true;
    }
    return false;
  }

  function renderHostStatus() {
    const badge = document.getElementById("hostConnectionBadge");
    const status = document.getElementById("hostConnectionStatus");
    const cfg = state.host;
    if (badge) {
      if (cfg.mode === "remote" && cfg.baseUrl) {
        badge.textContent = cfg.serveOnly ? "Remote Serve-Only" : "Remote";
        badge.classList.remove("cold");
        badge.classList.add("ok");
      } else {
        badge.textContent = state.runtime === "web" ? "Local" : state.runtime.toUpperCase() + " Local";
        badge.classList.remove("cold");
        badge.classList.add("ok");
      }
    }
    if (status) {
      status.textContent =
        cfg.mode === "remote" && cfg.baseUrl
          ? "Connected to " + (cfg.deviceName || cfg.baseUrl) + " (" + cfg.baseUrl + ")."
          : "Using local N.A.D.I.A. gateway on this device.";
    }
  }

  function bindHostCard() {
    renderHostStatus();
    const btnConn = document.getElementById("btnPairHostConnect");
    const btnLocal = document.getElementById("btnPairHostLocal");
    const inp = document.getElementById("inpPairUri");
    const status = document.getElementById("hostConnectionStatus");

    if (btnConn && inp) {
      btnConn.addEventListener("click", async () => {
        try {
          if (status) status.textContent = "Verifying host…";
          await pairFromUri(inp.value);
          inp.value = "";
        } catch (err) {
          if (status) status.textContent = String(err && err.message ? err.message : err);
        }
      });
    }
    if (btnLocal) {
      btnLocal.addEventListener("click", () => {
        useLocalHost();
      });
    }

    const qp = new URLSearchParams(window.location.search);
    if (qp.get("quickmochi") === "1") {
      document.body.classList.add("quick-mochi-window");
      const pop = document.getElementById("floatingChatPop");
      if (pop) pop.classList.remove("hidden");
    }
  }

  window.NadiaClientBridge = {
    detectRuntime,
    loadHostConfig,
    saveHostConfig,
    parsePairingInput,
    pairFromUri,
    useLocalHost,
    speakDevice,
    listenDevice,
    notifyNative,
    getState: () => Object.assign({}, state),
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindHostCard);
  } else {
    bindHostCard();
  }
})();
