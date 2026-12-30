/* N.A.D.I.A. A2UI v1 Safe Declarative Renderer (zero innerHTML, zero eval, zero CDN) */
(function () {
  "use strict";

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function renderSurface(surface, onAction) {
    if (!surface || !Array.isArray(surface.components) || !surface.root_id) {
      return null;
    }
    const map = Object.create(null);
    for (const c of surface.components) {
      if (c && c.id) map[c.id] = c;
    }
    const inputs = Object.create(null);

    const wrap = el("div", "a2ui-surface");
    wrap.dataset.surfaceId = surface.surface_id || "";
    if (surface.title) {
      wrap.appendChild(el("div", "a2ui-title", surface.title));
    }

    function buildNode(id, depth) {
      if (depth > 8 || !map[id]) return null;
      const comp = map[id];
      const props = comp.props || {};
      const children = Array.isArray(comp.children) ? comp.children : [];

      if (comp.type === "card") {
        const card = el("div", "a2ui-card" + (props.tone === "accent" ? " a2ui-accent" : ""));
        for (const cid of children) {
          const ch = buildNode(cid, depth + 1);
          if (ch) card.appendChild(ch);
        }
        return card;
      }
      if (comp.type === "column") {
        const col = el("div", "a2ui-col");
        for (const cid of children) {
          const ch = buildNode(cid, depth + 1);
          if (ch) col.appendChild(ch);
        }
        return col;
      }
      if (comp.type === "row") {
        const row = el("div", "a2ui-row" + (props.justify === "between" ? " a2ui-between" : ""));
        for (const cid of children) {
          const ch = buildNode(cid, depth + 1);
          if (ch) row.appendChild(ch);
        }
        return row;
      }
      if (comp.type === "text") {
        const cls = props.variant === "muted" ? "a2ui-text a2ui-muted" : "a2ui-text";
        return el("div", cls, props.text || "");
      }
      if (comp.type === "badge") {
        return el("span", "a2ui-badge", props.label || "");
      }
      if (comp.type === "divider") {
        return el("hr", "a2ui-divider");
      }
      if (comp.type === "key_value") {
        const kv = el("div", "a2ui-kv");
        kv.appendChild(el("span", "a2ui-muted", props.key || ""));
        kv.appendChild(el("strong", "", props.value || ""));
        return kv;
      }
      if (comp.type === "progress") {
        const pct = Math.max(0, Math.min(100, Number(props.percent || 0)));
        const bar = el("div", "a2ui-progress");
        const fill = el("div", "a2ui-progress-fill");
        fill.style.width = pct + "%";
        bar.appendChild(fill);
        return bar;
      }
      if (comp.type === "text_input") {
        const inp = el("input", "a2ui-input");
        inp.type = "text";
        inp.placeholder = String(props.placeholder || "");
        inp.value = String(props.value || "");
        const key = String(props.name || comp.id);
        inputs[key] = inp.value;
        inp.addEventListener("input", function () {
          inputs[key] = inp.value;
        });
        return inp;
      }
      if (comp.type === "choice_group") {
        const grp = el("div", "a2ui-choices");
        const key = String(props.name || "answer");
        const multi = Boolean(props.multi);
        const selected = new Set();
        const opts = Array.isArray(props.options) ? props.options : [];
        for (const opt of opts) {
          const val = String(opt.value !== undefined ? opt.value : opt.label || "");
          const btn = el("button", "a2ui-choice-chip", opt.label || val);
          btn.type = "button";
          btn.addEventListener("click", function () {
            if (!multi) {
              selected.clear();
              for (const b of grp.querySelectorAll(".a2ui-choice-chip")) {
                b.classList.remove("selected");
              }
            }
            if (selected.has(val)) {
              selected.delete(val);
              btn.classList.remove("selected");
            } else {
              selected.add(val);
              btn.classList.add("selected");
            }
            inputs[key] = multi ? Array.from(selected) : (Array.from(selected)[0] || "");
          });
          grp.appendChild(btn);
        }
        return grp;
      }
      if (comp.type === "toggle") {
        const btn = el("button", "a2ui-btn " + (props.checked ? "a2ui-primary" : "a2ui-subtle"));
        btn.type = "button";
        btn.textContent = props.checked ? (props.label || "On") + " ✓" : "Off";
        btn.addEventListener("click", function () {
          if (comp.action && typeof onAction === "function") {
            onAction(surface, comp.action, inputs, wrap);
          }
        });
        return btn;
      }
      if (comp.type === "button") {
        const v = props.variant === "primary" ? "a2ui-primary" : (props.variant === "ghost" ? "a2ui-ghost" : "a2ui-subtle");
        const btn = el("button", "a2ui-btn " + v, props.label || "OK");
        btn.type = "button";
        btn.addEventListener("click", function () {
          if (comp.action && typeof onAction === "function") {
            onAction(surface, comp.action, inputs, wrap);
          }
        });
        return btn;
      }
      return null;
    }

    const root = buildNode(surface.root_id, 0);
    if (root) wrap.appendChild(root);
    return wrap;
  }

  async function dispatchAction(surface, action, inputs, containerEl, hooks) {
    const res = await fetch("/nadia/ui/a2ui/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        surface_id: surface.surface_id || "",
        action_name: action.name || "",
        payload: action.payload || {},
        inputs: inputs || {},
      }),
    });
    const data = await res.json();
    if (data.open_tab && hooks && typeof hooks.openTab === "function") {
      hooks.openTab(data.open_tab);
    }
    if (data.open_qr && hooks && typeof hooks.openQr === "function") {
      hooks.openQr();
    }
    if (data.send_prompt && hooks && typeof hooks.sendPrompt === "function") {
      hooks.sendPrompt(data.send_prompt);
    }
    if (data.surface && containerEl && containerEl.parentNode) {
      const next = renderSurface(data.surface, function (s, a, inp, elRef) {
        dispatchAction(s, a, inp, elRef, hooks);
      });
      if (next) containerEl.replaceWith(next);
    } else if (data.message && containerEl) {
      containerEl.textContent = "";
      containerEl.appendChild(el("div", "a2ui-done", data.message));
    }
    if (hooks && typeof hooks.onUpdated === "function") {
      hooks.onUpdated(data);
    }
    return data;
  }

  window.NadiaA2UI = { renderSurface: renderSurface, dispatchAction: dispatchAction };
})();
