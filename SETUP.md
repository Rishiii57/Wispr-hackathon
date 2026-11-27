# Run MYNAH on your own computer

About 10 minutes. Works on macOS, Windows and Linux. **No API key is needed** to start.

## Option A: Docker (one command)

Install Docker Desktop (https://www.docker.com/products/docker-desktop/) and start it. Then:

```bash
git clone https://github.com/Rishiii57/Wispr-hackathon.git
```

```bash
cd Wispr-hackathon
```

```bash
docker compose up
```

Open **http://localhost:8000** in Chrome or Edge. Press `Ctrl+C` to stop.

## Option B: Python

### 1. What you need

- **Python 3.10 or newer.** Check with `python3 --version` (macOS/Linux) or `py --version` (Windows). If it's missing, get it from https://www.python.org/downloads/. On Windows, tick **"Add python.exe to PATH"** in the installer.
- **Git.** Check with `git --version`, or get it from https://git-scm.com/downloads.
- **Chrome or Edge**, and a microphone. With no key, MYNAH uses the browser's built-in speech recognition, which Chrome and Edge have. A headset is best, so MYNAH's voice doesn't feed back into the mic.

### 2. Get the code

```bash
git clone https://github.com/Rishiii57/Wispr-hackathon.git
```

```bash
cd Wispr-hackathon
```

### 3. Install

**macOS / Linux**

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements-dev.txt
```

**Windows (PowerShell)**

```powershell
py -m venv .venv
```

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
```

### 4. Add a key (optional)

Skip this to run keyless. For the full experience (Sarvam's Indian-language speech recognition, and MYNAH able to say anything live), copy the example settings file:

```bash
cp .env.example .env
```

(Windows: `copy .env.example .env`.) Then open `.env` and fill in the key after the `=`, with no spaces or quotes:

```text
SARVAM_API_KEY=your-key-here
```

Get a key at https://dashboard.sarvam.ai. `.env` is listed in `.gitignore`, so git will never upload it. Never paste a key into any other file.

### 5. Check everything works (no API calls)

```bash
.venv/bin/python -m pytest -q
```

(Windows: `.venv\Scripts\python -m pytest -q`.) You should see `123 passed`.

### 6. Start the app

```bash
.venv/bin/uvicorn backend.main:app --port 8765
```

(Windows: `.venv\Scripts\uvicorn backend.main:app --port 8765`.) Leave that window open and go to **http://localhost:8765**. Press `Ctrl+C` to stop.

## Try it

1. Pick a language, then a text.
2. **Without a microphone:** press **Demo reader**. A synthetic child voice (not a real child) reads the text. You'll see the whole teaching loop:
   - the child stops mid-line and MYNAH gives the next words;
   - the child says "I don't know this word" and MYNAH comforts them and goes one word at a time;
   - a misread word, MYNAH saying it right and the child restarting two words back;
   - MYNAH's cheers along the way, the finish, and the report.
3. **With the microphone:** press the big microphone. The first time, the browser asks for permission: click **Allow**. Wait for MYNAH's greeting, then read aloud. Things to try:
   - read smoothly and quickly (MYNAH notices and cheers);
   - read two or three lines in one go, with one slip (MYNAH follows you, fixes the slip when you stop, then you carry on);
   - read a word wrong, for example "मिलते" for "खिलते" (MYNAH corrects it);
   - stop mid-line (MYNAH helps);
   - say "phir se", "help", "next" or "I'm tired";
   - when MYNAH goes word by word, say the whole line instead, or say "मेरे को आ गया, मैं पूरा बोल दूँ?" (MYNAH lets you read it yourself).
4. **Listen first** has MYNAH read the whole text aloud before you start.

The microphone only works on `localhost` or an `https://` address. Opening the app as `http://<some-ip>:8765` from another device will block it.

## Optional extras

**Re-score the tutor (no API calls):**

```bash
.venv/bin/python -m eval.mynah_replay
```

This replays the recorded synthetic readings through MYNAH's rules. `python -m eval.replay` scores the original tutor rules and rewrites `eval/RESULTS.md`.

**Keep session logs** for test rounds with consenting team members only (never record other children):

```bash
SAVE_SESSIONS=1 .venv/bin/uvicorn backend.main:app --port 8765
```

(Windows PowerShell: `$env:SAVE_SESSIONS="1"; .venv\Scripts\uvicorn backend.main:app --port 8765`.) Logs go to `cache/sessions/` and are never committed.

## Troubleshooting

| Problem | Fix |
|---|---|
| "This browser can't hear me" | Use Google Chrome or Microsoft Edge. Brave, Arc and Firefox block or lack the built-in speech recognition used when there is no key |
| The microphone doesn't work | Allow the mic in the browser's address-bar settings. On macOS, also check System Settings → Privacy & Security → Microphone for your browser |
| `Address already in use` | Something else uses the port. Use `--port 8766` and open http://localhost:8766 |
| "Could not reach the speech service" | Check the key in `.env` and your internet connection. A `401` in the terminal means the key is wrong |
| MYNAH stops following you, and the terminal says "unavailable … Credits exhausted" | That key is out of credit. MYNAH switches to the next listener by itself (Gnani, then the browser's own). Top up the key, or remove it from `.env` to run keyless. `http://localhost:8765/api/config` shows what is in use |
| MYNAH is slow the first time she says something new | With a key, she is creating that clip (about 1 s). After that it's cached in `cache/tts/` |
| `429 Too Many Requests` in the terminal | The provider's rate limit; the app retries by itself |
| No sound from MYNAH | Unmute the tab and click the page once (browsers block sound until you interact) |
| `docker compose` can't connect | Start Docker Desktop first, then run the command again |
| `pip` or `python` not found on Windows | Re-install Python with "Add python.exe to PATH" ticked, or use `py` instead of `python` |
