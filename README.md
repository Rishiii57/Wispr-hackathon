# MYNAH: a voice reading tutor for Indian children

**Wispr × Scaler "Build for Bharat", Round 2 · Theme: Inclusive education · Team Vani AI**

Only 23.4% of Class 3 children in India can read a Class 2 text (ASER 2024). Children learn to read by reading aloud to someone who listens and corrects them, but teachers can't listen to every child every day, and many parents can't help with reading, especially in a second or third language.

**MYNAH is that listener.** A child from Nursery to Class 5 picks a poem or passage and reads it aloud in **Gujarati, Hindi or English**. MYNAH follows along word by word, helps when the child is stuck, corrects misreadings like a patient teacher, cheers them on, and gives parents and teachers a report of the words that were hard.

The whole product is used by voice. Young children can't type, the skill being taught is reading aloud, and a parent who can't read can still sit beside the child and let MYNAH teach.

## Quick start (no API keys needed)

```bash
docker compose up
```

Open **http://localhost:8000** in **Chrome or Edge**, pick a language and a text, press the big microphone and read aloud.

- **With no keys**, the browser's own speech recognition listens, and MYNAH's voice comes from about 1,650 clips shipped in `cache/tts`, recorded with her real Sarvam voice.
- **With a Sarvam key**, MYNAH listens with Sarvam's Indian-language speech model and can say anything live. Copy `.env.example` to `.env` and add `SARVAM_API_KEY`.
- **No microphone?** Press **Demo reader**. A synthetic child voice (never a real child) reads, makes a mistake, gets stuck, says "I don't know this word", and MYNAH teaches it. This works without keys too.

Without Docker, see [SETUP.md](SETUP.md) (Python 3.10+, about 10 minutes).

## What a reading session looks like

1. **Pick a text.** 25 texts: 13 traditional rhymes for Nursery, LKG and UKG, and 12 poems and passages for Classes 1 to 4, across the three languages. The library shows the easiest first.
2. **MYNAH says hello.** For older children she names the text and says "your turn". For the youngest she reads each line first and the child says it after her (echo reading).
3. **The child reads; MYNAH follows.** The word the child is on lights up as they say it. A child who reads several lines, or the whole poem, in one breath is followed to wherever they stop. MYNAH never sends them back to a line they have already read.
4. **Stuck?** After a pause that adapts to the child's own thinking time, MYNAH gives the next two or three words. Still stuck: she goes one word at a time and builds back up to the whole line. Silence is never a mistake. Word by word is never a fixed script: a child who says more than the step is followed. Reading on to the end of the line ends word by word; stopping part-way picks it up from the word where they stopped.
5. **A wrong or skipped word?** MYNAH says it correctly together with the two words before it, and the child restarts from there. If the child has already read on past the line, she waits until they stop, fixes that word ("Lovely reading! Just one little fix: …"), and then they carry on from where they stopped. The second time, she slows down to one word at a time. After three tries she moves on and keeps the word for later.
6. **Lots of mistakes in one line?** MYNAH reads the whole line first, then the child reads it.
7. **End of the text.** MYNAH practises the tricky words one by one, then the child reads the whole text again.
8. **The report.** Words read alone, words MYNAH helped with, the words to practise (tap one to hear it), reading speed in words correct per minute, and a list of words MYNAH wasn't sure about, for a teacher to check.

**The child can talk to MYNAH**, in any of the three languages:

| The child says | MYNAH does |
|---|---|
| "phir se", "again", "ફરીથી" | reads the line again, then the child |
| "help", "madad", "મદદ" | gives the next words straight away |
| "next", "aage", "આગળ" | moves to the next line (kept for later) |
| "I'm tired", "bas", "થાકી ગયો" | takes a break; "chalo" or "let's go" resumes |
| "I've got it, can I say the whole thing?", "मेरे को आ गया, मैं पूरा बोल दूँ?", "મને આવડી ગયું, હું આખું બોલું?" | "Yes, go ahead, I'm listening!" (a different wording each time), then she stops helping and lets the child read it themselves |
| "I don't know this word", "it's too hard", "what is a nest?" | understands what the child means, answers warmly, and picks the right kind of help |

MYNAH's answers vary like a real teacher's: the Sarvam model is told its recent replies so it never repeats one, and without a key each kind of answer has several wordings.

## Maths with Mynah: Bhookha Saanp (the Hungry Snake)

