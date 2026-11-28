// MYNAH - Maths with Mynah: Bhookha Saanp (the Hungry Snake), in the "Kaagaz" paper-cut look.
// The child plays by TALKING: one tap on Start (browsers need a tap for sound and the mic), then
// Mynah asks, the mic opens by itself, the child says the landing number, the snake moves, and
// Mynah goes straight on to the next question. The backend (/ws/maths, backend/math_engine.py)
// decides everything; this page draws the board, animates the snake, plays Mynah's voice and runs
// the voice loop (voiceloop.js). Uses app.js helpers: $, app, ensureAudio, getBuffer, sendJSON,
// storeGet/storeSet, esc, reduceMotion, VoiceIn/VoiceOut (voice.js).
"use strict";

const Maths = (() => {
  const HTML_LANG = { "hi-IN": "hi", "en-IN": "en", "gu-IN": "gu" };
  const T = {
    "hi-IN": { title: "भूखा साँप", start: "शुरू करें", level: "लेवल", listening: "बोलो! मैं सुन रही हूँ…", talking: "मैना बोल रही है…",
      thinking: "सोच रही हूँ…", paused: "'चलो' बोलो", ready: "तैयार हो रही हूँ…", play: "चलो खेलें!", done: "शाबाश!",
      demo: "डेमो खिलाड़ी बोल रहा है", hearing: "सुन रही हूँ!", egg: "अंडा", picker: "बोर्ड चुनो" },
    "en-IN": { title: "Hungry Snake", start: "Start", level: "Level", listening: "Speak! I'm listening…", talking: "Mynah is talking…",
      thinking: "Thinking…", paused: "Say 'chalo'", ready: "Getting ready…", play: "Let's play!", done: "Well done!",
      demo: "The demo player is talking", hearing: "I can hear you!", egg: "egg", picker: "Pick a board" },
    "gu-IN": { title: "ભૂખ્યો સાપ", start: "શરૂ કરો", level: "લેવલ", listening: "બોલ! હું સાંભળું છું…", talking: "મેના બોલે છે…",
      thinking: "વિચારું છું…", paused: "'ચાલો' બોલ", ready: "તૈયાર થાઉં છું…", play: "ચાલો રમીએ!", done: "શાબાશ!",
      demo: "ડેમો ખેલાડી બોલે છે", hearing: "સંભળાય છે!", egg: "ઈંડું", picker: "બોર્ડ પસંદ કર" },
  };
  const FRUIT_NAME = {
    mango: { "hi-IN": "आम", "en-IN": "mango", "gu-IN": "કેરી" }, banana: { "hi-IN": "केला", "en-IN": "banana", "gu-IN": "કેળું" },
    grapes: { "hi-IN": "अंगूर", "en-IN": "grapes", "gu-IN": "દ્રાક્ષ" }, guava: { "hi-IN": "अमरूद", "en-IN": "guava", "gu-IN": "જામફળ" },
    jamun: { "hi-IN": "जामुन", "en-IN": "jamun", "gu-IN": "જાંબુ" },
  };
  const PATH_WORD = { "hi-IN": "का रास्ता", "en-IN": "path", "gu-IN": "નો રસ્તો" };
  const FRUIT_COLOR = { mango: "#FFB37A", banana: "#FFD84D", grapes: "#9B7FD1", guava: "#8BC86A", jamun: "#5B4A8E" };
  // what the page shows while Mynah says each kind of line (every kind the engine says has one)
  const MATHS_SAY_UI = {
    ask: { gloss: "Mynah asks: which path?", mynah: "talking" },
    ask_one: { gloss: "Where does this path land?", mynah: "talking" },
    retry: { gloss: "Let's think again, slowly", mynah: "talking" },
    hint: { gloss: "A little hint", mynah: "talking" },
    show: { gloss: "Counting along the path", mynah: "talking" },
    tell: { gloss: "Mynah shows the answer", mynah: "talking" },
    right: { gloss: "Yes! The snake ate the fruit", mynah: "happy" },
    goal: { gloss: "The golden egg hatched!", mynah: "happy" },
    think: { gloss: "Take your time", mynah: "listening" },
    are_you_there: { gloss: "Are you there?", mynah: "talking" },
    sit_waiting: { gloss: "Paused. Say 'chalo' to play", mynah: "sleepy" },
    break: { gloss: "A little break", mynah: "sleepy" },
    did_you_say: { gloss: "Once more?", mynah: "listening" },
    did_not_hear: { gloss: "Mynah didn't hear that", mynah: "listening" },
    confirm_no: { gloss: "Okay, say it again", mynah: "listening" },
    tap_offer: { gloss: "You can tap a fruit too", mynah: "talking" },
    goodbye: { gloss: "Bye-bye!", mynah: "happy" },
  };
  const LEVEL_GRADE = { 1: "Nursery-UKG", 2: "Class 1", 3: "Class 2", 4: "Class 3", 5: "Classes 4-5" };
  const PAD = 54, GX = 88, GY = 110, SEG = 22;

  const m = {
    lang: "hi-IN", level: 3, levels: null, picked: null, ws: null, running: false, ready: false, mode: "mic",
    stt: "browser", board: null, offer: null, visited: [], eaten: 0, planned: 5, bodyLen: 2, trail: [],
    queue: [], playing: false, source: null, sayId: null, paused: false, summary: null, sound: true,
    anim: null, eyeTimer: null, firstSay: true, pendingStart: null,
  };

  // =====================================================================================
  // art (SVG strings, in art.js's style)
  // =====================================================================================
  const fruitArt = {
    mango: `<svg viewBox="0 0 50 50"><path d="M25 9c11 0 18 9 16 20s-12 16-20 14S8 33 10 23 17 9 25 9z" fill="#FFB347"/><path d="M26 9c2-4 6-6 10-5-2 4-6 6-10 5z" fill="#5AAE60"/><path d="M15 22c2-5 6-8 10-8" stroke="#fff" stroke-width="3" fill="none" stroke-linecap="round" opacity=".6"/></svg>`,
    banana: `<svg viewBox="0 0 50 50"><path d="M9 14c3 15 13 25 30 24 3 0 4-3 1-4-12-1-19-9-23-21-1-3-8-3-8 1z" fill="#FFD84D"/><path d="M8 12l3-4 3 3z" fill="#8A6A3A"/><path d="M14 18c4 9 10 14 20 16" stroke="#E3B930" stroke-width="2" fill="none"/></svg>`,
    grapes: `<svg viewBox="0 0 50 50">${[[20, 18], [30, 18], [15, 27], [25, 27], [35, 27], [20, 36], [30, 36], [25, 44]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="6" fill="#9B7FD1"/>`).join("")}<path d="M25 12V5l6 3" stroke="#5AAE60" stroke-width="3" fill="none" stroke-linecap="round"/></svg>`,
    guava: `<svg viewBox="0 0 50 50"><circle cx="25" cy="28" r="15" fill="#8BC86A"/><circle cx="25" cy="28" r="8" fill="#FF8FA3" opacity=".75"/><path d="M25 13c1-4 4-6 8-6-1 4-4 6-8 6z" fill="#5AAE60"/></svg>`,
    jamun: `<svg viewBox="0 0 50 50"><ellipse cx="18" cy="28" rx="8" ry="11" fill="#5B4A8E"/><ellipse cx="32" cy="27" rx="8" ry="11" fill="#6B58A3"/><path d="M18 17l6-8 8 7" stroke="#5AAE60" stroke-width="3" fill="none" stroke-linecap="round"/></svg>`,
  };

  function mynahArt() {
    return `<svg viewBox="0 0 120 120" class="kz-mynah">
      <ellipse cx="58" cy="112" rx="34" ry="6" fill="rgba(0,0,0,.12)"/>
      <path d="M42 104l-6 10M66 104l4 10" stroke="#FFB703" stroke-width="4" stroke-linecap="round"/>
      <ellipse cx="58" cy="74" rx="34" ry="32" fill="#4A3B33"/>
      <path d="M30 78c-8 10-4 24 8 26 4-10 4-20 0-28z" fill="#3A2E28"/>
      <path class="wing" d="M36 70c-10 8-8 22 4 26 6-8 6-18 0-26z" fill="#fff"/>
      <circle cx="70" cy="40" r="24" fill="#4A3B33"/>
      <path d="M74 30c8-2 14 2 16 8-6 2-12 2-16-2z" fill="#FFB703"/>
      <circle cx="76" cy="36" r="5" fill="#fff"/><circle cx="77" cy="36" r="2.6" fill="#3D3A35"/>
      <g class="beak"><path d="M90 42l18 4-18 5z" fill="#FFB703"/><path class="beak-low" d="M90 47l14 2-14 3z" fill="#E59A00"/></g>
      <path class="ear-wing" d="M48 22c-12-6-20 4-14 14 6 2 12-2 14-14z" fill="#fff" opacity="0"/>
    </svg>`;
  }

  function snakeOnDot() {
    return `<svg viewBox="0 0 140 140"><circle cx="70" cy="104" r="22" fill="#FFD166" stroke="#D49A2C" stroke-width="3"/>
      <text x="70" y="112" text-anchor="middle" font-family="Fredoka" font-weight="700" font-size="22" fill="#3D3A35">33</text>
      ${[[24, 70, 10], [36, 58, 12], [50, 50, 13], [64, 46, 14]].map(([x, y, r], i) => `<circle cx="${x + 2}" cy="${y + 3}" r="${r}" fill="rgba(0,0,0,.11)"/><circle cx="${x}" cy="${y}" r="${r}" fill="${i % 2 ? "#5AAE60" : "#7BC67E"}"/>`).join("")}
      <circle cx="84" cy="44" r="22" fill="#5AAE60"/><circle cx="78" cy="38" r="7" fill="#fff" stroke="#3D3A35" stroke-width="1.5"/><circle cx="92" cy="38" r="7" fill="#fff" stroke="#3D3A35" stroke-width="1.5"/>
      <circle cx="80" cy="39" r="3.5" fill="#3D3A35"/><circle cx="94" cy="39" r="3.5" fill="#3D3A35"/><path d="M76 52q8 7 16 0" stroke="#3D3A35" stroke-width="2.5" fill="none" stroke-linecap="round"/>
      <path d="M104 48l12 2m-12-2l11 6" stroke="#EF476F" stroke-width="3" stroke-linecap="round"/></svg>`;
  }

  function bookArt() {
    return `<svg viewBox="0 0 140 140"><rect x="20" y="30" width="100" height="78" rx="10" fill="#9AD0B0" transform="rotate(-4 70 70)"/>
      <path d="M70 36c-14-8-34-8-46-2v68c12-6 32-6 46 2z" fill="#FFFDF7"/><path d="M70 36c14-8 34-8 46-2v68c-12-6-32-6-46 2z" fill="#FFF4D6"/>
      <path d="M34 52h26M34 62h22M34 72h26M80 52h26M80 62h22M80 72h26" stroke="#8A7A66" stroke-width="3" stroke-linecap="round"/>
      <circle cx="112" cy="26" r="12" fill="#FFD166"/></svg>`;
  }

  function levelArt(n) {
    const dot = (x, y, fill = "#fff", label = "") => `<circle cx="${x}" cy="${y + 3}" r="9" fill="#D9CFC0"/><circle cx="${x}" cy="${y}" r="9" fill="${fill}" stroke="#E8DDCB" stroke-width="1.5"/>${label ? `<text x="${x}" y="${y + 22}" text-anchor="middle" font-family="Fredoka" font-size="11" font-weight="600" fill="#3D3A35">${label}</text>` : ""}`;
    const snake = (x, y) => `<circle cx="${x - 26}" cy="${y}" r="6" fill="#7BC67E"/><circle cx="${x - 16}" cy="${y}" r="7" fill="#5AAE60"/><circle cx="${x}" cy="${y}" r="11" fill="#5AAE60"/><circle cx="${x + 3}" cy="${y - 3}" r="3" fill="#fff"/><circle cx="${x + 4}" cy="${y - 3}" r="1.5" fill="#3D3A35"/>`;
    let inner = "";
    if (n === 1) {
      for (let i = 0; i < 7; i++) inner += dot(18 + i * 27, 50 + Math.sin(i) * 12, i < 3 ? "#FFD166" : "#EFE6D6", String(i + 1));
      inner += snake(72, 38);
    } else if (n === 2) {
      for (let r = 0; r < 3; r++) for (let c = 0; c < 5; c++) inner += dot(24 + c * 38, 18 + r * 32, "#fff");
      inner += snake(100, 50) + `<path d="M100 50q30-26 52-32" stroke="#8A7A66" stroke-width="2.5" stroke-dasharray="5 5" fill="none"/>`;
    } else if (n === 3) {
      for (let r = 0; r < 4; r++) for (let c = 0; c < 8; c++) inner += dot(14 + c * 25, 14 + r * 26, (c + r * 8) % 10 === 9 ? "#FFD166" : "#fff");
      inner += snake(64, 40) + `<path d="M64 40v26" stroke="#8A7A66" stroke-width="2.5" stroke-dasharray="5 5"/><rect x="50" y="46" width="32" height="16" rx="4" fill="#fff" stroke="#8A7A66" stroke-width="1.5"/><text x="66" y="58" text-anchor="middle" font-family="Fredoka" font-weight="700" font-size="12">+10</text>`;
    } else if (n === 4) {
      inner += `<path d="M20 90q40-80 80-40t80-30" stroke="#8A7A66" stroke-width="2.5" stroke-dasharray="5 5" fill="none"/>` + dot(20, 90) + dot(100, 50, "#FFD166") + dot(180, 20)
        + `<rect x="44" y="36" width="30" height="16" rx="4" fill="#fff" stroke="#8A7A66" stroke-width="1.5"/><text x="59" y="48" text-anchor="middle" font-family="Fredoka" font-weight="700" font-size="12">+9</text>`
        + `<rect x="124" y="22" width="34" height="16" rx="4" fill="#fff" stroke="#8A7A66" stroke-width="1.5"/><text x="141" y="34" text-anchor="middle" font-family="Fredoka" font-weight="700" font-size="12">+11</text>` + snake(40, 92);
    } else {
      for (let i = 0; i < 4; i++) inner += `<path d="M${20 + i * 44} 80q22-50 44 0" stroke="#8A7A66" stroke-width="2.5" stroke-dasharray="5 5" fill="none"/>` + dot(20 + i * 44, 80, i ? "#FFD166" : "#fff", String(4 * (i + 1)));
      inner += dot(196, 80) + `<rect x="80" y="14" width="34" height="18" rx="4" fill="#fff" stroke="#8A7A66" stroke-width="1.5"/><text x="97" y="27" text-anchor="middle" font-family="Fredoka" font-weight="700" font-size="13">×3</text>` + snake(20, 60);
    }
    return `<svg viewBox="0 0 210 110" aria-hidden="true">${inner}</svg>`;
  }

  // =====================================================================================
  // helpers
  // =====================================================================================
  const t = (k) => (T[m.lang] || T["en-IN"])[k];
  const H = (lang) => HTML_LANG[lang] || "en";
  function theme(on) {
    document.body.classList.toggle("theme-kaagaz", !!on);
    document.body.dataset.kzLang = H(m.lang);
  }
  function stars(level) { try { return +(localStorage.getItem(`mynah.maths.stars.${level}`) || 0); } catch (e) { return 0; } }
  function addStars(level, n) { try { localStorage.setItem(`mynah.maths.stars.${level}`, String(stars(level) + n)); } catch (e) { /* blocked */ } }

  // ---- sounds (made on the fly; no files) -----------------------------------------------------
  function tone(freq, dur, type = "sine", vol = 0.12, slideTo = null, delay = 0) {
    if (!m.sound || !app.ctx) return;
    const c = app.ctx, o = c.createOscillator(), g = c.createGain(), t0 = c.currentTime + delay;
    o.type = type;
    o.frequency.setValueAtTime(freq, t0);
    if (slideTo) o.frequency.exponentialRampToValueAtTime(slideTo, t0 + dur);
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(vol, t0 + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    o.connect(g).connect(c.destination);
    o.start(t0);
    o.stop(t0 + dur + 0.02);
  }
  const sfx = {
    ting() { tone(1320, 0.18, "sine", 0.08); tone(1760, 0.22, "sine", 0.05, null, 0.06); },
    tick() { tone(1200, 0.05, "square", 0.04); },
    crunch() {
      if (!m.sound || !app.ctx) return;
      const c = app.ctx, n = c.sampleRate * 0.16, b = c.createBuffer(1, n, c.sampleRate), d = b.getChannelData(0);
      for (let i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / n, 2) * (i % 900 < 450 ? 1 : 0.4);
      const s = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
      f.type = "bandpass"; f.frequency.value = 1800; g.gain.value = 0.5;
      s.buffer = b; s.connect(f).connect(g).connect(c.destination); s.start();
    },
    hatch() { [523, 659, 784, 1046].forEach((f, i) => tone(f, 0.25, "triangle", 0.09, null, i * 0.11)); },
    yawn() { tone(420, 0.5, "sine", 0.05, 260); },
  };

  // =====================================================================================
  // level picker
  // =====================================================================================
  async function picker() {
    m.lang = app.lang in T ? app.lang : "hi-IN";
    theme(true);
    $("mathsTitle").textContent = t("title");
    $("mathsLangs").innerHTML = Object.keys(T).map((code) =>
      `<button aria-pressed="${code === m.lang}" data-lang="${code}" lang="${H(code)}">${LANGS[code].name}</button>`).join("");
    if (!m.levels) {
      try { m.levels = (await (await fetch("/api/maths/levels")).json()).levels; } catch (e) { m.levels = null; }
    }
    const levels = m.levels || [1, 2, 3, 4, 5].map((id) => ({ id, grade: LEVEL_GRADE[id], names: {} }));
    $("levelGrid").innerHTML = levels.map((L) => {
      const name = (L.names[m.lang] || "").replace(/[!।.].*$/, "");
      const st = stars(L.id);
      return `<button class="level-card${m.picked === L.id ? " is-picked" : ""}" data-level="${L.id}" lang="${H(m.lang)}" aria-label="${esc(name)}, ${L.grade}">
        <span class="lv-num">${L.id}</span>${st ? `<span class="lv-stars">★ ${st}</span>` : ""}
        ${levelArt(L.id)}<span class="lv-name">${esc(name || `${t("level")} ${L.id}`)}</span><span class="lv-grade">${L.grade}</span>
        ${m.picked === L.id ? `<a class="kz-btn kz-btn--big lv-play" href="#/maths/play/${L.id}">${t("play")}</a>` : ""}</button>`;
    }).join("");
  }

  async function sayLevel(level) {
    try {
      await ensureAudio();
      const { clips } = await (await fetch(`/api/maths/say/${m.lang}/level?level=${level}`)).json();
      for (const c of clips) await playClip(c);
    } catch (e) { /* sound blocked */ }
  }

  // =====================================================================================
  // the game screen
  // =====================================================================================
  function play(levelArg) {
    const level = Math.max(1, Math.min(5, parseInt(levelArg, 10) || 3));
    m.lang = app.lang in T ? app.lang : "hi-IN";
    m.level = level;
    theme(true);
    stopGame();
    m.summary = null;
    $("mgTitle").textContent = t("title");
    $("mgLevel").textContent = `${t("level")} ${level} · ${LEVEL_GRADE[level]}`;
    $("mgGoLabel").textContent = `${t("start")} / Start`;
    $("mgStart").hidden = false;
    $("mgWorld").innerHTML = "";
    $("mgMynah").innerHTML = mynahArt();
    $("mgCounter").innerHTML = "";
    setMynah("idle");
    bubble(`${t("start")}!`, "One tap to start. Then the game is played by voice.");
    dock("idle", "Start");
    m.sound = storeGet("mynah.maths.sound") !== "0";
    $("mgSound").setAttribute("aria-pressed", String(m.sound));
    $("mgBarge").checked = storeGet("mynah.maths.barge") !== "0";
  }

  async function startGame(mode) {
    if (m.running) return;
    try { await ensureAudio(); } catch (e) { bubble("Hmm…", "This browser can't play sound here. Please try Chrome or Edge."); return; }
    if (mode === "mic" && !navigator.mediaDevices?.getUserMedia) {
      bubble("I can't use the microphone here", "The microphone needs a secure (https) page. Try the Demo player!");
      return;
    }
    m.mode = mode;
    m.running = true;
    m.ready = false;
    m.paused = false;
    m.firstSay = true;
    m.queue = [];
    $("mgStart").hidden = true;
    dock("thinking", t("ready"));
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/maths`);
    ws.binaryType = "arraybuffer";
    m.ws = ws;
    app.ws = ws; // voice.js (browser speech recognition) posts its text through sendJSON
    ws.onopen = () => ws.send(JSON.stringify({ type: "start", level: m.level, language: m.lang, mode }));
    ws.onmessage = (ev) => onMessage(JSON.parse(ev.data));
    ws.onerror = () => { if (!m.ready) bubble("Oh no!", "I can't reach the game right now. Check the internet and try again."); };
    ws.onclose = () => { if (m.running) endGame(); };
  }

  function send(obj) { if (m.ws && m.ws.readyState === 1) m.ws.send(JSON.stringify(obj)); }

  async function onMessage(msg) {
    switch (msg.type) {
      case "ready":
        m.stt = msg.stt;
        try {
          if (m.mode === "mic") {
            VoiceLoop.allowBarge = $("mgBarge").checked;
            await VoiceLoop.start({
              ws: m.ws, streamAudio: msg.stt !== "browser",
              onSpeech: () => { if (!m.paused) dock("hearing", t("hearing")); },
              onSilence: () => { send({ type: "vad_end" }); if (!m.playing && !m.paused) dock("listening", t("listening")); },
              onBarge: () => bargeIn(),
            });
            if (msg.stt === "browser") { VoiceIn.start(m.lang); VoiceIn.hold(); }
          }
        } catch (e) {
          const denied = e && (e.name === "NotAllowedError" || e.name === "SecurityError");
          bubble(denied ? "I need the microphone" : "This browser can't hear me",
            denied ? "Please allow the microphone, or try the Demo player!" : "Please open MYNAH in Chrome or Edge, or try the Demo player!");
          stopGame();
          $("mgStart").hidden = false;
          return;
        }
        m.ready = true;
        send({ type: "live" });
        break;
      case "board": await m.moving; drawBoard(msg); break;
      case "offer": await m.moving; drawOffer(msg); break;
      case "say": enqueue(msg); break;
      case "listen": onListen(msg); break;
      case "heard_number":
        if (msg.n == null) break;
        bubbleHeard(msg.n);
        pickPath(msg.path_id);
        break;
      case "move": m.moving = moveSnake(msg); await m.moving; break;
      case "yawn": yawn(); break;
      case "show_path": await m.moving; showPath(msg); break;
      case "look_around": lookAround(); break;
      case "tap_offer":
        document.querySelectorAll(".kz-fruit").forEach((f) => { f.classList.remove("is-pulse"); void f.offsetWidth; f.classList.add("is-pulse"); });
        break;
      case "goal": await m.moving; goal(msg); break;
      case "level": m.level = msg.level; $("mgLevel").textContent = `${t("level")} ${msg.level} · ${LEVEL_GRADE[msg.level]}`; break;
      case "pause": m.paused = true; dock("paused", t("paused")); setMynah("sleepy"); if (m.stt === "browser") VoiceIn.release(); break;
      case "resume": m.paused = false; if (!m.playing) dock("listening", t("listening")); break;
      case "stop_audio": stopAudio(false); break;
      case "thinking": dock("thinking", t("thinking")); break;
      case "demo_child": demoChild(msg); break;
      case "summary": onSummary(msg.summary); break;
      case "stt_switch":
        m.stt = msg.stt;
        VoiceLoop.streamAudio = msg.stt !== "browser";
        if (msg.stt === "browser" && m.mode === "mic") { try { VoiceIn.start(m.lang); if (m.playing) VoiceIn.hold(); } catch (e) { /* no recogniser */ } }
        break;
      case "error": bubble("Oh no!", msg.message); break;
      default: break;
    }
  }

  // ---- Mynah's voice ----------------------------------------------------------------------------
  function enqueue(msg) {
    m.queue.push(msg);
    if (!m.playing) playQueue();
  }

  async function playQueue() {
    m.playing = true;
    if (m.stt === "browser") VoiceIn.hold(); // never let the recogniser hear Mynah
    while (m.queue.length) {
      const s = m.queue.shift();
      m.sayId = s.id;
      const ui = MATHS_SAY_UI[s.kind] || MATHS_SAY_UI.ask;
      send({ type: "audio_start", id: s.id });
      dock("talking", t("talking"));
      setMynah(ui.mynah === "listening" ? "talking" : ui.mynah);
      bubble(s.text, ui.gloss, true);
      for (const clip of s.clips) {
        if (m.sayId !== s.id) break; // stopped (barge-in)
        VoiceLoop.mynahClip(true);
        try {
          if (clip.url) {
            const buf = await getBuffer(clip.url);
            if (m.sayId !== s.id) break;
            await new Promise((resolve) => {
              const src = app.ctx.createBufferSource();
              src.buffer = buf;
              src.connect(app.analyser);
              src.onended = resolve;
              m.source = src;
              src.start();
            });
          } else {
            await VoiceOut.speak(clip.speak || clip.text, clip.lang || m.lang, clip.rate || 1, clip.pitch || 0);
          }
        } catch (e) { console.warn("mynah audio", e); }
      }
      VoiceLoop.mynahClip(false);
      if (m.sayId !== s.id) return; // barge-in already told the server
      if (m.firstSay) { m.firstSay = false; VoiceLoop.endCalibration(); }
      send({ type: "audio_done", id: s.id, last: m.queue.length === 0 });
    }
    m.playing = false;
    m.source = null;
    $("mgBubble").classList.remove("is-talking");
  }

  function stopAudio(tellServer) {
    m.sayId = null;
    m.queue = [];
    if (m.source) { try { m.source.stop(); } catch (e) { /* stopped */ } m.source = null; }
    VoiceOut.stop();
    VoiceLoop.mynahClip(false);
    m.playing = false;
    $("mgBubble").classList.remove("is-talking");
    if (tellServer) send({ type: "barge_in" });
    if (m.stt === "browser") VoiceIn.release();
    dock("hearing", t("hearing"));
    setMynah("listening");
  }

  function bargeIn() {
    if (!m.playing || !$("mgBarge").checked) return;
    stopAudio(true); // Mynah stops within a moment, says nothing, and listens
  }

  function onListen(msg) {
    if (msg.wake) { dock("paused", t("paused")); return; }
    sfx.ting();
    if (m.stt === "browser" && m.mode === "mic") VoiceIn.release();
    dock(m.mode === "demo" ? "listening" : "listening", m.mode === "demo" ? t("listening") : t("listening"));
    setMynah("listening");
    startEyes();
  }

  // ---- the demo player (no mic, no keys) --------------------------------------------------------
  async function demoChild(msg) {
    dock("hearing", `${t("demo")}: “${msg.text}”`);
    try { await VoiceOut.speak(msg.text, msg.lang || m.lang, 0.95, 0.25); } catch (e) { /* no voice */ }
    send({ type: "demo_done" });
  }

  // ---- the bubble, the orb, Mynah ---------------------------------------------------------------
  function bubble(text, gloss, talking) {
    const q = $("mgQ");
    q.textContent = text;
    q.lang = H(m.lang);
    $("mgGloss").textContent = gloss || "";
    $("mgBubble").classList.toggle("is-talking", !!talking);
  }
  function bubbleHeard(n) {
    $("mgQ").innerHTML = `<span class="heard">${n}?</span>`;
    $("mgGloss").textContent = "Mynah heard…";
  }
  function dock(state, label) {
    $("mgDock").dataset.state = state;
    if (label) $("mgChipText").textContent = label;
    $("mgChipText").lang = H(m.lang);
  }
  function setMynah(state) {
    const svg = $("mgMynah").querySelector("svg");
    if (!svg) return;
    svg.dataset.state = state;
    const ear = svg.querySelector(".ear-wing");
    if (ear) ear.setAttribute("opacity", state === "listening" ? "1" : "0"); // Mynah cups her ear
    const low = svg.querySelector(".beak-low");
    if (low) low.style.transform = "";
    clearInterval(m.beakTimer);
    if (state === "talking" && !reduceMotion.matches) {
      let open = false;
      m.beakTimer = setInterval(() => { open = !open; if (low) low.style.transform = open ? "translateY(3px)" : ""; }, 180);
    }
  }

  // live level for the orb ring and meter
  function levelLoop() {
    if ($("view-mathsplay").classList.contains("is-active")) {
      const lvl = m.mode === "mic" ? VoiceLoop.level : 0;
      const k = Math.min(1, lvl * 14);
      $("mgOrb").style.setProperty("--lvl", k.toFixed(3));
      $("mgChip").querySelectorAll(".kz-meter i").forEach((b, i) => b.style.setProperty("--h", Math.min(1, k * (0.6 + 0.4 * Math.sin(performance.now() / 120 + i))).toFixed(2)));
    }
    requestAnimationFrame(levelLoop);
  }

  // =====================================================================================
  // the board
  // =====================================================================================
  function pos(x) {
    const b = m.board.board;
    const i = x - b.lo;
    if (b.kind === "line") return { x: PAD + i * GX, y: PAD + 110 + Math.sin(i * 0.9) * 26 };
    return { x: PAD + (i % b.cols) * GX, y: PAD + Math.floor(i / b.cols) * GY };
  }
  const rowOf = (x) => (m.board.board.kind === "line" ? 0 : Math.floor((x - m.board.board.lo) / m.board.board.cols));

  function drawBoard(msg) {
    m.board = msg;
    m.visited = msg.visited.slice();
    m.eaten = 0;
    m.bodyLen = msg.body;
    m.planned = msg.planned;
    const b = msg.board;
    const W = PAD * 2 + (b.cols - 1) * GX, Hh = PAD * 2 + (b.kind === "line" ? 230 : (b.rows - 1) * GY + 24);
    m.size = { W, H: Hh };
    let dots = "";
    for (let x = b.lo; x <= b.hi; x++) {
      const p = pos(x);
      dots += `<g class="kz-dot${b.kind === "line" ? " kz-stone" : ""}" id="d${x}"><circle class="dot-shadow" cx="${p.x}" cy="${p.y + 4}" r="15"/><circle class="dot-face" cx="${p.x}" cy="${p.y}" r="15"/><text x="${p.x}" y="${p.y + 36}">${x}</text></g>`;
    }
    const e = pos(msg.egg);
    $("mgWorld").style.width = `${W}px`;
    $("mgWorld").style.height = `${Hh}px`;
    $("mgWorld").innerHTML = `<svg width="${W}" height="${Hh}" id="mgSvg" aria-hidden="true">
        <g id="mgDots">${dots}</g><g id="mgPaths"></g>
        <g id="mgEgg" transform="translate(${e.x} ${e.y})">${eggArt()}</g>
        <g id="mgSnake"></g></svg><div id="mgOverlay"></div>`;
    labelDots();
    // the snake slides in from the left of its start dot
    // the snake curls in from the space between the rows, so its tail never covers a dot or a fruit
    const s = pos(msg.start);
    m.trail = [];
    for (let k = 0; k <= 40; k++) {
      const u = k / 40, a = Math.PI * (1 - u);
      m.trail.push({ x: s.x - 46 + 46 * Math.cos(a) * (1 - u * 0.2) - 30 * (1 - u), y: s.y + 52 * Math.sin(a) * (1 - u) });
    }
    m.trail.push({ x: s.x, y: s.y });
    renderSnake();
    drawOffer(msg.offer);
    counter();
    $("mgEggHint").hidden = true;
    fit();
  }

  function eggArt() {
    return `<g class="kz-egg" id="mgEggShape"><ellipse cx="2" cy="4" rx="17" ry="21" fill="rgba(0,0,0,.11)"/>
      <ellipse cx="0" cy="0" rx="17" ry="21" fill="var(--egg)" stroke="var(--egg-edge)" stroke-width="2.5"/>
      <path class="shell-top" d="M-17 -2 L-9 -7 L-3 0 L4 -8 L10 -2 L17 -4 C15 -16 8 -21 0 -21 C-8 -21 -15 -16 -17 -2z" fill="var(--egg)" stroke="var(--egg-edge)" stroke-width="2.5"/>
      <path class="crack" d="M-12 -3 L-6 3 L0 -4 L6 4 L12 -2" stroke="#8A6A3A" stroke-width="2" fill="none"/>
      <ellipse cx="-6" cy="-8" rx="4" ry="7" fill="#fff" opacity=".5"/></g>
      <g class="kz-baby" id="mgBaby"><circle cx="-8" cy="2" r="6" fill="var(--snake-a)"/><circle cx="0" cy="-6" r="9" fill="var(--snake-b)"/>
      <circle cx="-3" cy="-8" r="2.6" fill="#fff"/><circle cx="3" cy="-8" r="2.6" fill="#fff"/><circle cx="-3" cy="-8" r="1.3" fill="var(--ink)"/><circle cx="3" cy="-8" r="1.3" fill="var(--ink)"/></g>`;
  }

  function labelDots() {
    const b = m.board.board;
    const at = m.visited[m.visited.length - 1];
    for (let x = b.lo; x <= b.hi; x++) {
      const g = $(`d${x}`);
      if (!g) continue;
      const visited = m.visited.includes(x);
      g.classList.toggle("is-visited", visited && x !== m.board.start);
      // on the hundred board only the snake's dot, visited dots and the tens show their numbers
      const show = b.show === "all" || visited || x === at || x % 10 === 0;
      g.classList.toggle("is-hidden", !show);
    }
  }

  function geom(p, k) {
    const a = pos(p.from), b = pos(p.to);
    const dc = Math.round(Math.abs(b.x - a.x) / GX), dr = Math.round(Math.abs(b.y - a.y) / GY);
    const straight = m.board.board.kind === "line" ? dc <= 1 : (dr === 0 && dc === 1) || (dc === 0 && dr === 1);
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
    if (straight && m.board.board.kind !== "line") return { a, b, c: { x: mx, y: my }, mid: { x: mx, y: my } };
    const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1;
    // on the line, the first path bends up and the second down (their fruits float there)
    const bend = m.board.board.kind === "line" ? (k % 2 ? 1 : -1) * 46 : Math.min(70, 26 + len * 0.12) * (k % 2 ? -1 : 1);
    const c = { x: mx - (dy / len) * bend, y: my + (dx / len) * bend };
    return { a, b, c, mid: { x: 0.25 * a.x + 0.5 * c.x + 0.25 * b.x, y: 0.25 * a.y + 0.5 * c.y + 0.25 * b.y } };
  }

  function drawOffer(offer) {
    if (!offer || !m.board) return;
    m.offer = offer;
    m.offerN = (m.offerN || 0) + 1;
    const N = m.offerN;
    if (offer.egg !== m.board.egg) { // the egg rolled next to the snake
      m.board.egg = offer.egg;
      const e = pos(offer.egg);
      $("mgEgg").setAttribute("transform", `translate(${e.x} ${e.y})`);
    }
    m.planned = offer.planned || m.planned;
    let paths = "", over = "";
    offer.paths.forEach((p, k) => {
      const g = geom(p, k);
      paths += `<path class="kz-path" id="path-${N}-${p.id}" d="M${g.a.x} ${g.a.y} Q${g.c.x} ${g.c.y} ${g.b.x} ${g.b.y}"/>`;
      const r = [-4, 3, -2][k % 3];
      over += `<span class="kz-badge" style="left:${g.mid.x}px;top:${g.mid.y}px;--r:${r}deg">${esc(p.label)}</span>`;
      const name = FRUIT_NAME[p.fruit][m.lang];
      const fy = m.board.board.kind === "line" ? g.b.y + (k % 2 ? 82 : -82) : g.b.y; // the line: fruits float off the stones
      if (fy !== g.b.y) paths += `<path class="kz-path" d="M${g.b.x} ${g.b.y} L${g.b.x} ${fy}"/>`;
      over += `<button class="kz-fruit" id="fruit-${N}-${p.id}" data-fruit="${p.fruit}" data-path="${p.id}" style="left:${g.b.x}px;top:${fy}px;--r:${[4, -4, 2][k % 3]}deg;--d:${(k * 0.53).toFixed(2)}s"
        aria-label="${esc(m.lang === "en-IN" ? `${name} ${PATH_WORD[m.lang]}, ${p.label}` : `${name} ${PATH_WORD[m.lang]}, ${p.label}`)}" lang="${H(m.lang)}">
        <span class="face face--front">${fruitArt[p.fruit]}<b class="q-mark">?</b></span><span class="face face--back">${p.to}</span></button>`;
    });
    $("mgPaths").innerHTML = paths;
    // the fruit just eaten keeps flipping and shrinking; everything else of the last question goes
    $("mgOverlay").querySelectorAll(".kz-badge, .kz-fruit:not(.is-flipped)").forEach((el) => el.remove());
    $("mgOverlay").insertAdjacentHTML("beforeend", over);
    $("mgOverlay").querySelectorAll(".kz-fruit:not(.is-flipped)").forEach((b) => {
      b.onclick = () => { if (m.ready && !m.paused) send({ type: "tap", path_id: b.dataset.path }); };
    });
    labelDots();
    counter();
    pan(offer);
    startEyes();
  }

  function pickPath(pid) {
    document.querySelectorAll(".kz-path").forEach((p) => p.classList.toggle("is-picked", p.id === `path-${m.offerN}-${pid}`));
  }

  // show a window of 3-4 rows around the snake (more when a path jumps further), panned smoothly
  function pan(offer) {
    const b = m.board.board;
    if (b.kind === "line" || b.rows <= 4) { m.view = { top: 0, rows: b.rows }; fit(); return; }
    const rows = [rowOf(offer.at), ...offer.paths.map((p) => rowOf(p.to))];
    const lo = Math.min(...rows), hi = Math.max(...rows);
    const vis = Math.max(4, Math.min(b.rows, hi - lo + 1));
    let top = Math.max(0, Math.min(b.rows - vis, lo - (hi - lo + 1 < vis ? (rowOf(offer.at) === lo ? 1 : 0) : 0)));
    if (hi > top + vis - 1) top = hi - vis + 1;
    m.view = { top, rows: vis };
    fit();
    const eggRow = rowOf(m.board.egg);
    const hint = $("mgEggHint");
    if (eggRow < top || eggRow > top + vis - 1) {
      hint.hidden = false;
      hint.textContent = `🥚 ${m.board.egg} ${eggRow > top ? "↓" : "↑"}`;
    } else hint.hidden = true;
  }

  function fit() {
    if (!m.board || !m.size) return;
    const b = m.board.board;
    const view = m.view || { top: 0, rows: b.rows };
    const avail = Math.max(240, $("mgBoard").clientWidth - 40);
    const scale = Math.min(1, avail / m.size.W);
    const visH = b.kind === "line" ? m.size.H : PAD * 2 + (view.rows - 1) * GY + 24;
    $("mgScale").style.transform = `scale(${scale})`;
    $("mgViewport").style.width = `${m.size.W * scale}px`;
    $("mgViewport").style.height = `${visH * scale}px`;
    $("mgWorld").style.transform = `translateY(${-view.top * GY}px)`;
  }

  function counter() {
    const total = Math.max(m.planned || 5, m.eaten + 1, 5);
    $("mgCounter").innerHTML = Array.from({ length: Math.min(total, 9) }, (_, i) => `<i class="${i < m.eaten ? "is-full" : ""}"></i>`).join("")
      + `<span>${m.eaten}/${total}</span>`;
    $("mgCounter").setAttribute("aria-label", `${m.eaten} of ${total} fruits`);
  }

  // ---- the snake --------------------------------------------------------------------------------
  function along(trail, dist) {
    // the point `dist` px back from the head along the trail
    let left = dist;
    for (let i = trail.length - 1; i > 0; i--) {
      const a = trail[i], b = trail[i - 1];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      if (d >= left) { const f = left / (d || 1); return { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f }; }
      left -= d;
    }
    return trail[0];
  }

  function renderSnake(newTail) {
    const tr = m.trail;
    const head = tr[tr.length - 1];
    const n = m.bodyLen;
    let body = "";
    for (let i = n; i >= 1; i--) { // tail first, so the segments near the head lie on top
      const p = along(tr, i * SEG);
      const r = 12 + (5 * (n - i)) / Math.max(1, n - 1);
      const col = i % 2 ? "var(--snake-a)" : "var(--snake-b)";
      body += `<circle cx="${(p.x + 2).toFixed(1)}" cy="${(p.y + 3).toFixed(1)}" r="${r.toFixed(1)}" fill="rgba(0,0,0,.11)"/>
        <circle class="kz-seg-c${newTail && i === n ? " is-new" : ""}" style="animation-delay:${(i * 0.12).toFixed(2)}s" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${r.toFixed(1)}" fill="${col}"/>`;
    }
    const prev = along(tr, 6);
    const dir = Math.atan2(head.y - prev.y, head.x - prev.x);
    const flip = Math.cos(dir) < -0.2 ? -1 : 1;
    const look = m.look || { x: 0, y: 0 };
    $("mgSnake").innerHTML = `${body}<g class="kz-head-g" id="mgHead" transform="translate(${head.x.toFixed(1)} ${head.y.toFixed(1)})">
      <circle cx="2" cy="3" r="27" fill="rgba(0,0,0,.11)"/>
      <circle class="kz-headc" r="27" fill="var(--snake-b)"/>
      <g transform="scale(${flip} 1)"><path class="kz-tongue" d="M26 6 L42 6 M42 6 L49 1 M42 6 L49 11" stroke="var(--tongue)" stroke-width="3.2" stroke-linecap="round" fill="none"/></g>
      <circle cx="-9" cy="-8" r="9" fill="#fff" stroke="var(--ink)" stroke-width="1.5"/><circle cx="10" cy="-8" r="9" fill="#fff" stroke="var(--ink)" stroke-width="1.5"/>
      <g class="kz-pupils" style="transform:translate(${look.x}px,${look.y}px)"><circle cx="-9" cy="-8" r="4.5" fill="var(--ink)"/><circle cx="10" cy="-8" r="4.5" fill="var(--ink)"/></g>
      <path class="kz-lid" d="M-18 -8 a9 9 0 0 1 18 0z M1 -8 a9 9 0 0 1 18 0z" fill="var(--snake-b)"/>
      <path d="M-9 8 q9 8 18 0" stroke="var(--ink)" stroke-width="2.5" fill="none" stroke-linecap="round"/></g>`;
  }

  // the eyes look from fruit to fruit while the child thinks
  function startEyes() {
    clearInterval(m.eyeTimer);
    let k = 0;
    m.eyeTimer = setInterval(() => {
      if (!m.offer || !m.trail.length || m.anim) return;
      const head = m.trail[m.trail.length - 1];
      const p = m.offer.paths[k++ % m.offer.paths.length];
      const b = pos(p.to);
      const d = Math.hypot(b.x - head.x, b.y - head.y) || 1;
      m.look = { x: ((b.x - head.x) / d) * 3.5, y: ((b.y - head.y) / d) * 3 };
      const pupils = document.querySelector("#mgHead .kz-pupils");
      if (pupils) pupils.style.transform = `translate(${m.look.x}px,${m.look.y}px)`;
    }, 2500);
  }

  function sample(p) {
    const g = geom(p, m.offer ? m.offer.paths.findIndex((q) => q.id === p.path_id) : 0);
    const pts = [];
    for (let i = 1; i <= 40; i++) {
      const u = i / 40;
      pts.push({ x: (1 - u) * (1 - u) * g.a.x + 2 * (1 - u) * u * g.c.x + u * u * g.b.x, y: (1 - u) * (1 - u) * g.a.y + 2 * (1 - u) * u * g.c.y + u * u * g.b.y });
    }
    return pts;
  }

  function moveSnake(msg) {
    return new Promise((resolve) => {
      const pid = msg.path_id;
      const fruit = $(`fruit-${m.offerN}-${pid}`);
      const pathEl = `path-${m.offerN}-${pid}`;
      document.querySelectorAll(".kz-fruit").forEach((f) => { if (f !== fruit) f.classList.add("is-gone"); });
      document.querySelectorAll(".kz-badge").forEach((b) => b.remove());
      document.querySelectorAll(".kz-path").forEach((p) => { if (p.id !== pathEl) p.remove(); });
      pickPath(pid);
      const pts = sample({ from: msg.from, to: msg.to, path_id: pid });
      const dots = Math.max(1, msg.via ? msg.via.length + 1 : Math.abs(msg.to - msg.from));
      const dur = reduceMotion.matches ? 0 : Math.min(1400, Math.max(380, 120 * dots));
      const base = m.trail.slice();
      const t0 = performance.now();
      const finish = () => {
        m.anim = null;
        m.trail = base.concat(pts).slice(-600);
        m.visited.push(msg.to);
        m.eaten += 1;
        m.bodyLen += 1;
        if (fruit) {
          fruit.classList.add("is-flipped"); // the number it was hiding
          setTimeout(() => fruit.classList.add("is-eaten"), 650);
          setTimeout(() => fruit.remove(), 1300);
        }
        sfx.crunch();
        renderSnake(true);
        labelDots();
        counter();
        $(pathEl)?.remove();
        setTimeout(resolve, reduceMotion.matches ? 0 : 450); // a moment to see the number before the next paths

      };
      if (!dur) { finish(); return; }
      const step = (now) => {
        const u = Math.min(1, (now - t0) / dur);
        const e = u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2;
        const k = Math.max(1, Math.round(e * pts.length));
        m.trail = base.concat(pts.slice(0, k));
        renderSnake(false);
        if (u < 1) m.anim = requestAnimationFrame(step); else finish();
      };
      m.anim = requestAnimationFrame(step);
    });
  }

  function yawn() {
    sfx.yawn();
    const h = $("mgHead");
    if (!h) return;
    h.classList.remove("is-yawn");
    void h.getBBox();
    h.classList.add("is-yawn");
    setTimeout(() => h.classList.remove("is-yawn"), 600);
  }

  function lookAround() {
    const h = $("mgHead");
    if (h) { h.classList.add("is-look"); setTimeout(() => h.classList.remove("is-look"), 3300); }
  }

  // help step 3: the path's dots light up one hop at a time, in time with Mynah counting
  function showPath(msg) {
    pickPath(msg.path_id);
    const hops = (msg.hops || []).slice();
    if (msg.reveal) {
      const p = m.offer && m.offer.paths.find((q) => q.id === msg.path_id);
      if (p) hops.push(p.to);
    }
    hops.forEach((x, i) => setTimeout(() => {
      const g = $(`d${x}`);
      if (g) { g.classList.remove("is-hidden"); g.classList.add("is-lit"); sfx.tick(); }
    }, 1600 + i * 650));
  }

  function goal(msg) {
    const egg = $("mgEggShape");
    sfx.hatch();
    addStars(msg.level, 1);
    if (!egg) return;
    // the snake is on the egg's dot: lift the egg beside its head, on top, so the hatching shows
    const g = $("mgEgg"), e = pos(msg.at != null ? msg.at : m.board.egg);
    g.setAttribute("transform", `translate(${e.x + 44} ${e.y - 40}) scale(1.5)`);
    g.parentNode.appendChild(g);
    if (reduceMotion.matches) { egg.classList.add("is-cracked", "is-hatched"); $("mgBaby")?.classList.add("is-out"); return; }
    egg.classList.add("is-wobble");
    setTimeout(() => egg.classList.add("is-cracked"), 900);
    setTimeout(() => { egg.classList.add("is-hatched"); $("mgBaby")?.classList.add("is-out"); confetti(); }, 1500);
  }

  function confetti() {
    if (reduceMotion.matches) return;
    const layer = $("mgBoard");
    const cols = Object.values(FRUIT_COLOR).concat(["#FFD166", "#F4C7A1", "#9AD0B0"]);
    for (let i = 0; i < 46; i++) {
      const c = document.createElement("span");
      c.className = "kz-confetti";
      c.style.cssText = `left:${10 + Math.random() * 80}%;top:${10 + Math.random() * 20}%;background:${cols[i % cols.length]};--dx:${(Math.random() - 0.5) * 260}px;--dy:${200 + Math.random() * 260}px;--rot:${(Math.random() - 0.5) * 720}deg;--t:${1.2 + Math.random()}s`;
      layer.appendChild(c);
      setTimeout(() => c.remove(), 2600);
    }
  }

  // =====================================================================================
  // ending, summary
  // =====================================================================================
  function onSummary(s) {
    m.summary = { s, lang: m.lang, level: m.level };
    const go = () => {
      if (m.playing || m.queue.length) { setTimeout(go, 250); return; }
      setTimeout(() => { if (m.summary && location.hash.startsWith("#/maths/play")) location.hash = "#/maths/done"; }, 600);
    };
    go();
  }

  function stopGame() {
    if (m.ws) { try { m.ws.send(JSON.stringify({ type: "stop" })); } catch (e) { /* closed */ } }
    endGame();
  }

  function endGame() {
    m.running = false;
    m.ready = false;
    stopAudio(false);
    VoiceLoop.stop();
    VoiceIn.stop();
    clearInterval(m.eyeTimer);
    clearInterval(m.beakTimer);
    if (m.anim) cancelAnimationFrame(m.anim);
    m.anim = null;
    const ws = m.ws;
    m.ws = null;
    if (app.ws === ws) app.ws = null;
    if (ws) setTimeout(() => { try { ws.close(); } catch (e) { /* closed */ } }, 400);
    dock("idle", "Start");
  }

  function leave(arg) {
    if (arg === "play") return;
    if (m.running) stopGame();
  }

  function done() {
    theme(true);
    if (!m.summary) { location.replace("#/maths"); return; }
    const { s, lang } = m.summary;
    const L = H(lang);
    $("mdTitle").textContent = (T[lang] || T["en-IN"]).done;
    $("mdTitle").lang = L;
    const mins = Math.floor(s.seconds / 60), secs = Math.round(s.seconds % 60);
    const starRow = "★".repeat(Math.min(12, s.stars)) || "☆";
    const practise = s.practise_next || [];
    $("mdKid").innerHTML = `
      <div class="md-stars" aria-label="${s.stars} stars">${starRow}</div>
      <div class="md-stats">
        <div class="md-stat"><b>${s.eggs}</b><span>Golden eggs reached</span></div>
        <div class="md-stat"><b>${s.fruits}</b><span>Fruits eaten</span></div>
        <div class="md-stat"><b>${s.first_try}</b><span>Right the first time</span></div>
        <div class="md-stat"><b>${s.counting_on}</b><span>Counted on aloud</span></div>
      </div>
      <h3 class="md-h">Fast facts</h3>
      <div class="md-chips">${(s.fast_facts || []).map((f) => `<span class="md-chip">${esc(f)}</span>`).join("") || `<span class="kz-note">Keep playing to find your fast facts!</span>`}</div>
      <h3 class="md-h">Practise next time</h3>
      <div class="md-chips">${practise.map((f, i) => `<button class="md-chip" data-i="${i}" aria-label="Hear ${esc(f.fact)}">🔊 ${esc(f.fact)}</button>`).join("") || `<span class="kz-note">Nothing to practise. Lovely!</span>`}</div>
      <div class="md-actions">
        <a class="kz-btn kz-btn--big" href="#/maths/play/${s.level}">${(T[lang] || T["en-IN"]).play}</a>
        <a class="kz-btn" href="#/maths">${(T[lang] || T["en-IN"]).picker}</a>
        <a class="kz-btn" href="#/">Home</a>
      </div>`;
    const facts = [
      ["Level", `${s.level} (${LEVEL_GRADE[s.level]})${s.levels_played && s.levels_played.length > 1 ? `, played ${s.levels_played.join(", ")}` : ""}`],
      ["Language", LANGS[lang] ? LANGS[lang].en : lang],
      ["Time", `${mins ? `${mins} min ` : ""}${secs} s`],
      ["Questions answered", s.questions],
      ["Right on the first try", `${s.first_try} (${s.first_try_pct}%)`],
      ["Median answer time", s.median_answer_s != null ? `${s.median_answer_s} s` : "–"],
      ["Strong at", (s.strong_tags || []).map(tagName).join(", ") || "–"],
      ["Times Mynah helped", s.helped],
      ["Golden eggs", s.eggs],
    ];
    const unsure = (s.unsure || []).filter((u) => u.heard);
    $("mdParent").innerHTML = `<h2 class="md-h">For parents</h2>
      <dl class="md-facts">${facts.map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(String(v))}</dd></div>`).join("")}</dl>
      <h3 class="md-h">Practise next</h3>
      <p>${practise.length ? practise.map((f) => `${esc(f.fact)} = ${f.answer} <span class="kz-note">(${tagName(f.tag)})</span>`).join("<br>") : "No facts needed help after three tries."}</p>
      <h3 class="md-h">Mynah wasn't sure</h3>
      <p>${unsure.length ? unsure.map((u) => `Heard <span lang="${L}">“${esc(u.heard)}”</span>${u.target != null ? `, the answer was ${u.target}: she asked again rather than mark it` : ", and could not tell what it was"}`).join("<br>") : "Nothing: every answer was heard clearly."}</p>`;
    $("mdKid").querySelectorAll("[data-i]").forEach((b) => {
      b.onclick = async () => {
        const f = practise[+b.dataset.i];
        try {
          await ensureAudio();
          const q = new URLSearchParams({ n: f.from, tag: f.op.tag, step: f.op.n, times: f.op.times || 1 });
          const { clips } = await (await fetch(`/api/maths/say/${lang}/fact?${q}`)).json();
          for (const c of clips) await playClip(c);
        } catch (e) { /* audio blocked */ }
      };
    });
  }

  function tagName(tag) {
    return { add_small: "adding small numbers", add_10: "adding 10", sub_small: "taking away small numbers", sub_10: "taking away 10",
      add_9: "adding 9", add_11: "adding 11", cross_ten: "crossing a ten", double: "doubles", mul_2: "×2", mul_3: "×3", mul_5: "×5",
      half: "halves", skip_n: "skip counting" }[tag] || tag;
  }

  // =====================================================================================
  // wiring
  // =====================================================================================
  function init() {
    if ($("modeArtRead")) $("modeArtRead").innerHTML = bookArt();
    if ($("modeArtMaths")) $("modeArtMaths").innerHTML = snakeOnDot();
    $("mathsLangs").onclick = (e) => {
      const b = e.target.closest("[data-lang]");
      if (!b) return;
      app.lang = b.dataset.lang;
      storeSet(STORE.lang, app.lang);
      m.lang = app.lang;
      theme(true);
      picker();
    };
    $("levelGrid").onclick = (e) => {
      if (e.target.closest(".lv-play")) return;
      const c = e.target.closest("[data-level]");
      if (!c) return;
      m.picked = +c.dataset.level;
      picker();
      sayLevel(m.picked);
    };
    $("mgGo").onclick = () => startGame("mic");
    $("mgDemo").onclick = () => startGame("demo");
    $("mgBarge").onchange = () => { storeSet("mynah.maths.barge", $("mgBarge").checked ? "1" : "0"); VoiceLoop.allowBarge = $("mgBarge").checked; };
    $("mgSound").onclick = () => {
      m.sound = !m.sound;
      storeSet("mynah.maths.sound", m.sound ? "1" : "0");
      $("mgSound").setAttribute("aria-pressed", String(m.sound));
    };
    $("mgStop").onclick = () => { if (m.running) send({ type: "stop" }); };
    $("mgOrb").onclick = () => { // for grown-ups: pause or carry on. The child never needs it.
      if (!m.ready) return;
      send({ type: m.paused ? "resume" : "pause" });
      if (!m.paused) { m.paused = true; dock("paused", t("paused")); stopAudio(false); }
    };
    window.addEventListener("resize", () => { if (m.board) fit(); });
    requestAnimationFrame(levelLoop);
  }
  document.addEventListener("DOMContentLoaded", init);

  return { picker, play, done, leave, theme, MATHS_SAY_UI, _m: m };
})();
