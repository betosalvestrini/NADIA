/**
 * Crisp pixelated HTML5 Canvas mascot renderer supporting BOTH:
 *   - sprite_mode === "pixel_grid" (2D char matrices + accessory overlays + mouth sync)
 *   - sprite_mode === "sprite_sheet" (PNG/WebP/GIF row/frame sheets)
 */
class MascotCanvas {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.pack = null;
    this.sheetImg = null;
    this.state = "idle";
    this.accessory = "none";
    this.audioLevel = 0;
    this._frameIdx = 0;
    this._timerId = null;
    this._running = false;
    this.mirrors = [];
    this._tick = this._tick.bind(this);
    this._onVisibility = this._onVisibility.bind(this);
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", this._onVisibility);
    }
  }

  addMirror(mirrorCanvas) {
    if (mirrorCanvas && !this.mirrors.includes(mirrorCanvas)) {
      this.mirrors.push(mirrorCanvas);
    }
  }

  _onVisibility() {
    if (document.hidden) {
      if (this._timerId !== null) {
        clearTimeout(this._timerId);
        this._timerId = null;
      }
    } else if (this._running && this._timerId === null) {
      this.render();
      this._scheduleNext();
    }
  }

  _scheduleNext() {
    if (!this._running || (typeof document !== "undefined" && document.hidden)) return;
    const isLipSync = this.state === "speaking" && this.audioLevel > 0.04;
    const delayMs = isLipSync
      ? 80
      : Math.max(50, Math.round(1000 / Math.max(0.5, this._currentFps())));
    this._timerId = setTimeout(this._tick, delayMs);
  }

  start() {
    if (!this._running) {
      this._running = true;
      this.render();
      this._scheduleNext();
    }
  }

  stop() {
    this._running = false;
    if (this._timerId !== null) {
      clearTimeout(this._timerId);
      this._timerId = null;
    }
  }

  setPack(pack) {
    this.pack = pack;
    this.sheetImg = null;
    this._frameIdx = 0;
    if (pack && pack.sprite_mode === "sprite_sheet" && pack.sprite_sheet) {
      const img = new Image();
      img.onload = () => {
        this.sheetImg = img;
        this.render();
      };
      img.src = `/nadia/ui/mascots/${encodeURIComponent(pack.id)}/asset/${encodeURIComponent(pack.sprite_sheet.image)}`;
    }
    this.render();
  }

  setState(nextState) {
    if (this.state !== nextState) {
      this.state = nextState;
      this._frameIdx = 0;
      this._lastTick = 0;
      this.render();
    }
  }

  setAccessory(acc) {
    this.accessory = acc || "none";
    this.render();
  }

  setAudioLevel(level) {
    this.audioLevel = Math.max(0, Math.min(1, level || 0));
  }

  _currentFps() {
    if (!this.pack) return 3;
    if (this.pack.sprite_mode === "pixel_grid" && this.pack.pixel_grid) {
      return (this.pack.pixel_grid.fps && this.pack.pixel_grid.fps[this.state]) || 3;
    }
    if (this.pack.sprite_mode === "sprite_sheet" && this.pack.sprite_sheet) {
      const st = this.pack.sprite_sheet.states[this.state];
      return (st && st.fps) || 4;
    }
    return 3;
  }

  _tick() {
    this._timerId = null;
    if (!this._running || (typeof document !== "undefined" && document.hidden)) return;
    this._frameIdx += 1;
    this.render();
    this._scheduleNext();
  }

  _isCanvasVisible(el) {
    if (!el) return false;
    if (el.offsetParent !== null) return true;
    if (typeof el.getBoundingClientRect === "function") {
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    }
    return false;
  }

  render() {
    if (typeof document !== "undefined" && document.hidden) return;
    const { ctx, canvas, pack } = this;
    const mainVisible = this._isCanvasVisible(canvas);
    const visibleMirrors = this.mirrors.filter((m) => this._isCanvasVisible(m));
    if (!mainVisible && !visibleMirrors.length) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.imageSmoothingEnabled = false;
    if (!pack) return;

    if (pack.sprite_mode === "pixel_grid" && pack.pixel_grid) {
      this._renderPixelGrid(pack.pixel_grid);
    } else if (pack.sprite_mode === "sprite_sheet" && pack.sprite_sheet) {
      this._renderSpriteSheet(pack.sprite_sheet);
    }

    if (visibleMirrors.length) {
      for (const m of visibleMirrors) {
        const mctx = m.getContext("2d");
        if (!mctx) continue;
        mctx.clearRect(0, 0, m.width, m.height);
        mctx.imageSmoothingEnabled = false;
        mctx.drawImage(canvas, 0, 0, m.width, m.height);
      }
    }
  }

  _renderPixelGrid(grid) {
    const { ctx, canvas } = this;
    const frames = grid.frames[this.state] || grid.frames.idle || [];
    if (!frames.length) return;

    // During speaking, bias mouth animation with live TTS audio RMS level.
    let idx = this._frameIdx % frames.length;
    if (this.state === "speaking" && this.audioLevel > 0.04 && frames.length >= 3) {
      idx = this.audioLevel > 0.28 ? 2 : this.audioLevel > 0.12 ? 1 : 0;
    }
    const frame = frames[idx];
    const pxW = canvas.width / grid.width;
    const pxH = canvas.height / grid.height;

    for (let y = 0; y < grid.height; y++) {
      const row = frame[y];
      for (let x = 0; x < grid.width; x++) {
        const ch = row[x];
        const col = grid.palette[ch];
        if (!col || col === "transparent") continue;
        ctx.fillStyle = col;
        ctx.fillRect(Math.floor(x * pxW), Math.floor(y * pxH), Math.ceil(pxW), Math.ceil(pxH));
      }
    }

    const stateOff = (grid.frame_offsets && grid.frame_offsets[this.state]) || [];
    const off = stateOff[idx] || [0, 0];
    this._drawAccessoryOverlay(grid, pxW, pxH, off[0] || 0, off[1] || 0);
  }

  _drawPixel(pxW, pxH, x, y, color) {
    this.ctx.fillStyle = color;
    this.ctx.fillRect(Math.floor(x * pxW), Math.floor(y * pxH), Math.ceil(pxW), Math.ceil(pxH));
  }

  _drawAccessoryOverlay(grid, pxW, pxH, dx = 0, dy = 0) {
    if (!this.accessory || this.accessory === "none") return;
    if (grid.accessory_overlays && grid.accessory_overlays[this.accessory]) {
      const overlay = grid.accessory_overlays[this.accessory];
      const pal = grid.accessory_palette || grid.palette || {};
      for (let y = 0; y < grid.height; y++) {
        const row = overlay[y];
        if (!row) continue;
        for (let x = 0; x < grid.width; x++) {
          const ch = row[x];
          if (!ch || ch === ".") continue;
          const col = pal[ch] || grid.palette[ch];
          if (!col || col === "transparent") continue;
          const tx = x + dx;
          const ty = y + dy;
          if (tx >= 0 && tx < grid.width && ty >= 0 && ty < grid.height) {
            this._drawPixel(pxW, pxH, tx, ty, col);
          }
        }
      }
      return;
    }
    const anchors = grid.accessory_anchor || {};
    const headRaw = anchors.head || [13, 6];
    const eyesRaw = anchors.eyes || [9, 11];
    const neckRaw = anchors.neck || [13, 18];
    const head = [headRaw[0] + dx, headRaw[1] + dy];
    const eyes = [eyesRaw[0] + dx, eyesRaw[1] + dy];
    const neck = [neckRaw[0] + dx, neckRaw[1] + dy];
    const isLarge = grid.width >= 24;

    if (this.accessory === "visor") {
      // Iconic glowing cyan Cyber Visor straight from NADIA/assets/logo.jpg!
      const x0 = (isLarge ? 7 : 3) + dx;
      const x1 = (isLarge ? 20 : 14) + dx;
      const y = eyes[1];
      this._drawPixel(pxW, pxH, x0 - 1, y, "#0c4a6e");
      this._drawPixel(pxW, pxH, x1 + 1, y, "#0c4a6e");
      for (let x = x0; x <= x1; x++) {
        this._drawPixel(pxW, pxH, x, y - 1, "#0b5e7a");
        this._drawPixel(pxW, pxH, x, y, "#22e6ff");
        this._drawPixel(pxW, pxH, x, y + 1, "#0ea5c6");
      }
      for (let x = x0 + 2; x <= x1 - 2; x++) {
        this._drawPixel(pxW, pxH, x, y, "#a5f9ff");
      }
    } else if (this.accessory === "scarf") {
      const span = isLarge ? 5 : 4;
      for (let x = neck[0] - span; x <= neck[0] + span + 1; x++) {
        this._drawPixel(pxW, pxH, x, neck[1], "#e63946");
      }
      this._drawPixel(pxW, pxH, neck[0] + 2, neck[1] + 1, "#e63946");
      this._drawPixel(pxW, pxH, neck[0] + 3, neck[1] + 1, "#e63946");
      this._drawPixel(pxW, pxH, neck[0] + 2, neck[1] + 2, "#b5172e");
      this._drawPixel(pxW, pxH, neck[0] + 3, neck[1] + 2, "#b5172e");
    } else if (this.accessory === "bandana") {
      const span = isLarge ? 5 : 4;
      for (let x = neck[0] - span; x <= neck[0] + span + 1; x++) {
        this._drawPixel(pxW, pxH, x, neck[1], "#0ea5e9");
      }
      for (let x = neck[0] - 1; x <= neck[0] + 2; x++) {
        this._drawPixel(pxW, pxH, x, neck[1] + 1, "#38bdf8");
      }
      this._drawPixel(pxW, pxH, neck[0], neck[1] + 2, "#7dd3fc");
      this._drawPixel(pxW, pxH, neck[0] + 1, neck[1] + 2, "#7dd3fc");
    } else if (this.accessory === "glasses") {
      const y = eyes[1];
      const lx = eyes[0];
      const rx = (isLarge ? 17 : eyes[0] + 7 - dx) + dx;
      for (let dx = -1; dx <= 2; dx++) {
        this._drawPixel(pxW, pxH, lx + dx, y - 1, "#1e293b");
        this._drawPixel(pxW, pxH, lx + dx, y + 2, "#1e293b");
        this._drawPixel(pxW, pxH, rx + dx, y - 1, "#1e293b");
        this._drawPixel(pxW, pxH, rx + dx, y + 2, "#1e293b");
      }
      this._drawPixel(pxW, pxH, lx - 1, y, "#1e293b");
      this._drawPixel(pxW, pxH, lx - 1, y + 1, "#1e293b");
      this._drawPixel(pxW, pxH, rx + 2, y, "#1e293b");
      this._drawPixel(pxW, pxH, rx + 2, y + 1, "#1e293b");
      for (let x = lx + 2; x <= rx - 1; x++) {
        this._drawPixel(pxW, pxH, x, y, "#1e293b");
      }
    } else if (this.accessory === "headphones") {
      const yTop = head[1] - 1;
      const xL = (isLarge ? 6 : 2) + dx;
      const xR = (isLarge ? 21 : 15) + dx;
      for (let x = xL; x <= xR; x++) this._drawPixel(pxW, pxH, x, yTop, "#334155");
      for (let y = yTop + 1; y <= (isLarge ? 13 : 10) + dy; y++) {
        this._drawPixel(pxW, pxH, xL - 1, y, "#38bdf8");
        this._drawPixel(pxW, pxH, xR + 1, y, "#38bdf8");
      }
      if (isLarge) {
        this._drawPixel(pxW, pxH, xL, 11 + dy, "#0ea5e9");
        this._drawPixel(pxW, pxH, xL, 12 + dy, "#0ea5e9");
        this._drawPixel(pxW, pxH, xR, 11 + dy, "#0ea5e9");
        this._drawPixel(pxW, pxH, xR, 12 + dy, "#0ea5e9");
      }
    } else if (this.accessory === "crown") {
      const y = head[1] - 1;
      const cx = head[0];
      for (let x = cx - 2; x <= cx + 3; x++) this._drawPixel(pxW, pxH, x, y, "#ffd166");
      this._drawPixel(pxW, pxH, cx - 2, y - 1, "#ffd166");
      this._drawPixel(pxW, pxH, cx - 2, y - 2, "#ffd166");
      this._drawPixel(pxW, pxH, cx, y - 1, "#ffd166");
      this._drawPixel(pxW, pxH, cx + 1, y - 1, "#ffd166");
      this._drawPixel(pxW, pxH, cx, y - 2, "#ffd166");
      this._drawPixel(pxW, pxH, cx + 1, y - 2, "#ffd166");
      this._drawPixel(pxW, pxH, cx + 3, y - 1, "#ffd166");
      this._drawPixel(pxW, pxH, cx + 3, y - 2, "#ffd166");
      this._drawPixel(pxW, pxH, cx, y, "#ef4444");
      this._drawPixel(pxW, pxH, cx + 1, y, "#ef4444");
    }
  }

  _renderSpriteSheet(cfg) {
    if (!this.sheetImg) return;
    const st = cfg.states[this.state] || cfg.states.idle;
    if (!st) return;
    const f = this._frameIdx % st.frames;
    this.ctx.drawImage(
      this.sheetImg,
      f * cfg.frame_width,
      st.row * cfg.frame_height,
      cfg.frame_width,
      cfg.frame_height,
      0,
      0,
      this.canvas.width,
      this.canvas.height
    );
  }
}

window.MascotCanvas = MascotCanvas;
