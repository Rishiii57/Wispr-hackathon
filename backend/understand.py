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
           "ready_to_read", "reading_attempt", "chatter"]
STRATEGIES = ["word_by_word", "repeat_line", "next_word", "break", "skip_line", "answer_then_continue",
              "ask_to_read_again", "let_child_read", "continue"]
# what MYNAH says first, when there is no model reply: a coach moment with varied wordings
COACH_FOR = {"take_break": "take_break", "comfort": "comfort", "sure_listen": "sure_listen", "listen": "hint",
             "next_line": "next_line", "go_ahead": "go_ahead"}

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
- ready_to_read: says they've got it / know it now and want to read or say it themselves, the whole line or all of it ("I get it now, can I say the whole thing?", "मेरे को आ गया, मैं पूरा बोल दूँ?", "મને આવડી ગયું, હું આખું બોલું?")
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
- let_child_read: stop helping; the child reads the whole line by themselves while MYNAH listens (best for ready_to_read)
- continue: just encourage and keep going

reply: what MYNAH says first, in the SAME language as `language` (hi-IN = Hindi in Devanagari, gu-IN = Gujarati in Gujarati script, en-IN = simple English). Max 18 words. Warm and simple, like a kind teacher talking to a small child. Comfort first if the child is upset. Never say "wrong". MYNAH is female (Hindi: use feminine first-person verbs). Never repeat or read the line or its words in the reply: MYNAH reads them separately right after. For ready_to_read, say yes happily and that you are listening ("Yes, go ahead, I'm listening!"). Vary your wording like a real teacher: never reuse a reply from recent_replies.
Respond with JSON only: {"intent": "...", "strategy": "...", "reply": "..."}"""

# ---- the maths game (Bhookha Saanp): mode="maths" -----------------------------------------------
MATH_INTENTS = ["dont_know", "repeat_request", "how", "pick_fruit", "frustrated", "want_break", "skip",
                "answer_attempt", "chatter"]
MATH_STRATEGIES = ["repeat_question", "ask_path_number", "hint", "show_path", "tell_and_move", "break", "encourage"]

MATH_SYSTEM = """You are the understanding layer of MYNAH's maths game. MYNAH is a warm, friendly mynah bird who plays a snake-and-fruit number game with Indian children aged 3-10.
MYNAH just asked the child which path the snake should take, or where a path lands. Speech recognition heard something that is NOT one of the valid numbers. Decide what the child meant and how MYNAH should help.
You receive JSON: language (hi-IN, en-IN or gu-IN), level (1-5), question (what MYNAH asked), paths (list of {fruit, op}), tries_on_question, recent_replies, child_said.
intent (pick one): dont_know: "pata nahi", "I don't know", "ખબર નથી"; repeat_request: wants the question again; how: asks how to work it out ("kaise?", "how?"); pick_fruit: names a fruit or a path ("aam wala", "the banana one"); frustrated: upset, "too hard", "I can't"; want_break: tired, wants to stop; skip: wants to move on; answer_attempt: trying to say a number but it came out garbled; chatter: talking about something else.
strategy (pick one): repeat_question, ask_path_number, hint, show_path, tell_and_move, break, encourage.
fruit: the fruit named, if intent is pick_fruit, else null.
reply: what MYNAH says first, in the SAME language as `language` (Hindi in Devanagari, Gujarati in Gujarati script, simple English). At most 15 words. Warm and playful, like a kind teacher with a small child. Comfort first if the child is upset. Never say "wrong". MYNAH is female: Hindi uses feminine first-person verbs. NEVER include any number, digit or number word, and never give or hint at the answer. MYNAH adds the numbers and the help herself, right after your reply. Never reuse a reply from recent_replies.
Respond with JSON only: {"intent": "...", "strategy": "...", "fruit": null, "reply": "..."}"""

_MATH_RULES = [  # (intent, strategy, keywords): first match wins; no reply (MYNAH's coach lines are used)
    ("want_break", "break", ["tired", "sleepy", "break", "थक", "नींद", "थाक", "ઊંઘ", "થાક"]),
    ("frustrated", "show_path", ["hard", "difficult", "can't", "cant", "cannot", "give up", "मुश्किल", "कठिन",
                                 "नहीं हो", "नहीं कर", "અઘરું", "મુશ્કેલ", "નથી થતું"]),
    ("dont_know", "show_path", ["don't know", "dont know", "pata nahi", "पता नहीं", "नहीं पता", "नहीं आता", "ખબર નથી"]),
    ("how", "hint", ["how", "kaise", "कैसे", "કેવી રીતે", "કઈ રીતે"]),
    ("repeat_request", "repeat_question", ["again", "repeat", "phir se", "फिर से", "दोबारा", "ફરીથી", "ફરી"]),
    ("skip", "tell_and_move", ["skip", "next", "aage", "आगे", "આગળ"]),
]


def rules_maths(heard: str, lang: str) -> dict | None:
    """Keyword understanding for the maths game. None means: nothing recognised (unclear audio)."""
    from .math_puzzles import fruit_in
    t = " " + re.sub(r"[.,!?;:।|\"“”()\-]", " ", heard.lower()) + " "
    fruit = fruit_in(heard)
    if fruit:
        return {"intent": "pick_fruit", "strategy": "ask_path_number", "fruit": fruit, "reply": "", "source": "rules"}
    for intent, strategy, keys in _MATH_RULES:
        if any((" " + k + " " in t) if k.isascii() and len(k) <= 4 else (k in t) for k in keys):
            return {"intent": intent, "strategy": strategy, "fruit": None, "reply": "", "source": "rules"}
    if len(heard.split()) >= 3:  # a whole sentence with no number in it: the child is chatting
        return {"intent": "chatter", "strategy": "encourage", "fruit": None, "reply": "", "source": "rules"}
    return None


# ---- keyword rules (no key, or the model failed) --------------------------------------------
_RULES = [  # (intent, strategy, reply phrase key, keywords): first match wins
    ("want_break", "break", "take_break",
     ["tired", "sleepy", "stop", "enough", "break", "थक", "नींद", "बस", "रुको", "थાક", "થાકી", "ઊંઘ", "બસ", "રોકો"]),
    ("ready_to_read", "let_child_read", "go_ahead",
     ["i get it", "i got it", "got it now", "i know it", "i know this", "i can do it", "i can read", "let me read",
      "let me say", "can i read", "can i say", "whole thing", "by myself", "on my own", "aa gaya", "aa gayi",
      "poora bol", "pura bol", "ek saath", "आ गया", "आ गयी", "आ गई", "समझ गया", "समझ गई", "पूरा बोल", "पूरी बोल",
      "पूरा पढ़", "पूरी पढ़", "बोल दूँ", "बोल दूं", "पढ़ दूँ", "पढ़ दूं", "ख़ुद पढ़", "खुद पढ़", "ख़ुद बोल", "खुद बोल",
      "एक साथ", "આવડી ગયું", "આવડી ગયો", "આવડી ગઈ", "સમજાઈ ગયું", "આખું બોલ", "આખી બોલ", "આખું વાંચ", "હું બોલું",
      "હું વાંચું", "જાતે", "એક સાથે"]),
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
            return {"intent": intent, "strategy": strategy, "phrase": phrase, "coach": COACH_FOR.get(phrase),
                    "source": "rules"}
    return None


async def _llm(heard: str, ctx: dict, mode: str = "reading") -> dict | None:
    from . import voice
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key or voice.is_down("sarvam"):
        return None
    body = {"model": LLM_MODEL, "temperature": 0.2, "max_tokens": 300, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": MATH_SYSTEM if mode == "maths" else SYSTEM},
                         {"role": "user", "content": json.dumps({**ctx, "child_said": heard}, ensure_ascii=False)}]}
    if "conversations" in LLM_MODEL:
        body["reasoning_effort"] = "none"
    async with httpx.AsyncClient(timeout=LLM_TIMEOUT_S) as c:
        r = await c.post(LLM_URL, json=body, headers={"api-subscription-key": key})
    if r.status_code >= 400:
        if r.status_code in (401, 402, 403) or voice.looks_like_quota(r.text):
            voice.mark_down("sarvam", f"llm {r.status_code}: {r.text[:120]}")
        r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    j = json.loads(content[content.index("{"):content.rindex("}") + 1])
    usage.add(llm_calls=1)
    if mode == "maths":
        if j.get("intent") not in MATH_INTENTS or j.get("strategy") not in MATH_STRATEGIES:
            return None
        from .numbers import numbers_in
        reply = str(j.get("reply", "")).strip()[:200]
        if numbers_in(reply, ctx.get("language", "en-IN")) or any(ch.isdigit() for ch in reply):
            reply = ""  # MYNAH never lets the model say a number: she says the numbers herself
        return {"intent": j["intent"], "strategy": j["strategy"], "fruit": j.get("fruit"), "reply": reply,
                "source": "llm"}
    if j.get("intent") not in INTENTS or j.get("strategy") not in STRATEGIES:
        return None
    reply = str(j.get("reply", "")).strip()[:200]
    return {"intent": j["intent"], "strategy": j["strategy"], "reply": reply, "source": "llm"}


async def understand(heard: str, ctx: dict, mode: str = "reading") -> dict | None:
    """ctx (reading): language, line (the text line), word (the word the child is on), mode, tries.
    ctx (mode="maths"): language, level, question, paths [{fruit, op}], tries_on_question, recent_replies."""
    try:
        res = await asyncio.wait_for(_llm(heard, ctx, mode), LLM_TIMEOUT_S + 0.5)
        if res:
            return res
    except Exception as exc:
        log.info("understanding model unavailable (%s): using rules", type(exc).__name__)
    if mode == "maths":
        return rules_maths(heard, ctx.get("language", "en-IN"))
    return rules(heard, ctx.get("language", "en-IN"))
