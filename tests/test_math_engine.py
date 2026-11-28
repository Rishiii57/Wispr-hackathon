"""The maths game's voice loop (backend/math_engine.py) on a simulated clock. No API calls."""
from dataclasses import replace

import pytest

from backend.math_engine import MathConfig, MathEngine, command_in
from backend.numbers import sound_alike
from tests.math_sim import Sim


def moves(sim, k=0):
    return [a for a in sim.since(k) if a["type"] == "move"]


def answer_right(sim, egg=True):
    k = sim.mark()
    sim.say(str(sim.target(egg)))
    return k


# ---- the loop ---------------------------------------------------------------------------------
def test_start_greets_draws_a_board_and_asks_in_one_breath():
    s = Sim()
    first = s.acts[0][1]
    assert first["type"] == "board" and first["offer"]["paths"] and first["egg"] != first["start"]
    say = s.acts[1][1]
    assert say["type"] == "say" and say["kind"] == "ask"
    sits = [p[1] for p in say["parts"]]
    assert sits[0] == "start" and sits[-1] == "ask_tail" and "path_first" in sits and "path_next" in sits


def test_mic_opens_by_itself_when_mynah_finishes():
    s = Sim().settle()
    assert "listen" in s.types() and s.e.turn == "listening"


def test_a_right_answer_shows_the_number_then_moves_with_grow_and_asks_the_next_question():
    s = Sim().settle()
    n, pid = s.target(), s.path()["id"]
    k = s.mark()
    s.say(str(n), settle=False)
    assert s.since(k)[-1] == {"type": "heard_number", "n": n, "path_id": pid}  # "33?" in the bubble
    s.settle()
    mv = moves(s, k)
    assert len(mv) == 1 and mv[0]["to"] == n and mv[0]["grow"] is True and mv[0]["path_id"] == pid
    say = [a for a in s.since(k) if a["type"] == "say"][0]
    sits = [p[1] for p in say["parts"]]
    assert sits[0] == "right" and say["parts"][0][3]["n"] == n and sits[-1] == "ask_tail"  # praise + next question
    assert "offer" in s.types(k) and s.e.fruits == 1


def test_the_loop_runs_five_questions_with_no_start_listening_input():
    s = Sim(level=3, seed=4).settle()
    for _ in range(5):
        assert s.e.turn == "listening"
        answer_right(s)
    assert s.e.fruits == 5 and s.types().count("listen") >= 5


def test_saying_the_number_in_words_or_in_another_language_works():
    s = Sim(level=2, lang="en-IN", seed=3).settle()
    from backend.normalize import _num_to_words  # "thirteen", "seventeen"
    n = s.target()
    k = s.mark()
    s.say(f"I think {_num_to_words(n)}")
    assert moves(s, k) and moves(s, k)[0]["to"] == n


def test_last_number_wins_36_nahi_38():
    s = Sim().settle()
    n = s.target()
    k = s.mark()
    s.say(f"{s.not_a_target()} नहीं {n}")
    assert moves(s, k)[0]["to"] == n


def test_no_while_the_number_shows_listens_again():
    s = Sim().settle()
    k = s.mark()
    s.say(str(s.target()), settle=False)
    s.say("नहीं", dur=0.3)
    assert not moves(s, k) and "confirm_no" in s.kinds(k)
    k = s.mark()
    s.say(str(s.target()))
    assert moves(s, k)


def test_counting_aloud_takes_the_last_number_and_praises_counting_on():
    s = Sim(level=2, seed=2).settle()
    p = next(p for p in s.offer["paths"] if p["op"]["sym"] == "+" and len(p["hops"]) >= 1) \
        if any(p["op"]["sym"] == "+" and p["hops"] for p in s.offer["paths"]) else s.path()
    count = list(range(p["from"] + 1, p["to"] + 1)) if p["to"] > p["from"] else list(range(p["from"] - 1, p["to"] - 1, -1))
    count = ([p["from"]] + count)[-3:] if len(count) < 3 else count
    k = s.mark()
    s.say(" ".join(map(str, count)), dur=2.0)
    assert moves(s, k)[0]["to"] == p["to"]
    assert "counting_on_praise" in s.sits(k) and s.e.counting_on == 1