The second game on the home screen. A snake sits on a board of numbered dots. Two or three dotted paths leave its dot, each with an operation badge ("+10", "−3", "×3") and a fruit that hides where the path lands. **The child steers by saying the landing number of the path they choose.** The answer is the joystick: the snake slides along the path, eats the fruit and grows, and after 5 or 6 moves a golden egg hatches.

- **Hands-free.** One tap on Start (browsers need it for sound and the mic), then the whole session is a conversation: Mynah asks, the mic opens by itself, the child answers, and Mynah praises and asks the next question in the same breath. A voice detector on the page streams audio only while the child is talking, and the child may talk over Mynah (she stops at once).
- **Five boards, easiest first:** a line of 10 stones (+1, +2) for Nursery to UKG; 1-20 (+1..+5, −1..−3) for Class 1; the hundred board (+1, +2, +5, ±10) for Class 2, where only visited dots and the tens show their numbers; +9, +11, crossing tens and doubles for Class 3; ×2, ×3, ×5, ÷2 and skip counting for Classes 4-5.
- **Hearing a number** (`backend/numbers.py`): digits in three scripts, number words 0-200 in Hindi, English and Gujarati in any session, spelling variants and romanised forms ("taintees"). The last number said wins ("36 नहीं 38" is 38), and counting aloud ("24, 25, 26") is praised as counting on. Only the 2-3 numbers on screen count. A number that sounds like one of them (13/30, सत्रह/सत्तर, નવ/નેવું) gets "say it once more?", never a mistake, and sound-alike numbers are never offered together.
- **Never "wrong".** A sleepy yawn, then a help ladder of at most three tries: ask again slowly; a hint that fits the fact ("10 ahead means exactly one row down!"); then the path's dots light up while Mynah counts, she says the answer, and the fact is kept for "practise next time". "पता नहीं" goes straight to counting along, with the landing number left for the child to say.
- **Voice commands** in all three languages: "फिर से" (again), "मदद" (help), "रुको" (wait), "चलो" (carry on), "आसान वाला" / "मुश्किल वाला" (easier / harder), "बस" (finish). Quiet thinking gets "take your time" at 6 s, a hint at 12 s, "are you there?" at 25 s and a pause at 45 s; any speech wakes the game.
- **Adapts to the child:** three quick right answers on a kind of fact make the steps bigger, two helped answers make them smaller ("चलो, एक आसान वाला!"), and after three eggs at 80% fluent Mynah offers the bigger board.
- **The code does every sum.** The language model (Sarvam, `understand.py` maths mode) only works out what off-script speech meant and writes a short warm reply. It is told never to say a number, and a reply containing one is dropped.
- **Demo player:** a synthetic child that answers right, says "36 नहीं 38", counts aloud, says "पता नहीं", reaches the egg and says "बस". It runs with no microphone and no keys.
- **Report:** stars, eggs, fast facts, facts to practise (tap one to hear it), and for parents: first-try answers, median answer time, strong facts, times Mynah helped, and anything she wasn't sure she heard.

