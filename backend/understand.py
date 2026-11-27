"""MYNAH's understanding layer: what did the child mean when they said something that is not the text?

"I don't know this word", "please say it again", "this is too hard", "I'm tired", "what is a nest?"
are all things children say while reading aloud. A speech model writes them down; this module
decides what the child meant (intent), how MYNAH should help (strategy), and a short, warm reply in
the child's language.

With a Sarvam key it asks Sarvam's sarvam-105b-conversations model (about 0.4 s). With no key, or
if the model is slow or fails, simple keyword rules in English, Hindi and Gujarati take over, with
ready-made replies from phrases.py, so the keyless app still understands the common cases.
"""
import asyncio
import json
import logging
import os
import re

import httpx

from .gnani import usage

log = logging.getLogger("tutor.understand")

LLM_URL = "https://api.sarvam.ai/v2/chat/completions"
LLM_MODEL = os.environ.get("SARVAM_LLM_MODEL", "sarvam-105b-conversations")
LLM_TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S", "2.5"))

INTENTS = ["frustrated", "dont_know", "repeat_request", "help_word", "want_break", "skip", "question",
           "reading_attempt", "chatter"]
STRATEGIES = ["word_by_word", "repeat_line", "next_word", "break", "skip_line", "answer_then_continue",
              "ask_to_read_again", "continue"]

SYSTEM = """You are the understanding layer of MYNAH, a warm reading tutor (a friendly mynah bird) for Indian children aged 3-10.
A child is reading a text aloud. Speech recognition heard the child say something that does NOT match the text.
Decide what the child meant and how MYNAH should respond.

intent (pick one):
- frustrated: upset, "this is hard", "I can't", crying, "I give up", "I'm bad at this"
- dont_know: "I don't know this word", "how do I say it", "what is this word"
- repeat_request: "say it again", "please repeat", "once more", "I didn't hear"
- help_word: asks for the next word or for help
- want_break: tired, wants to stop
- skip: wants to skip this line
- question: asks something about the story or what a word means
- reading_attempt: it is the child trying to read the line (garbled or mispronounced words of the text)
- chatter: talking about something else

strategy (pick one):
- word_by_word: MYNAH says the line one word at a time, the child repeats each, then they build it back to the whole line (best when the child is stuck, frustrated or doesn't know)
- repeat_line: MYNAH reads the line again, the child repeats it
- next_word: MYNAH says just the next word
- break: pause
- skip_line: move to the next line
- answer_then_continue: answer briefly, then invite the child to keep reading
- ask_to_read_again: gently ask the child to read the line again
- continue: just encourage and keep going

reply: what MYNAH says first, in the SAME language as `language` (hi-IN = Hindi in Devanagari, gu-IN = Gujarati in Gujarati script, en-IN = simple English). Max 18 words. Warm and simple, like a kind teacher talking to a small child. Comfort first if the child is upset. Never say "wrong". MYNAH is female (Hindi: use feminine first-person verbs). Never repeat or read the line or its words in the reply: MYNAH reads them separately right after.
Respond with JSON only: {"intent": "...", "strategy": "...", "reply": "..."}"""

# ---- keyword rules (no key, or the model failed) --------------------------------------------
_RULES = [  # (intent, strategy, reply phrase key, keywords): first match wins
    ("want_break", "break", "take_break",
     ["tired", "sleepy", "stop", "enough", "break", "थक", "नींद", "बस", "रुको", "थાક", "થાકી", "ઊંઘ", "બસ", "રોકો"]),
    ("frustrated", "word_by_word", "comfort",
     ["hard", "difficult", "can't", "cant", "cannot", "give up", "bad at", "boring", "मुश्किल", "कठिन", "नहीं हो",
      "नहीं कर", "नहीं पढ़", "रोना", "અઘરું", "મુશ્કેલ", "નહીં થાય", "નથી થતું", "નહીં વંચાય", "રડવું"]),
    ("dont_know", "word_by_word", "comfort",
     ["don't know", "dont know", "do not know", "what is this", "how to say", "how do i", "नहीं आता", "नहीं आती",
      "पता नहीं", "नहीं मालूम", "कैसे बोल", "कैसे पढ़", "क्या है ये", "નથી આવડતું", "નથી આવડતો", "ખબર નથી",
      "કેવી રીતે", "આ શું છે"]),
    ("repeat_request", "repeat_line", "sure_listen",
     ["again", "repeat", "once more", "didn't hear", "didnt hear", "फिर से", "फिरसे", "दोबारा", "एक बार और",
      "फिर बोल", "सुनाई नहीं", "ફરીથી", "ફરી બોલ", "ફરી એક", "સંભળાયું નહીં"]),
    ("help_word", "next_word", "listen",
     ["help", "next word", "tell me", "मदद", "बताओ", "बता दो", "મદદ", "કહે ને", "કહી દે"]),
    ("skip", "skip_line", "next_line",
     ["skip", "next line", "आगे", "अगली", "છોડ", "આગળ"]),
]


def rules(heard: str, lang: str) -> dict | None:
    """Keyword understanding. None means: nothing recognised (treat as unclear audio)."""
    t = " " + re.sub(r"[.,!?;:।|\"“”()\-]", " ", heard.lower()) + " "
    for intent, strategy, phrase, keys in _RULES:
        if any((" " + k + " " in t) if k.isascii() and len(k) <= 4 else (k in t) for k in keys):
            return {"intent": intent, "strategy": strategy, "phrase": phrase, "source": "rules"}
    return None


async def _llm(heard: str, ctx: dict) -> dict | None:
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        return None
    body = {"model": LLM_MODEL, "temperature": 0.2, "max_tokens": 300, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": json.dumps({**ctx, "child_said": heard}, ensure_ascii=False)}]}
    if "conversations" in LLM_MODEL:
        body["reasoning_effort"] = "none"
    async with httpx.AsyncClient(timeout=LLM_TIMEOUT_S) as c:
        r = await c.post(LLM_URL, json=body, headers={"api-subscription-key": key})
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    j = json.loads(content[content.index("{"):content.rindex("}") + 1])
    usage.add(llm_calls=1)
    if j.get("intent") not in INTENTS or j.get("strategy") not in STRATEGIES:
        return None
    reply = str(j.get("reply", "")).strip()[:200]
    return {"intent": j["intent"], "strategy": j["strategy"], "reply": reply, "source": "llm"}


async def understand(heard: str, ctx: dict) -> dict | None:
    """ctx: language, line (the text line), word (the word the child is on), mode, tries."""
    try:
        res = await asyncio.wait_for(_llm(heard, ctx), LLM_TIMEOUT_S + 0.5)
        if res:
            return res
    except Exception as exc:
        log.info("understanding model unavailable (%s): using rules", type(exc).__name__)
    return rules(heard, ctx.get("language", "en-IN"))