def test_counting_aloud_in_two_breaths_is_not_cut_off():
    s = Sim(level=3, seed=5).settle()
    t = s.target()
    k = s.mark()
    s.say(f"{t - 3} {t - 2}", dur=1.0, settle=False)  # "24, 25..." then a breath
    s.wait(0.5)
    assert not moves(s, k) and not s.kinds(k)  # still waiting for the rest
    s.say(f"{t - 1} {t}", dur=1.0)
    assert moves(s, k)[0]["to"] == t


# ---- fruits and taps --------------------------------------------------------------------------
def test_saying_a_fruit_asks_for_that_paths_number():
    s = Sim(lang="hi-IN").settle()
    p = s.path(egg=False)
    from backend.math_puzzles import FRUIT_NAMES
    k = s.mark()
    s.say(f"{FRUIT_NAMES[p['fruit']]['hi-IN']} वाला")
    says = [a for a in s.since(k) if a["type"] == "say"]
    assert says[0]["kind"] == "ask_one" and says[0]["path_id"] == p["id"] and not moves(s, k)
    assert says[0]["parts"][0][1] == "ask_one_path" and says[0]["parts"][0][3]["fruit"] == p["fruit"]
    k = s.mark()
    s.say(str(p["to"]))
    assert moves(s, k)[0]["path_id"] == p["id"]


def test_two_unheard_answers_offer_a_tap_and_a_tap_picks_the_path_then_asks_its_number():
    s = Sim().settle()
    k = s.mark()
    s.say("ब्लाब्ला", settle=False)
    assert s.types(k)[-1] == "converse"
    s._push(s.e.respond(None, "ब्लाब्ला", s.t))
    s.settle()
    s.say("गुडगुड", settle=False)
    s._push(s.e.respond(None, "गुडगुड", s.t))
    s.settle()
    assert "tap_offer" in s.types(k) and "tap_offer" in s.kinds(k)
    p = s.path(egg=False)
    k = s.mark()
    s.tap(p["id"])
    assert not moves(s, k) and s.kinds(k) == ["ask_one"]  # tap counts as choosing; the number is still spoken
    s.say(str(p["to"]))
    assert moves(s, k)[0]["path_id"] == p["id"]


def test_level_1_a_tap_on_the_fruit_is_the_answer_and_mynah_counts_the_hops():
    s = Sim(level=1).settle()
    p = s.path()
    k = s.mark()
    s.tap(p["id"])
    assert moves(s, k)[0]["to"] == p["to"]
    assert s.sits(k).count("count_hop") == len(p["hops"]) + 1


# ---- the help ladder --------------------------------------------------------------------------
def test_help_ladder_steps_and_the_three_try_cap():
    s = Sim(level=3, seed=6).settle()
    wrong = s.not_a_target()
    k = s.mark()
    s.say(str(wrong))  # 1st miss: a sleepy yawn, ask again slowly about that path
    assert s.types(k)[0] == "yawn" and s.kinds(k) == ["retry"] and not moves(s, k)
    assert "retry_slow" in s.sits(k) and "wrong" not in str(s.since(k)).lower()
    k = s.mark()
    s.say(str(wrong))  # 2nd miss: the strategy hint for that kind of fact
    assert s.kinds(k) == ["hint"] and any(x.startswith("hint_") for x in s.sits(k))
    k = s.mark()
    s.say(str(wrong))  # 3rd miss: show it, tell it, move on; never a 4th try
    assert "show_path" in s.types(k) and moves(s, k) and s.kinds(k)[0] == "tell"
    assert s.e.practise and s.e.answers[-1]["tries"] == 3 and not s.e.answers[-1]["first_try"]


