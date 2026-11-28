// MYNAH - shared listening code: microphone capture (used by reading and maths) and, for the
// hands-free maths game, a small voice-activity detector (VAD) that runs the turn-taking:
//   - it calibrates to the room's background noise while MYNAH says hello;
//   - it streams audio to the speech provider ONLY while the child is speaking (plus a 300 ms
//     pre-roll so the first syllable is not cut): less cost, fewer false transcripts from a TV,
//     and nothing is sent while nobody talks;
//   - while MYNAH speaks it keeps listening with a higher threshold, ignoring the first 300 ms of
//     each clip; a child speaking loudly for 400 ms stops her (barge-in), if the setting allows.
"use strict";

const WORKLET = `
class Capture extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) this.port.postMessage(ch.slice(0));
    return true;
  }
}
registerProcessor("capture", Capture);`;

// Streaming linear resampler: any input rate -> 16 kHz Int16 frames of 512 samples.
class Resampler {
  constructor(inRate, onFrame) {
    this.step = inRate / 16000;
    this.pos = 0;
    this.prev = 0;
    this.frame = new Int16Array(FRAME_SAMPLES);
    this.n = 0;
    this.onFrame = onFrame;
  }
  push(input, mute) {
    // pos indexes the virtual stream [prev, ...input]
    while (this.pos < input.length) {
      const i = Math.floor(this.pos);
      const f = this.pos - i;
      const a = i === 0 ? this.prev : input[i - 1];
      const b = input[i];
      let v = mute ? 0 : a + (b - a) * f;
      v = Math.max(-1, Math.min(1, v));
      this.frame[this.n++] = v < 0 ? v * 0x8000 : v * 0x7fff;
      if (this.n === FRAME_SAMPLES) {
        this.onFrame(this.frame.buffer.slice(0));
        this.n = 0;
      }
      this.pos += this.step;
    }
    this.pos -= input.length;
    this.prev = input[input.length - 1];
  }
}

// ---- the maths game's continuous voice loop ----------------------------------------------------
const VoiceLoop = {
  // tunables
  PREROLL_FRAMES: 10,      // 10 x 32 ms = 320 ms kept before speech starts
  START_FRAMES: 3,         // ~100 ms over the threshold: speech has started
  HANG_MS: 900,            // keep streaming this long after the voice drops (the speech model ends the utterance)
  BARGE_MS: 400,           // the child talks over MYNAH this long: she stops
  CLIP_GRACE_MS: 300,      // ignore the first 300 ms of each MYNAH clip (her own voice in the speakers)
  KEEPALIVE_MS: 3000,      // a tiny silent frame now and then keeps the speech stream open

  on: false, mic: null, sink: null, ws: null,
  noise: 0.006, calib: [], calibrating: false,
  level: 0, speaking: false, over: 0, lastVoice: 0, preroll: [], lastSent: 0,
  mynahSpeaking: false, clipStart: 0, bargeSince: 0, allowBarge: true,
  streamAudio: true, paused: false,
  onSpeech: null, onSilence: null, onBarge: null,

  threshold() { return Math.max(0.012, this.noise * 3); },
  bargeThreshold() { return Math.max(0.04, this.noise * 7); },

  async start(opts) {
    Object.assign(this, opts || {});
    const ctx = await ensureAudio();
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
    const src = ctx.createMediaStreamSource(stream);
    const node = new AudioWorkletNode(ctx, "capture");
    const sink = ctx.createGain();
    sink.gain.value = 0;
    src.connect(node).connect(sink).connect(ctx.destination);
    const rs = new Resampler(ctx.sampleRate, (buf) => this._frame(buf));
    node.port.onmessage = (e) => rs.push(e.data, false);
    this.mic = { stream, src, node, sink };
    this.on = true;
    this.calibrating = true;
    this.calib = [];
    this.speaking = false;
    this.preroll = [];
  },

  stop() {
    this.on = false;
    if (!this.mic) return;
    this.mic.stream.getTracks().forEach((t) => t.stop());
    this.mic.node.port.onmessage = null;
    this.mic.src.disconnect();
    this.mic.node.disconnect();
    this.mic = null;
    this.level = 0;
  },

  // MYNAH started or finished a clip (the page's player tells us)
  mynahClip(on) {
    this.mynahSpeaking = on;
    if (on) { this.clipStart = performance.now(); this.bargeSince = 0; }
  },

  endCalibration() {
    if (!this.calibrating) return;
    this.calibrating = false;
    if (this.calib.length > 10) {
      const s = this.calib.slice().sort((a, b) => a - b);
      this.noise = Math.min(0.03, Math.max(0.002, s[Math.floor(s.length * 0.3)]));
    }
  },

  _frame(buf) {
    const pcm = new Int16Array(buf);
    let sum = 0;
    for (let i = 0; i < pcm.length; i += 2) sum += (pcm[i] / 32768) ** 2;
    const rms = Math.sqrt(sum / (pcm.length / 2));
    this.level = rms;
    const now = performance.now();
    if (this.calibrating) this.calib.push(rms);
    if (this.mynahSpeaking) {
      // listen for the child over MYNAH's voice: a higher bar, never in the first 300 ms of a clip
      if (this.allowBarge && now - this.clipStart > this.CLIP_GRACE_MS && rms > this.bargeThreshold()) {
        this.bargeSince = this.bargeSince || now;
        if (now - this.bargeSince >= this.BARGE_MS) {
          this.bargeSince = 0;
          this.mynahSpeaking = false;
          this.speaking = true;
          this.lastVoice = now;
          if (this.onBarge) this.onBarge();
          this._flushPreroll();
        }
      } else if (rms < this.threshold()) {
        this.bargeSince = 0;
      }
      this._keepPreroll(buf);
      this._keepAlive(now);
      return;
    }
    const loud = rms > this.threshold();
    if (!this.speaking) {
      this.over = loud ? this.over + 1 : 0;
      this._keepPreroll(buf);
      if (this.over >= this.START_FRAMES) {
        this.speaking = true;
        this.lastVoice = now;
        if (this.onSpeech) this.onSpeech();
        this._flushPreroll();
      } else {
        this._keepAlive(now);
      }
      return;
    }
    if (loud) this.lastVoice = now;
    this._send(buf);
    if (now - this.lastVoice > this.HANG_MS) {
      this.speaking = false;
      this.over = 0;
      if (this.onSilence) this.onSilence();
    }
  },

  _keepPreroll(buf) {
    this.preroll.push(buf);
    if (this.preroll.length > this.PREROLL_FRAMES) this.preroll.shift();
  },
  _flushPreroll() {
    for (const b of this.preroll) this._send(b);
    this.preroll = [];
  },
  _keepAlive(now) {
    if (now - this.lastSent > this.KEEPALIVE_MS) this._send(new Int16Array(FRAME_SAMPLES).buffer);
  },
  _send(buf) {
    this.lastSent = performance.now();
    if (this.streamAudio && this.ws && this.ws.readyState === 1) this.ws.send(buf);
  },
};
