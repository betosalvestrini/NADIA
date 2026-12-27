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
    this._lastTick = 0;
    this._rafId = null;
    this._tick = this._tick.bind(this);
  }

  start() {
    if (this._rafId === null) {
      this._rafId = requestAnimationFrame(this._tick);
    }
  }

  stop() {
    if (this._rafId !== null) {
      cancelAnimationFrame(this._rafId);
      this._rafId = null;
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

  _tick(now) {
    const intervalMs = 1000 / Math.max(0.5, this._currentFps());
    if (now - this._lastTick >= intervalMs) {
      this._lastTick = now;
      this._frameIdx += 1;
      this.render();
    }
    this._rafId = requestAnimationFrame(this._tick);
  }

  render() {
    const { ctx, canvas, pack } = this;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.imageSmoothingEnabled = false;
    if (!pack) return;

    if (pack.sprite_mode === "pixel_grid" && pack.pixel_grid) {
      this._renderPixelGrid(pack.pixel_grid);
    } else if (pack.sprite_mode === "sprite_sheet" && pack.sprite_sheet) {
      this._renderSpriteSheet(pack.sprite_sheet);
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

    this._drawAccessoryOverlay(grid, pxW, pxH);
  }

  _drawPixel(pxW, pxH, x, y, color) {
    this.ctx.fillStyle = color;
    this.ctx.fillRect(Math.floor(x * pxW), Math.floor(y * pxH), Math.ceil(pxW), Math.ceil(pxH));
  }

  _drawAccessoryOverlay(grid, pxW, pxH) {
    if (!this.accessory || this.accessory === "none") return;
    const anchors = grid.accessory_anchor || {};
    const head = anchors.head || [8, 5];
    const eyes = anchors.eyes || [5, 9];
    const neck = anchors.neck || [8, 13];

    if (this.accessory === "scarf") {
      for (let x = neck[0] - 4; x <= neck[0] + 5; x++) {
        this._drawPixel(pxW, pxH, x, neck[1], "#e63946");
      }
      this._drawPixel(pxW, pxH, neck[0] + 2, neck[1] + 1, "#e63946");
      this._drawPixel(pxW, pxH, neck[0] + 2, neck[1] + 2, "#b5172e");
    } else if (this.accessory === "bandana") {
      for (let x = neck[0] - 4; x <= neck[0] + 5; x++) {
        this._drawPixel(pxW, pxH, x, neck[1], "#0ea5e9");
      }
      this._drawPixel(pxW, pxH, neck[0], neck[1] + 1, "#38bdf8");
      this._drawPixel(pxW, pxH, neck[0] + 1, neck[1] + 1, "#38bdf8");
    } else if (this.accessory === "glasses") {
      const y = eyes[1];
      const lx = eyes[0];
      const rx = eyes[0] + 7;
      for (let dx = -1; dx <= 1; dx++) {
        this._drawPixel(pxW, pxH, lx + dx, y - 1, "#1e293b");
        this._drawPixel(pxW, pxH, lx + dx, y + 1, "#1e293b");
        this._drawPixel(pxW, pxH, rx + dx, y - 1, "#1e293b");
        this._drawPixel(pxW, pxH, rx + dx, y + 1, "#1e293b");
      }
      for (let x = lx + 2; x <= rx - 2; x++) {
        this._drawPixel(pxW, pxH, x, y, "#1e293b");
      }
    } else if (this.accessory === "headphones") {
      const yTop = head[1] - 1;
      for (let x = 2; x <= 15; x++) this._drawPixel(pxW, pxH, x, yTop, "#334155");
      for (let y = yTop + 1; y <= 10; y++) {
        this._drawPixel(pxW, pxH, 1, y, "#38bdf8");
        this._drawPixel(pxW, pxH, 16, y, "#38bdf8");
      }
    } else if (this.accessory === "crown") {
      const y = head[1] - 1;
      const cx = head[0];
      for (let x = cx - 2; x <= cx + 3; x++) this._drawPixel(pxW, pxH, x, y, "#ffd166");
      this._drawPixel(pxW, pxH, cx - 2, y - 1, "#ffd166");
      this._drawPixel(pxW, pxH, cx, y - 2, "#ffd166");
      this._drawPixel(pxW, pxH, cx + 1, y - 1, "#ffd166");
      this._drawPixel(pxW, pxH, cx + 3, y - 1, "#ffd166");
      this._drawPixel(pxW, pxH, cx, y - 1, "#ef4444");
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
