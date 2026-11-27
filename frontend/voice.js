// MYNAH - keyless voice: the browser's own speech recognition and speech synthesis.
// Used when the server has no Sarvam or Gnani key (a fresh clone), so the whole app still
// works by voice. Recognition text is posted on the session socket as {type: "stt", ...};
// the server treats it exactly like a streaming speech-to-text provider.
"use strict";

const VoiceIn = {
  rec: null, want: false, held: false, started: false, lang: "en-IN", restartTimer: null,

  supported() { return !!(window.SpeechRecognition || window.webkitSpeechRecognition); },

  start(lang) {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      const e = new Error("This browser has no built-in speech recognition");
      e.name = "NoSpeechRecognition";
      throw e;
    }
    this.lang = lang;
    this.want = true;
    this.held = false;
    this._open();
  },

  _open() {
    if (!this.want || this.held || this.rec) return;
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const r = new SR();
    r.lang = this.lang;
    r.continuous = true;
    r.interimResults = true;
    r.maxAlternatives = 1;
    this.started = false;
    r.onresult = (e) => {
      if (this.held || this.rec !== r) return; // MYNAH is talking: never hear ourselves
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        const text = (res[0] && res[0].transcript || "").trim();
        if (!text) continue;
        if (!this.started) { this.started = true; sendJSON({ type: "stt", event: "speech_start" }); }
        if (res.isFinal) {
          this.started = false;
          sendJSON({ type: "stt", event: "final", text });
        } else {
          sendJSON({ type: "stt", event: "partial", text });
        }
      }
    };
    r.onerror = (e) => {
      console.warn("speech recognition:", e.error);
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        this.want = false;
        bubble("I need the microphone", "Please allow the microphone in the browser so I can hear you.", "error");
      } else if (e.error === "network" || e.error === "language-not-supported") {
        this.want = false; // e.g. Brave or Arc: the built-in recogniser is blocked
        bubble("This browser can't hear me", "Please open MYNAH in Google Chrome or Microsoft Edge.", "error");
      } else if (e.error === "audio-capture") {
        bubble("I can't find a microphone", "Please check that a microphone is connected and chosen in the browser.", "error");
      }
    };
    r.onend = () => {
      if (this.rec === r) this.rec = null;
      // browsers stop listening after a silence: start again while the session runs
      if (this.want && !this.held) this.restartTimer = setTimeout(() => this._open(), 120);
    };
    try { r.start(); this.rec = r; } catch (e) { /* already started */ }
  },

  // MYNAH is about to speak: drop whatever is half-heard so her voice never becomes a transcript
  hold() {
    this.held = true;
    clearTimeout(this.restartTimer);
    if (this.rec) { const r = this.rec; this.rec = null; try { r.abort(); } catch (e) { /* closed */ } }
    if (this.started) { this.started = false; }
  },

  release() {
    this.held = false;
    if (this.want) this._open();
  },

  stop() {
    this.want = false;
    clearTimeout(this.restartTimer);
    if (this.rec) { const r = this.rec; this.rec = null; try { r.abort(); } catch (e) { /* closed */ } }
  },
};

// Speak a clip the server had no audio for (no key, and not in the shipped cache).
const VoiceOut = {
  voiceFor(lang) {
    const all = window.speechSynthesis ? speechSynthesis.getVoices() : [];
    const base = lang.split("-")[0];
    return all.find((v) => v.lang === lang) || all.find((v) => v.lang.replace("_", "-").startsWith(base)) || null;
  },
  speak(text, lang, rate = 1, pitch = 0) {
    return new Promise((resolve) => {
      if (!window.speechSynthesis || !text) { resolve(); return; }
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang;
      const v = this.voiceFor(lang);
      if (v) u.voice = v;
      u.rate = Math.max(0.6, Math.min(1.2, rate * 0.95));
      u.pitch = Math.max(0.8, Math.min(1.5, 1.1 + 2 * pitch)); // the coach's tone: brighter cheers, softer corrections
      let done = false;
      const finish = () => { if (!done) { done = true; clearTimeout(guard); resolve(); } };
      // some browsers never fire onend: give up after a generous estimate
      const guard = setTimeout(finish, 1500 + 450 * text.split(/\s+/).length / u.rate);
      u.onend = finish;
      u.onerror = finish;
      speechSynthesis.speak(u);
      app.currentUtterance = u;
    });
  },
  stop() { if (window.speechSynthesis) speechSynthesis.cancel(); },
};
if (window.speechSynthesis) speechSynthesis.getVoices(); // load the voice list early