def test_a_hint_matched_to_the_fact_type():
    s = Sim(level=3, seed=6).settle()
    p = s.path()
    s.e.q["chosen"] = p["id"]
    k = s.mark()
    s.say("मदद")
    from backend.math_coach import HINT_FOR_TAG
    assert HINT_FOR_TAG[p["op"]["tag"]] in s.sits(k)


def test_sound_alike_recheck_is_not_a_mistake():
    # find a question with a target that has a sound-alike partner (13 -> 30, 17 -> 70 ...)
    for seed in range(300):
        s = Sim(level=3, seed=seed).settle()
        pairs = [(p, a) for p in s.offer["paths"] for a in range(1, 101) if sound_alike(p["to"], a)
                 and a not in {q["to"] for q in s.offer["paths"]}]
        if pairs:
            break
    p, alike = pairs[0]
    k = s.mark()
    s.say(str(alike))
    assert s.kinds(k) == ["did_you_say"] and "yawn" not in s.types(k)
    assert s.e.q["tries"] == 0 and s.e.unsure
    k = s.mark()
    s.say(str(p["to"]))
    assert moves(s, k) and s.e.answers[-1]["first_try"]


# ---- silence ----------------------------------------------------------------------------------
def test_silence_nudges_at_6_12_25_and_auto_pause_at_45():
    s = Sim(level=3, seed=2).settle()
    t0 = s.e.q["silence_since"]
    seen = {}
    while s.t < t0 + 47:
        k = s.mark()
        s.step()
        for a in s.since(k):
            if a["type"] == "say":
                seen.setdefault(a["kind"], round(s.t - t0, 1))
    assert 5.9 <= seen["think"] <= 6.2
    assert 11.9 <= seen["hint"] <= 12.2
    assert 24.9 <= seen["are_you_there"] <= 25.2
    assert 44.9 <= seen["sit_waiting"] <= 45.2
    assert s.e.paused and "look_around" in s.types()


def test_young_children_get_longer_to_think():
    s = Sim(level=2, seed=2).settle()
    t0 = s.e.q["silence_since"]
    s.wait(7.5)
    assert "think" not in s.kinds()
    s.wait(0.7)
    assert "think" in s.kinds() and s.t - t0 >= 8.0


def test_any_speech_while_paused_wakes_the_game():
    s = Sim().settle()
    s.say("रुको")
    assert s.e.paused and "break" in s.kinds()
    s.wait(60)
    assert s.e.paused and "think" not in s.kinds()
    k = s.mark()
    s.say("मैना")  # not even a command: MYNAH wakes up and asks again
    assert not s.e.paused and "resume" in s.types(k) and s.kinds(k) == ["ask"]
    s.say("रुको")
    k = s.mark()
    s.say(str(s.target()))  # or just the answer
    assert not s.e.paused and moves(s, k)


# ---- barge-in ---------------------------------------------------------------------------------
def test_barge_in_during_a_question_is_accepted_as_the_answer():
    s = Sim(level=3, seed=3)
    s.wait(0.5)  # MYNAH is still asking
    assert s.e.tutor_busy
    k = s.mark()
    s.say(str(s.target()))
    assert s.types(k)[0] == "stop_audio" and moves(s, k)
    assert s.e.answers[-1]["fluent"]  # answering before she finished is quick, not a mistake


# ---- commands -----------------------------------------------------------------------------------
@pytest.mark.parametrize("text", ["फिर से", "again", "ફરીથી"])
def test_again_repeats_the_question(text):
    s = Sim(lang="hi-IN").settle()
    k = s.mark()
    s.say(text)
    assert s.kinds(k) == ["ask"] and s.sits(k)[0] == "sure" and s.sits(k)[-1] == "ask_tail"


@pytest.mark.parametrize("text", ["मदद", "help", "કેવી રીતે", "कैसे"])
def test_help_and_how_give_the_hint(text):
    s = Sim().settle()
    k = s.mark()
    s.say(text)
    assert s.kinds(k) == ["hint"] and s.e.q["rung"] == 2


