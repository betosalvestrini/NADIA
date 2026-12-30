/**
 * Offline browser voice capture (16 kHz mono PCM-16 WAV) & sentence-queued TTS player
 * with live Web Audio RMS amplitude callback for mascot lip-sync.
 */
class MicRecorder {
  constructor(onLevel) {
    this.onLevel = onLevel || (() => {});
    this.recording = false;
    this._ctx = null;
    this._stream = null;
    this._node = null;
    this._chunks = [];
    this._srcRate = 16000;
  }

  async start(opts = {}) {
    if (this.recording) return;
    this._chunks = [];
    this._silenceTimeoutMs = Math.max(1500, Number(opts.silenceTimeoutMs) || 5000);
    this._speechThreshold = Number(opts.speechThreshold) || 0.035;
    this._onSilence = typeof opts.onSilence === "function" ? opts.onSilence : null;
    this._onCountdown = typeof opts.onCountdown === "function" ? opts.onCountdown : null;
    this._startedAt = performance.now();
    this._lastSpeechAt = this._startedAt;
    this._heardSpeech = false;
    this._silenceFired = false;

    this._stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    this._ctx = new (window.AudioContext || window.webkitAudioContext)();
    this._srcRate = this._ctx.sampleRate;
    const src = this._ctx.createMediaStreamSource(this._stream);
    this._node = this._ctx.createScriptProcessor(4096, 1, 1);
    this._node.onaudioprocess = (e) => {
      if (!this.recording) return;
      const buf = e.inputBuffer.getChannelData(0);
      this._chunks.push(new Float32Array(buf));
      let sum = 0;
      for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
      const rms = Math.sqrt(sum / buf.length);
      const lvl = Math.min(1, rms * 6);
      this.onLevel(lvl);

      const now = performance.now();
      if (lvl >= this._speechThreshold) {
        this._heardSpeech = true;
        this._lastSpeechAt = now;
      }
      const silentMs = now - this._lastSpeechAt;
      const remSec = Math.max(0, Math.ceil((this._silenceTimeoutMs - silentMs) / 1000));
      if (this._onCountdown) this._onCountdown(remSec, this._heardSpeech);
      if (silentMs >= this._silenceTimeoutMs && !this._silenceFired && this._onSilence) {
        this._silenceFired = true;
        const heard = this._heardSpeech;
        this._onSilence({ heardSpeech: heard });
      }
    };
    src.connect(this._node);
    this._node.connect(this._ctx.destination);
    this.recording = true;
  }

  async stop() {
    if (!this.recording) return null;
    this.recording = false;
    this._silenceFired = true;
    this._onSilence = null;
    this._onCountdown = null;
    this.onLevel(0);
    if (this._node) this._node.disconnect();
    if (this._stream) this._stream.getTracks().forEach((t) => t.stop());
    if (this._ctx) await this._ctx.close();

    const totalLen = this._chunks.reduce((acc, c) => acc + c.length, 0);
    const merged = new Float32Array(totalLen);
    let offset = 0;
    for (const c of this._chunks) {
      merged.set(c, offset);
      offset += c.length;
    }
    const resampled = this._downsampleTo16k(merged, this._srcRate);
    return this._encodePcm16Wav(resampled, 16000);
  }

  _downsampleTo16k(buffer, sampleRate) {
    if (sampleRate === 16000) return buffer;
    const ratio = sampleRate / 16000;
    const outLen = Math.round(buffer.length / ratio);
    const out = new Float32Array(outLen);
    for (let i = 0; i < outLen; i++) {
      const start = Math.round(i * ratio);
      const end = Math.min(buffer.length, Math.round((i + 1) * ratio));
      let acc = 0;
      for (let j = start; j < end; j++) acc += buffer[j];
      out[i] = acc / Math.max(1, end - start);
    }
    return out;
  }

  _encodePcm16Wav(samples, sampleRate) {
    const buf = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buf);
    const writeStr = (off, s) => {
      for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i));
    };
    writeStr(0, "RIFF");
    view.setUint32(4, 36 + samples.length * 2, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, "data");
    view.setUint32(40, samples.length * 2, true);
    let idx = 44;
    for (let i = 0; i < samples.length; i++) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(idx, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      idx += 2;
    }
    return new Blob([buf], { type: "audio/wav" });
  }
}

class SpeechQueue {
  constructor(onLevel, onActive) {
    this.onLevel = onLevel || (() => {});
    this.onActive = onActive || (() => {});
    this._queue = [];
    this._playing = false;
    this._aborted = false;
    this._ctx = null;
    this._src = null;
    this._raf = null;
    this._voiceOpts = { voice: "auto", gender: "female", speed: 1.0 };
  }

  setVoiceOptions(opts) {
    if (!opts || typeof opts !== "object") return;
    if (opts.voice) this._voiceOpts.voice = String(opts.voice);
    if (opts.gender) this._voiceOpts.gender = String(opts.gender);
    if (opts.speed !== undefined) this._voiceOpts.speed = Number(opts.speed) || 1.0;
  }

  enqueue(sentence) {
    const clean = (sentence || "").trim();
    if (!clean) return;
    this._aborted = false;
    this._queue.push(clean);
    if (!this._playing) this._drain();
  }

  stop() {
    this._aborted = true;
    this._queue = [];
    if (this._raf) cancelAnimationFrame(this._raf);
    this._raf = null;
    if (this._src) {
      try { this._src.stop(); } catch (_) {}
      this._src = null;
    }
    this._playing = false;
    this.onLevel(0);
    this.onActive(false);
  }

  async _drain() {
    this._playing = true;
    this.onActive(true);
    while (this._queue.length && !this._aborted) {
      const text = this._queue.shift();
      try {
        const res = await fetch("/nadia/voice/speak", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            text,
            tts: "auto",
            voice: this._voiceOpts.voice || "auto",
            gender: this._voiceOpts.gender || "female",
            speed: this._voiceOpts.speed || 1.0,
          }),
        });
        if (!res.ok || this._aborted) continue;
        const arr = await res.arrayBuffer();
        if (this._aborted) break;
        await this._playBuffer(arr);
      } catch (_) {
        // Ignore individual TTS errors so text chat keeps working smoothly.
      }
    }
    this._playing = false;
    this.onLevel(0);
    this.onActive(false);
  }

  _playBuffer(arrayBuf) {
    return new Promise(async (resolve) => {
      try {
        if (!this._ctx) {
          this._ctx = new (window.AudioContext || window.webkitAudioContext)();
        }
        const decoded = await this._ctx.decodeAudioData(arrayBuf.slice(0));
        const src = this._ctx.createBufferSource();
        const analyser = this._ctx.createAnalyser();
        analyser.fftSize = 256;
        src.buffer = decoded;
        src.connect(analyser);
        analyser.connect(this._ctx.destination);
        this._src = src;

        const data = new Uint8Array(analyser.frequencyBinCount);
        const pump = () => {
          if (this._aborted || this._src !== src) return;
          analyser.getByteTimeDomainData(data);
          let sum = 0;
          for (let i = 0; i < data.length; i++) {
            const v = (data[i] - 128) / 128;
            sum += v * v;
          }
          this.onLevel(Math.min(1, Math.sqrt(sum / data.length) * 5));
          this._raf = requestAnimationFrame(pump);
        };
        src.onended = () => {
          if (this._raf) cancelAnimationFrame(this._raf);
          this._raf = null;
          this.onLevel(0);
          this._src = null;
          resolve();
        };
        src.start(0);
        pump();
      } catch (_) {
        resolve();
      }
    });
  }
}

window.MicRecorder = MicRecorder;
window.SpeechQueue = SpeechQueue;