Code: `backend/math_puzzles.py` (seeded boards and paths), `backend/math_engine.py` (the voice loop, help ladder and adaptivity, clock-injected like the reading engine), `backend/math_coach.py` (Mynah's maths lines in three languages), `backend/math_demo.py`, `/ws/maths` in `backend/main.py`, and `frontend/maths.js`, `maths.css` (the Kaagaz paper look) and `voiceloop.js` (mic capture shared with reading, plus the voice detector). With no key Mynah's maths lines are joined from recorded pieces (`python -m backend.pregen --maths` records them; the browser's voice fills in until then).

## A teacher's voice, not a robot's

MYNAH never repeats one sentence all session. `backend/coach.py` holds about 27 moments she can speak in, each with 3 to 6 wordings per language, chosen so the same line never comes twice in a row. What she says depends on how the reading is going:

- **A fluent streak:** "Wow, you're reading so smoothly!" / "आज तो कमाल हो रहा है!"
- **Reading fast and correctly:** "वाह, इतना तेज़ और इतना साफ़!" MYNAH measures the child's reading speed against grade-level benchmarks (around the NIPUN Bharat and ASER fluency bands).
- **A comeback after a slip:** "देखा? हो गया ना!"
- **Where we are:** "Halfway there!", "બસ થોડું જ બાકી!", "बस थोड़ा सा और!", "Last line!"
- **Slips:** the first slip gets "Almost! Listen:"; a second slip on the same line gets a slower, gentler "No hurry. Listen carefully:".
- **A child who is struggling** across several lines hears praise for every good line, to rebuild confidence.
- **The finish** fits the reading: proud of a fast, clean read, proud of the effort after a hard one.

**Her tone changes too.** Each moment has a tone (cheerful, warm, gentle or calm) that becomes Sarvam Bulbul's pace, pitch and expressiveness: brighter for praise, slower and softer for corrections.

**She doesn't talk over a child who is reading.** Praise between lines waits for a natural pause. A child who reads straight on without pausing still hears a quick one-word "वाह!" or "Super!", at most once every three lines.

## Listening carefully, correcting only when sure

Wrong feedback discourages a child, so MYNAH tells real misreadings apart from mistakes the speech model makes:

- **A different word** ("मिलते" for "खिलते", "bike" for "kite") is a misreading, and she corrects it.
- **A changed ending or vowel** (है / हैं, और / ओर, flower / flowers) is not accepted as the same word. If it could be the speech model mishearing (retroflex/dental, aspirated/plain, m/n, a nasal mark, vowel length), MYNAH asks once more without counting a mistake. Heard the same way again, she accepts it, says the word correctly once, and flags it for the teacher.
- **Word-by-word practice needs every word, in order.** A child who pauses between two words ("पीछे … एक") has the parts joined.
- **Noise, fillers ("umm", "अ"), quick self-corrections, and speech over MYNAH's own voice** never count as mistakes.

## Voice stack, and what happens if a service fails

| Job | Primary | Fallbacks |
|---|---|---|
| Hearing the child (speech-to-text) | **Sarvam Saaras v4** realtime streaming in *verbatim* mode, which writes what the child actually said, without auto-correcting a misreading. Word-by-word partial transcripts drive the live highlight. | Gnani Prisma v2.5 streaming → the browser's own speech recognition (no key) |
| MYNAH's voice (text-to-speech) | **Sarvam Bulbul v4** child-friendly voices (`nupur_en_kids`, `ritu_hi_kids`, `pooja_gu_conversational`), with a tone per moment | Gnani Timbre v3.0 → clips shipped in `cache/tts` → the browser's own voice |
| Understanding off-text speech | **Sarvam `sarvam-105b-conversations`** (~0.4 s): intent, kind of help, and a short warm reply in the child's language | Keyword rules in English, Hindi and Gujarati |

Providers are picked automatically from the keys present (`STT_PROVIDER` / `TTS_PROVIDER` can force one). Every clip is cached by text, voice and tone, so each line is paid for once.

**If a key runs out of credit mid-session**, MYNAH notices the first refusal, marks that provider unavailable for 10 minutes (`PROVIDER_DOWN_S`), and switches the live session to the next listener within about half a second: Sarvam, then Gnani, then the browser's own recognition. The child keeps reading. Her voice keeps coming from the clips already recorded, so a fallback costs no new credits and she sounds the same. A brief rate limit is only a pause: MYNAH backs off and retries.

## How it works

```
Browser mic ──16 kHz PCM──▶ FastAPI /ws/session ──▶ Sarvam / Gnani streaming STT  (or browser STT, text only)
                                  │  speech_start · partial · final transcript
                                  ▼
                 aligner ──▶ tutor (teaching state machine) ──▶ coach (what to say, which tone)
                 where is      stall · slip · re-check ·              │
                 the child?    commands · speed · round 2             ▼
Browser ◀── live highlight + state + MYNAH's clips ◀── Sarvam / Gnani TTS (disk cache)
```

- **`backend/tutor.py`**: the teaching engine, an explicit state machine with every rule in `TutorConfig` (`TutorConfig.mynah()` is the product's setting). It takes the clock as an input, so the same code runs live, in tests and in offline replay.
- **`backend/coach.py`**: MYNAH's varied wordings, tones and the rules for picking them.
- **`backend/aligner.py`, `backend/normalize.py`**: line up each transcript with the text. They handle re-reading, skips, fillers, words written together or apart, and spelling variants in Devanagari and Gujarati script. They also tell sound-alike speech-model confusions apart from real misreadings.
- **`backend/understand.py`**: what the child meant when they said something that isn't the text.
- **`backend/voice.py`**: the swappable speech providers behind one event format.
- **`backend/main.py`**: the FastAPI app. It runs the session socket, keeps API keys on the server, pre-fetches what MYNAH may say next, and limits sessions per user.
- **`frontend/`**: plain HTML, CSS and JavaScript with no build step. It holds the mic pipeline, the live word highlight, and MYNAH the mynah bird and every illustration drawn in SVG code. A playful cursor and confetti switch off for people who prefer less motion.
- **`content/*.json`**: the 25 texts, split into verses, lines and words.

## Testing

```bash
.venv/bin/python -m pytest -q          # 327 tests, no API calls
```

The tests cover the maths game (number words in three languages, the puzzle rules, the voice loop, help ladder, silence nudges, barge-in, commands, adaptivity and a full hands-free demo session), the matcher, every teaching rule, the coach's variety and timing, reading several lines in one breath, reading ahead during word by word, "can I read it myself?" in all three languages, and the leniency cases, for example "फूल मिलते हैं" must not pass for "फूल खिलते हैं".

```bash
.venv/bin/python -m eval.mynah_replay  # MYNAH's rules on recorded readings, no API calls
```

This replays real speech-model output (synthetic voices, never real children: clean readings, one wrong word, one skipped word, a long pause, and noisy stress tests) through MYNAH's rules:

| Readings | What we want | MYNAH |
|---|---|---|
| 24 clean readings | no correction | 23 quiet, 1 false alarm |
| 12 with a wrong word | caught | 10 caught |
| 12 with a skipped word | caught | 10 caught |
| 12 with a long mid-line pause | no correction | 11 quiet |
| 24 noisy stress tests (~10 dB noise plus hesitations) | few false alarms | 14 false alarms: noise is still the hardest case |

These recordings were made with the earlier Gnani speech model. `eval/RESULTS.md` has the original tutor's results on the same set (`python -m eval.replay`).

## Privacy and limits

- **No child's voice is stored.** Nothing about a session is written to disk unless `SAVE_SESSIONS=1` is set, for consenting testers only. With no key, audio isn't sent to MYNAH's server at all; the browser's built-in speech service handles it.
- **Sessions are capped** so a public link can't run up costs: 12 at once, 2 per address, 15 minutes each (`MAX_SESSIONS`, `MAX_SESSIONS_PER_IP`, `MAX_SESSION_S`).
- The microphone is muted while MYNAH speaks, so she never hears herself. MYNAH warns if the computer is blocking the microphone.

## Known limits

- **Tested with synthetic voices, not children yet.** Children's voices, accents and noisy rooms are harder for speech models, especially in Gujarati. The re-check-then-flag rule is there so a speech-model error doesn't discourage a child.
- **The speech model sometimes misses very short utterances.** In one test Sarvam missed about 1 in 5 identical 0.8-second clips. A backup detector on the page is the planned fix.
- **Words only, not pronunciation quality.** MYNAH judges the words the speech model writes down, not how they sounded.
- **Half-duplex.** Words a child says while MYNAH is talking are lost; they are forgiven, never marked wrong.
- The Hindi and Gujarati texts and MYNAH's lines are our own and should be reviewed by a native-speaking teacher.

## Settings

All optional; see `.env.example`.

| Variable | What it does |
|---|---|
| `SARVAM_API_KEY` | Sarvam speech recognition, voice and understanding (recommended) |
| `GNANI_API_KEY` | Gnani Prisma and Timbre, the alternative provider |
| `STT_PROVIDER`, `TTS_PROVIDER` | force a provider: `sarvam`, `gnani` or `browser` for listening; `sarvam`, `gnani` or `cache` for MYNAH's voice |
| `SARVAM_VOICE_EN`, `SARVAM_VOICE_HI`, `SARVAM_VOICE_GU` | MYNAH's voice per language |
| `MAX_SESSIONS`, `MAX_SESSIONS_PER_IP`, `MAX_SESSION_S` | session limits |
| `SAVE_SESSIONS`, `SAVE_AUDIO` | keep session logs (and audio) for consenting testers |

To regenerate MYNAH's shipped voice clips with your key: `python -m backend.pregen` (everything) or `python -m backend.pregen --coach-only` (just the coach's lines).

## Deploy

One service that needs WebSockets and HTTPS (browsers only give the microphone to secure pages), for example Render, Railway or Fly.io. `render.yaml` is a ready Render blueprint: set `SARVAM_API_KEY` in the dashboard, or leave it empty for the keyless mode.

```bash
docker build -t mynah . && docker run -p 8000:8000 -e SARVAM_API_KEY=... mynah
```