@pytest.mark.parametrize("text", ["पता नहीं", "I don't know", "ખબર નથી"])
def test_dont_know_shows_the_path_with_the_landing_hidden(text):
    s = Sim().settle()
    k = s.mark()
    s.say(text)
    show = [a for a in s.since(k) if a["type"] == "show_path"][0]
    say = [a for a in s.since(k) if a["type"] == "say"][0]
    assert say["kind"] == "show" and not moves(s, k)
    target = next(p for p in s.offer["paths"] if p["id"] == show["path_id"])["to"]
    spoken = [p[3].get("n") for p in say["parts"] if p[0] == "m" and p[1] == "count_hop"]
    assert spoken == show["hops"] and target not in spoken  # the child says the last one
    assert s.e.q["rung"] == 3


@pytest.mark.parametrize("text", ["आगे", "next", "આગળ"])
def test_next_tells_the_answer_and_moves_with_no_penalty(text):
    s = Sim().settle()
    k = s.mark()
    s.say(text)
    assert moves(s, k) and s.kinds(k)[0] == "tell" and "skip_tell" in s.sits(k) and not s.e.practise


def test_ruko_pauses_and_chalo_resumes():
    s = Sim().settle()
    k = s.mark()
    s.say("रुको")
    assert "pause" in s.types(k) and s.e.paused
    k = s.mark()
    s.say("चलो")
    assert "resume" in s.types(k) and not s.e.paused and "welcome_back" in s.sits(k)


@pytest.mark.parametrize("text", ["बस", "stop", "I'm done", "બસ"])
def test_bas_says_goodbye_and_shows_the_summary(text):
    s = Sim().settle()
    k = s.mark()
    s.say(text)
    assert s.kinds(k) == ["goodbye"] and "summary" in s.types(k) and s.e.done


def test_easy_one_and_harder_change_the_step_size():
    s = Sim(level=2, seed=1).settle()
    k = s.mark()
    s.say("मुश्किल वाला")
    assert s.e.notches.get("add_small") == 1 and "harder" in s.sits(k) and "offer" in s.types(k)
    k = s.mark()
    s.say("आसान वाला")
    assert s.e.notches.get("add_small") == 0 and "easier" in s.sits(k)


def test_command_words():
    assert command_in("पता नहीं") == "dont_know" and command_in("बस") == "stop" and command_in("ruko") == "pause"
    assert command_in("chalo") == "resume" and command_in("help") == "help" and command_in("आगे") == "next"
    assert command_in("मेरी बिल्ली") is None


# ---- understanding layer ------------------------------------------------------------------------
def test_off_script_speech_goes_to_the_understanding_layer_in_maths_mode():
    s = Sim().settle()
    k = s.mark()
    s.say("मेरी बिल्ली सो रही है", settle=False)
    conv = [a for a in s.since(k) if a["type"] == "converse"][0]
    ctx = conv["context"]
    assert ctx["language"] == "hi-IN" and ctx["level"] == 3 and len(ctx["paths"]) == len(s.offer["paths"])
    s._push(s.e.respond({"intent": "chatter", "strategy": "encourage", "reply": "वाह, बिल्ली!", "source": "llm"},
                        "मेरी बिल्ली", s.t))
    say = [a for a in s.since(k) if a["type"] == "say"][-1]
    assert say["parts"][0] == ("text", "वाह, बिल्ली!") and say["parts"][-1][1] == "ask_tail"  # back to the question


def test_a_model_reply_with_a_number_is_never_spoken():
    s = Sim().settle()
    s.say("कुछ कुछ", settle=False)
    acts = s.e.respond({"intent": "chatter", "strategy": "encourage", "reply": "जवाब 33 है!", "source": "llm"}, "x", s.t)
    assert ("text", "जवाब 33 है!") not in acts[-1]["parts"]


# ---- the egg, the next board, adaptivity --------------------------------------------------------
def play_board(s, wrong_first=0):
    eggs = s.e.eggs
    for _ in range(20):
        if s.e.eggs > eggs:
            return
        for _ in range(wrong_first):
            s.say(str(s.not_a_target()))
        answer_right(s)
    raise AssertionError("never reached the egg")


