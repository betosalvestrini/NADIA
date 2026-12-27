---
name: nadia-custom-tools-and-widgets
description: Create safe custom tools (formula, http_get, text_template) or generate drafts with the local LLM, and add or configure N.A.D.I.A. dashboard widgets on the smart dense auto-sorting grid.
---

# N.A.D.I.A. Custom Tools & Smart Grid Widgets

Use this skill when adding lightweight user tools or configuring dashboard widgets in `v0.5.0+` without breaking the small-hardware footprint.

## 1. Custom Safe Tools (Zero Arbitrary `eval`/`exec`)
Three sandboxed tool kinds are supported (saved to `~/.nadia/custom_tools.json`, automatically COLD-loaded on keyword match):
- `formula` — Safe AST arithmetic expression (`expression`, e.g. `weight_kg / ((height_cm / 100) ** 2)`).
- `http_get` — SSRF-guarded HTTPS GET (`url_template` validated by `validate_public_url()`).
- `text_template` — Pure string interpolation using `{param}` placeholders.

### Create via UI
Open **Settings → Tools** → enter a description and click **Generate Draft** (uses the active local LLM), review fields, and click **Save Custom Tool**.

### Create via HTTP API
```powershell
$body = @{
  name = "bmi_calc"
  kind = "formula"
  description = "Compute BMI from weight_kg and height_cm"
  params = @("weight_kg", "height_cm")
  expression = "weight_kg / ((height_cm / 100) ** 2)"
  template = "BMI is {result}"
  keywords = @("bmi", "body mass")
} | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8080/nadia/ui/tools/custom" -Method Post -ContentType "application/json" -Body $body
```

### Generate Draft via Local LLM
```powershell
$body = @{ idea = "Celsius to Fahrenheit converter" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8080/nadia/ui/tools/generate" -Method Post -ContentType "application/json" -Body $body
```

## 2. Smart Dense Widget Grid (`src/nadia/ui/static/app.js`)
Widgets live inside `#widgetDock` using `grid-template-columns: repeat(2, minmax(0, 1fr))` and `grid-auto-flow: dense`.

### Widget Capability Rules (`WIDGET_CATALOG`)
Every widget declares explicit capabilities so compact cards never clip and rich widgets cannot be crushed into unreadable `1×` columns:
- **`1×` compact fixed (`minSpan: 1, maxSpan: 1, resizable: false`)**: `model_speed`, `ram`, `cpu`, `location`.
- **`2×` wide fixed (`minSpan: 2, maxSpan: 2, resizable: false`)**: `tools_status`.
- **`2×` wide resizable (`minSpan: 2, maxSpan: 2, resizable: true, minHeight: 92`)**:
  - `weather` (`>= 125px` reveals the 4-day pixel-art forecast strip)
  - `calendar_next` (`>= 130px` reveals up to 6 upcoming events)
  - `tasks` (`>= 110px` reveals inline pending checklist items)

### Reordering & Zero-Gap Auto-Sort
- **`Auto-Sort Grid` (`auto_sort_widgets: true` by default):** Groups `1×` cards together in pairs before `2×` cards and stretches any odd lone `1×` card to `span-2` so there are **zero blank half-rows**.
- **Manual reordering:** Drag any widget card directly inside `#widgetDock` OR use `↑` / `↓` buttons in **Settings → Widgets**. Manual reorder automatically turns `auto_sort_widgets` off and persists via `POST /nadia/ui/prefs`.

### Adding a New Widget
1. Add its data payload inside `GET /nadia/ui/widgets` (`src/nadia/server/routes_ui.py`).
2. Add its descriptor to `WIDGET_CATALOG` in `src/nadia/ui/static/app.js` with accurate `minSpan`, `maxSpan`, `resizable`, and `minHeight`.
3. Render its card inside `renderWidgets()` using `makeCard(wid, label, value, sub, extra)`.
4. Add unit assertions in `tests/test_companion_ui.py`.