def test_the_egg_hatches_with_specific_praise_and_the_next_board_starts_by_itself():
    s = Sim(level=3, seed=8).settle()
    play_board(s)
    goal = [a for a in s.since(0) if a["type"] == "goal"][0]
    say = [a for _, a in s.acts if a["type"] == "say" and a["kind"] == "goal"][0]
    sits = [p[1] for p in say["parts"]]
    assert "goal_alone" in sits and goal["alone"] == goal["fruits"]  # "6 fruits, all by yourself!"
    assert "one_more" in sits
    boards = s.types().count("board")
    s.wait(4)
    assert s.types().count("board") == boards + 1 and s.e.eggs == 1  # nobody pressed anything


def test_no_after_the_egg_says_goodbye():
    s = Sim(level=3, seed=8).settle()
    play_board(s)
    k = s.mark()
    s.say("नहीं")
    assert s.kinds(k) == ["goodbye"] and s.e.done and "summary" in s.types(k)


def test_adaptivity_goes_up_after_three_fluent_answers_on_a_tag():
    s = Sim(level=2, seed=11).settle()
    for _ in range(12):
        if s.e.notches.get("add_small", 0) > 0:
            break
        if s.e.offer is None:
            s.wait(4)
        # always pick an add_small path when there is one, answered at once
        p = next((p for p in s.offer["paths"] if p["op"]["tag"] == "add_small"), s.path())
        s.say(str(p["to"]))
    assert s.e.notches.get("add_small", 0) == 1


def test_adaptivity_goes_down_after_two_helped_answers_and_says_an_easy_one():
    s = Sim(level=2, seed=11).settle()
    s.e.notches["add_small"] = 2
    s.e.puzzle.notches = dict(s.e.notches)
    s.e._next_offer()
    k0 = s.mark()
    for _ in range(12):
        if s.e.notches["add_small"] < 2:
            break
        p = next((p for p in s.offer["paths"] if p["op"]["tag"] == "add_small"), None)
        if not p:
            s.say(str(s.target()))
            continue
        s.e.q["chosen"] = p["id"]
        s.say("मदद")
        s.say(str(p["to"]))
    s.wait(4)  # if that was the egg, the easy one comes with the next board
    assert s.e.notches["add_small"] == 1 and "easier" in s.sits(k0)


def test_level_up_is_offered_after_three_fluent_eggs_and_the_child_chooses():
    s = Sim(level=2, seed=12, cfg=replace(MathConfig(), practise_share=0)).settle()
    for _ in range(3):
        play_board(s)
        if s.e.offer_level:
            break
        s.wait(4)
    assert s.e.offer_level and "level_up" in s.sits()
    k = s.mark()
    s.say("हाँ")
    assert s.e.level == 3 and "board" in s.types(k)


def test_summary_has_all_its_fields():
    s = Sim(level=3, seed=8).settle()
    s.say(str(s.not_a_target()))
    answer_right(s)
    s.say("पता नहीं")
    answer_right(s)
    s.say("बस")
    summ = [a for a in s.since(0) if a["type"] == "summary"][0]["summary"]
    for key in ("level", "language", "seconds", "stars", "eggs", "fruits", "questions", "first_try", "first_try_pct",
                "median_answer_s", "strong_tags", "fast_facts", "practise_next", "helped", "unsure", "counting_on"):
        assert key in summ, key
    assert summ["questions"] == 2 and summ["first_try"] == 0 and summ["helped"] >= 2


def test_session_cap_says_a_warm_goodbye():
    s = Sim().settle()
    acts = s.e.goodbye(s.t)
    assert acts[0]["kind"] == "goodbye" and acts[0]["parts"][0][1] == "time_up" and acts[1]["type"] == "summary"


def test_every_line_renders_in_every_language():
    from backend.math_coach import LINES, SITUATIONS
    for lang in LINES:
        assert set(LINES[lang]) == set(SITUATIONS)
        e = MathEngine(3, lang, 1)
        e.start(0)
        assert e.text_of(e._ask_parts()).strip()
