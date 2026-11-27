"""MYNAH behaviour (TutorConfig.mynah()): sure-only corrections, rewinds, voice commands, fluency."""
from dataclasses import replace

from backend.content import load_library
from backend.tutor import TutorConfig, TutorEngine
from tests.sim import simulate

LIB = load_library()
KITE = LIB["en-kite"]
M = TutorConfig.mynah


def says(acts):
    """(kind, parts) per say; a coach part is shown as ("coach", situation): its wording varies."""
    return [(a["kind"], [p[:2] if p[0] == "coach" else p for p in a["parts"]]) for _, a in acts if a["type"] == "say"]


def test_wrong_word_is_said_right_then_the_child_restarts_two_words_back():
    eng, acts = simulate(KITE, [(1, "ss", ""), (3, "tr", "i have a bike of red and blue")], until=5, cfg=M())
    s = says(acts)
    # "Let's try that again." + "have a kite" (two words back, up to the word) + "Now you try!"
    assert s[0] == ("rewind", [("coach", "slip_1"), ("span", 1, 4), ("coach", "your_turn")])
    assert eng.p == 1 and eng.mode == "read" and eng.status[3] == "practise"


def test_after_a_rewind_reading_on_correctly_finishes_the_line_with_praise():
    eng, acts = simulate(KITE, [(1, "ss", ""), (3, "tr", "i have a bike of red and blue"),
                                (7, "ss", ""), (9, "tr", "have a kite of red and blue")], until=10, cfg=M())
    assert [k for k, _ in says(acts)] == ["rewind", "praise"] and eng.line == 1


def test_three_tries_on_a_line_then_move_on_and_practise_at_the_end():
    bad = "have a bike of red and blue"
    script = [(1, "ss", ""), (3, "tr", "i " + bad), (8, "tr", bad), (13, "tr", bad), (18, "tr", bad)]
    eng, acts = simulate(KITE, script, until=20, cfg=replace(M(), scaffold=False))
    assert [k for k, _ in says(acts)] == ["rewind", "rewind", "rewind", "move_on"]
    assert eng.line == 1 and eng.missed == [3] and eng.status[3] == "practise" and eng.status[0] == "read"


def test_end_of_poem_practises_missed_words_then_reads_it_all_again():
    bad = "have a bike of red and blue"
    script = [(1, "ss", ""), (3, "tr", "i " + bad), (8, "tr", bad), (13, "tr", bad), (18, "tr", bad),
              (22, "tr", "it flies up high the whole day through"),
              (26, "tr", "it dances with the morning breeze"),
              (30, "tr", "above the roofs and tall green trees"),
              (36, "tr", "kite"),  # end practice: the missed word, alone
              (42, "tr", "i have a kite of red and blue")]  # round 2 from the top
    eng, acts = simulate(KITE, script, until=44, cfg=replace(M(), scaffold=False))
    k = [x for x, _ in says(acts)]
    assert "end_practice" in k and "read_again" in k and not eng.done
    ep = next(parts for kind, parts in says(acts) if kind == "end_practice")
    assert ep[0] == ("phrase", "tricky_words") and ("span", 3, 4) in ep
    assert eng.round == 2 and eng.line == 1 and eng.status[3] == "read"
    assert eng.summary(44)["missed_first_round"] == ["kite"]


def test_a_near_miss_is_checked_once_then_accepted_for_the_teacher():
    # Sarvam heard "टिंको" for "तिनकों": maybe the child said it right and the model misheard.
    # MYNAH asks once more (never a counted mistake); heard the same again, she accepts it.
    hi = LIB["hi-chidiya"]
    a, b = hi.line_words[1]
    line = [w.display.strip("।,.") for w in hi.words[a:b]]
    j = a + line.index("तिनकों")
    heard = " ".join("टिंको" if w == "तिनकों" else w for w in line)
    first = " ".join(w.display.strip("।,.") for w in hi.words[slice(*hi.line_words[0])])
    tail = " ".join(w.display.strip("।,.") for w in hi.words[max(a, j - 2):b]).replace("तिनकों", "टिंको")
    eng, acts = simulate(hi, [(1, "ss", ""), (3, "tr", first), (5, "ss", ""), (7, "tr", heard),
                              (12, "ss", ""), (14, "tr", tail)], until=16, cfg=M())
    assert [k for k, _ in says(acts)][:1] == ["rewind"]
    assert eng.mistakes.get(1, 0) == 0  # the re-check is not a mistake
    assert [(r["word"], r["heard"]) for r in eng.summary(16)["review"]] == [("तिनकों", "टिंको")]
    assert eng.status[j] == "read" and eng.line == 2


def test_short_near_words_are_still_corrected():
    eng, acts = simulate(KITE, [(1, "ss", ""), (3, "tr", "i have a bike of red and blue")], until=5, cfg=M())
    assert says(acts)[0][0] == "rewind" and not eng.review


def test_a_clearly_different_word_is_still_corrected():
    eng, acts = simulate(KITE, [(1, "ss", ""), (3, "tr", "i have a kite of blue and blue")], until=6, cfg=M())
    assert says(acts)[0][0] == "rewind"


def test_phir_se_reads_the_line_again():
    eng, acts = simulate(KITE, [(1, "ss", ""), (2, "tr", "i have"), (4, "ss", ""), (5, "tr", "phir se")], until=7, cfg=M())
    assert says(acts)[0] == ("repeat_line", [("phrase", "ok_listen"), ("span", 0, 8), ("coach", "your_turn")])
    assert eng.p == 0


def test_next_moves_on_and_help_prompts_at_once():
    eng, acts = simulate(KITE, [(1, "ss", ""), (2, "tr", "next")], until=3, cfg=M())
    assert says(acts)[0][0] == "next_line" and eng.line == 1 and 0 in eng.skipped_lines
    eng, acts = simulate(KITE, [(1, "ss", ""), (2, "tr", "i have"), (3, "ss", ""), (3.5, "tr", "help")], until=4, cfg=M())
    assert says(acts)[0][0] == "stall_phrase"


def test_a_command_word_inside_the_line_is_just_reading():
    gu = LIB["gu-patang"]
    eng = TutorEngine(gu, M())
    assert eng._command(["next"]) == "next" and eng._command(["મારો", "પતંગ"]) is None


def test_on_a_break_chalo_resumes():
    eng, acts = simulate(KITE, [(1, "ss", ""), (2, "tr", "i am tired"), (6, "ss", ""), (7, "tr", "chalo")], until=9, cfg=M())
    kinds = [k for k, _ in says(acts)]
    assert kinds == ["break", "resume"] and not eng.paused


def test_short_intro_for_grade_texts_full_demo_for_young_ones():
    e = TutorEngine(LIB["en-mango"], M())
    assert ("span", 0, e._line_range(0)[1]) not in e.start(0)[0]["parts"]
    e = TutorEngine(LIB["en-twinkle"], M())
    assert ("phrase", "listen_first") in e.start(0)[0]["parts"]


def test_summary_reports_words_correct_per_minute():
    eng, _ = simulate(KITE, [(1, "ss", ""), (3, "tr", "i have a kite of red and blue")], until=4, cfg=M())
    s = eng.summary(4)
    assert s["wcpm"] > 0 and "review" in s and "practise_idx" in s


def test_reading_on_into_the_next_line_after_a_slip_is_followed_then_fixed():
    # "bike" for "kite" in line 1, and the child reads straight on into line 2: MYNAH follows,
    # waits for them to finish, fixes "have a kite", then they carry on from where they stopped
    eng, acts = simulate(KITE, [(1, "ss", ""), (3, "tr", "i have a bike of red and blue it flies up high", 2500),
                                (5, "ss", ""), (6, "tr", "the whole day through", 1000),
                                (9, "ss", ""), (10, "tr", "have a kite", 900)], until=13, cfg=M())
    s = says(acts)
    assert [k for k, _ in s] == ["fix_earlier", "carry_on"]
    assert s[0][1][1] == ("span", 1, 4)  # "have a kite"
    assert eng.line == 2 and eng.p == KITE.line_words[2][0] and eng.mode == "read"
    assert eng.status[3] == "practise" and 3 not in eng.missed  # fixed on the spot


def test_second_failure_on_a_line_goes_word_by_word_then_builds_back_up():
    bad = "have a bike of red and blue"
    script = [(1, "ss", ""), (3, "tr", "i " + bad), (8, "tr", bad)]
    words = ["i have", "a kite", "of red", "and blue", "i have a kite", "of red and blue"]
    script += [(13 + 3 * k, "tr", w) for k, w in enumerate(words)]
    eng, acts = simulate(KITE, script, until=13 + 3 * len(words) + 1, cfg=M())
    k = [x for x, _ in says(acts)]
    assert k[:2] == ["rewind", "word_by_word"]
    wb = says(acts)[1][1]
    assert ("coach", "go_slow") in wb and wb[-1] == ("span", 0, 2)  # a long line: two words at a time
    assert k[-1] == "repeat_line" and eng.mode == "read" and eng.p == 0  # now the whole line


def test_a_stuck_child_gets_a_hint_then_word_by_word():
    eng, acts = simulate(KITE, [(1, "ss", ""), (2, "tr", "i have")], until=16, cfg=M())
    k = [x for x, _ in says(acts)]
    assert k[:2] == ["stall_phrase", "word_by_word"] and eng.mode == "chunk"


def test_off_text_speech_is_understood_and_answered():
    from backend.understand import rules
    eng, acts = simulate(KITE, [(1, "ss", ""), (3, "tr", "i dont know how to say this")], until=4, cfg=M())
    conv = [a for _, a in acts if a["type"] == "converse"]
    assert conv and conv[0]["context"]["line"].startswith("I have a kite")
    res = rules("i dont know how to say this", "en-IN")
    assert res["intent"] == "dont_know" and res["strategy"] == "word_by_word"
    out = eng.respond(res, conv[0]["heard"], 4)
    assert eng.mode == "chunk" and any(a.get("kind") == "word_by_word" for a in out)


def test_rules_understand_hindi_and_gujarati():
    from backend.understand import rules
    assert rules("मुझे नहीं आता", "hi-IN")["intent"] == "dont_know"
    assert rules("यह बहुत मुश्किल है", "hi-IN")["intent"] == "frustrated"
    assert rules("ફરીથી બોલ ને", "gu-IN")["strategy"] == "repeat_line"
    assert rules("હું થાકી ગયો", "gu-IN")["strategy"] == "break"
    assert rules("the cat is red", "en-IN") is None


def test_a_real_misreading_close_in_spelling_is_still_caught():
    # "मिलते" for "खिलते" and "खिलता" for "खिलते" are misreadings, not speech-model slips
    from backend.normalize import norm, sounds_same
    assert not sounds_same(norm("मिलते"), norm("खिलते")) and not sounds_same(norm("खिलता"), norm("खिलते"))
    assert sounds_same(norm("टिंको"), norm("तिनकों")) and sounds_same(norm("ઉડે"), norm("ઊડે"))
    hi = LIB["hi-chidiya"]
    a, b = hi.line_words[1]
    line = [w.display.strip("।,.") for w in hi.words[a:b]]
    first = " ".join(w.display.strip("।,.") for w in hi.words[slice(*hi.line_words[0])])
    heard = " ".join("बनाई" if w == "बनाया" else w for w in line)  # a changed ending
    eng, acts = simulate(hi, [(1, "ss", ""), (3, "tr", first), (5, "ss", ""), (7, "tr", heard)], until=9, cfg=M())
    assert [k for k, _ in says(acts)] == ["rewind"] and not eng.review


# ---- adaptive coach + stricter listening (Round 2) ----------------------------------------------
BAG = LIB["hi-bagicha"]  # line 1: "उसमें लाल और पीले फूल खिलते हैं।"
BAG0 = "मीना के घर के पीछे एक बगीचा है"


def _line1(eng):
    a, b = BAG.line_words[1]
    return a, b


def test_word_by_word_step_needs_every_word_milte_is_not_khilte():
    eng = TutorEngine(BAG, M())
    eng.line = 1
    a, b = _line1(eng)
    eng._start_chunks(0, [])
    eng.chunks = [(b - 3, b)]  # "फूल खिलते हैं।"
    out = eng._chunk_attempt(["फूल", "मिलते", "हैं"], 1)
    assert eng.chunks == [(b - 3, b)] and eng.chunk_try == 1  # not passed: said again
    assert out[0]["kind"] == "chunk" and out[0]["parts"][0][:2] == ("coach", "chunk_retry")
    eng._chunk_attempt(["फूल", "खिलते", "हैं"], 2)
    assert eng.chunk_try == 0 and not eng.chunks  # passed: on to the whole line


def test_word_by_word_step_one_word_of_two_is_not_enough():
    eng = TutorEngine(BAG, M())
    eng.line = 1
    a, b = _line1(eng)
    eng._start_chunks(0, [])
    first = eng.chunks[0]
    assert first == (a, a + 2)
    eng._chunk_attempt(["उसमें"], 1)
    assert eng.chunks[0] == first


def test_a_failed_step_goes_on_the_end_practice_list():
    eng = TutorEngine(BAG, M())
    eng.line = 1
    a, b = _line1(eng)
    eng._start_chunks(0, [])
    eng.chunks = [(b - 3, b)]
    eng._chunk_attempt(["फूल", "मिलते", "हैं"], 1)
    eng._chunk_attempt(["फूल", "मिलते", "हैं"], 4)
    assert b - 2 in eng.missed and eng.status[b - 2] == "practise"


def test_a_changed_matra_or_nasal_is_noticed_rechecked_then_modelled():
    from backend.normalize import diff_kind, norm
    assert diff_kind(norm("है"), norm("हैं")) == "nasal" and diff_kind(norm("ओर"), norm("और")) == "other"
    assert diff_kind(norm("पीली"), norm("पीलि")) == "spelling"
    a, b = BAG.line_words[1]
    heard = "उसमें लाल और पीले फूल खिलते है"
    eng, acts = simulate(BAG, [(1, "ss", ""), (3, "tr", BAG0), (5, "ss", ""), (7, "tr", heard),
                               (12, "ss", ""), (14, "tr", "फूल खिलते है")], until=20, cfg=M())
    s = says(acts)
    assert s[0][0] == "rewind" and s[0][1][0] == ("coach", "recheck")  # "I didn't hear that clearly"
    assert eng.mistakes.get(1, 0) == 0  # a re-check is never a mistake
    assert s[1][0] == "model_word" and ("span", b - 1, b) in s[1][1]  # MYNAH says "हैं" once, then on
    assert [r["word"] for r in eng.summary(20)["review"]] == ["हैं"]


def test_many_slips_in_a_line_mynah_reads_it_first():
    heard = "उसका लाला और पीला फूला मिलता है"
    eng, acts = simulate(BAG, [(1, "ss", ""), (3, "tr", BAG0), (5, "ss", ""), (7, "tr", heard)], until=11, cfg=M())
    s = says(acts)
    a, b = BAG.line_words[1]
    assert s[0] == ("repeat_line", [("coach", "many_slips"), ("span", a, b), ("coach", "your_turn")])
    assert eng.mistakes[1] >= 4 and eng.p == a


def test_misreads_at_the_end_of_a_line_are_not_dropped():
    heard = "उसमें लाल और पीला फूला मिलता हैं"
    eng, acts = simulate(BAG, [(1, "ss", ""), (3, "tr", BAG0), (5, "ss", ""), (7, "tr", heard)], until=11, cfg=M())
    a, b = BAG.line_words[1]
    assert says(acts)[0][0] in ("rewind", "repeat_line")
    assert all(eng.status[j] == "practise" for j in (a + 3, a + 4, a + 5))


def test_rewind_goes_back_to_the_first_real_slip_not_a_maybe():
    heard = "उसमे लाल ओर पीला फूल खिलते हैं"
    eng, acts = simulate(BAG, [(1, "ss", ""), (3, "tr", BAG0), (5, "ss", ""), (7, "tr", heard)], until=11, cfg=M())
    a, b = BAG.line_words[1]
    kind, parts = says(acts)[0]
    assert kind == "rewind" and parts[1] == ("span", a + 1, a + 4)  # "लाल और पीले"


def test_coach_never_repeats_itself_back_to_back():
    from backend.coach import LINES, Coach
    c = Coach("hi-IN", seed=3)
    picks = [c.part("cheer_line")[2] for _ in range(60)]
    n = len(LINES["hi-IN"]["cheer_line"])
    assert all(x != y for x, y in zip(picks, picks[1:]))
    assert all(sorted(picks[k:k + n]) == list(range(n)) for k in range(0, 60 - n + 1, n))


def test_coach_has_every_situation_in_every_language():
    from backend.coach import LINES, SITUATIONS
    for lang in LINES:
        assert set(LINES[lang]) == set(SITUATIONS), lang
        assert all(len(v) >= 3 for v in LINES[lang].values()), lang


def test_a_fluent_reader_hears_a_streak_cheer_and_last_line_not_a_robot_loop():
    lines = ["i have a kite of red and blue", "it flies up high the whole day through",
             "it dances with the morning breeze", "above the roofs and tall green trees"]
    script = []
    for k, ln in enumerate(lines):
        script += [(1 + 4 * k, "ss", ""), (2 + 4 * k, "tr", ln)]
    eng, acts = simulate(KITE, script, until=20, cfg=M())
    s = says(acts)
    sits = [p[1] for _, parts in s for p in parts if p[0] == "coach"]
    assert "cheer_streak" in sits and "last_line" in sits and sits[-1] == "finish_star"
    assert len(s) <= 4  # MYNAH lets a fluent reader read: no talk after every line


def test_a_step_said_in_two_breaths_is_joined():
    eng = TutorEngine(BAG, M())
    eng.line = 0
    eng._start_chunks(0, [])
    eng.chunks = [(4, 6)]  # "पीछे एक"
    assert eng._chunk_attempt(["पीछे"], 1.0) == []  # waits for the rest
    eng._chunk_attempt(["एक"], 2.0)
    assert not eng.chunks or eng.chunks[0] != (4, 6)  # passed


def test_half_a_step_then_silence_is_a_miss():
    eng = TutorEngine(BAG, M())
    eng.line = 0
    eng._start_chunks(0, [])
    eng.chunks = [(4, 6)]
    eng.tutor_busy = False
    eng._chunk_attempt(["पीछे"], 1.0)
    out = eng.tick(3.5)
    assert eng.chunk_try == 1 and out and out[0]["kind"] == "chunk"


def test_m_n_confusion_is_rechecked_not_failed():
    from backend.normalize import norm, sounds_same
    assert sounds_same(norm("नीना"), norm("मीना"))
    eng = TutorEngine(BAG, M())
    eng._start_chunks(0, [])
    out = eng._chunk_attempt(["नीना", "के"], 1.0)
    assert out[0]["parts"][0][:2] == ("coach", "recheck") and eng.chunk_try == 0


def test_a_step_written_as_one_word_by_the_speech_model_still_counts():
    eng = TutorEngine(BAG, M())
    eng._start_chunks(0, [])
    got, unsure, missing = eng._chunk_check(["मीनाके"], 0, 2)
    assert not missing and got == [0, 1]
    got, unsure, missing = eng._chunk_check(["निनाके"], 0, 2)
    assert not missing and unsure == [0, 1]
    assert eng._chunk_check(["मिलाके"], 0, 2)[2]  # a different word is still missing


def test_speech_over_mynah_is_not_judged_as_a_practice_step():
    eng = TutorEngine(BAG, M())
    eng._start_chunks(0, [])
    eng.fragment = True
    assert eng._chunk_attempt(["पीछे"], 1.0) == [] and eng.chunk_try == 0


# ---- appreciating a fast, fluent reader ----------------------------------------------------------
KITE_LINES = ["i have a kite of red and blue", "it flies up high the whole day through",
              "it dances with the morning breeze", "above the roofs and tall green trees"]


def _coach_sits(acts):
    return [p[1] for _, parts in says(acts) for p in parts if p[0] == "coach"]


def test_a_fast_fluent_reader_who_pauses_hears_speed_praise_and_a_fast_finish():
    script = []
    for k, ln in enumerate(KITE_LINES):  # ~8 words in 2.4 s = ~170 words a minute, a pause after each line
        script += [(1 + 5 * k, "ss", ""), (3.5 + 5 * k, "tr", ln, 2400)]
    eng, acts = simulate(KITE, script, until=26, cfg=M())
    sits = _coach_sits(acts)
    assert "cheer_fast" in sits and sits[-1] == "finish_fast"
    assert eng.reading_fast() and eng.wpm() > 100


def test_a_fast_reader_who_never_pauses_still_gets_a_quick_wah():
    script = []
    t = 1.0
    for ln in KITE_LINES:  # the next line starts 0.3 s after each one ends: no pause to cheer in
        script += [(t, "ss", ""), (t + 2.5, "tr", ln, 2400)]
        t += 2.8
    eng, acts = simulate(KITE, script, until=t + 4, cfg=M())
    sits = _coach_sits(acts)
    assert "cheer_flow" in sits  # one short "Wow!" / "वाह!" along the way
    assert sits.count("cheer_flow") == 1 and sits[-1] == "finish_fast"
    assert any(e["event"] == "coach_dropped" for e in eng.log)  # the long cheer was not forced on the child


def test_a_slow_careful_reader_is_not_praised_for_speed():
    script = []
    for k, ln in enumerate(KITE_LINES):  # 8 words in 9.8 s = ~49 words a minute (grade 1-2 benchmark: 50)
        script += [(1 + 12 * k, "ss", ""), (10.8 + 12 * k, "tr", ln, 9800)]
    eng, acts = simulate(KITE, script, until=62, cfg=M())
    sits = _coach_sits(acts)
    assert "cheer_fast" not in sits and "cheer_flow" not in sits and "finish_fast" not in sits
    assert "cheer_streak" in sits  # still praised for reading it right


# ---- a child who reads several lines in one breath ------------------------------------------------
def _clean(t, a, b):
    return " ".join(w.display.strip("।,.!?") for w in t.words[a:b])


def test_a_rhyme_read_three_lines_at_once_mynah_goes_to_line_four_not_back_to_two():
    tw = LIB["en-twinkle"]
    lw = tw.line_words
    eng, acts = simulate(tw, [(1, "ss", ""), (6, "tr", _clean(tw, 0, lw[2][1]), 5000)], until=8, cfg=M())
    s = says(acts)
    demos = [parts for kind, parts in s if kind == "echo_line"]
    assert demos == [[("span", *lw[3]), ("coach", "your_turn")]]  # only the line still to read
    assert eng.line == 3


def test_lines_read_past_with_a_slip_are_fixed_when_the_child_stops_then_they_carry_on():
    lw = BAG.line_words
    bad = _clean(BAG, 0, lw[2][1]).replace("खिलते", "मिलते")
    eng, acts = simulate(BAG, [(1, "ss", ""), (7, "tr", bad, 6000),
                               (12, "ss", ""), (13, "tr", "पीले फूल खिलते", 1200)], until=16, cfg=M())
    s = says(acts)
    assert [k for k, _ in s] == ["fix_earlier", "carry_on"]
    assert s[0][1][1] == ("span", lw[1][0] + 3, lw[1][0] + 6)  # "पीले फूल खिलते"
    assert eng.line == 3 and eng.p == lw[3][0]  # back to where the child stopped: line 4
    assert not eng.missed and eng.line_hard_words[1] == {lw[1][0] + 5}  # still in the teacher's report


def test_the_whole_text_in_one_breath_with_a_slip_goes_to_end_practice():
    lw = BAG.line_words
    bad = _clean(BAG, 0, lw[3][1]).replace("खिलते", "मिलते")
    eng, acts = simulate(BAG, [(1, "ss", ""), (8, "tr", bad, 7000)], until=10, cfg=M())
    s = says(acts)
    assert s[0][0] == "end_practice" and ("span", lw[1][0] + 5, lw[1][0] + 6) in s[0][1]
    assert eng.phase == "end_practice"


def test_no_fix_while_the_child_is_still_reading_on():
    lw = BAG.line_words
    bad = _clean(BAG, 0, lw[2][1]).replace("खिलते", "मिलते")
    eng, acts = simulate(BAG, [(1, "ss", ""), (7, "tr", bad, 6000), (7.6, "ss", "")], until=9, cfg=M())
    assert not says(acts) and eng.fixups  # waiting: the child started the next line


# ---- word by word adapts to a child who reads ahead -----------------------------------------------
def _word_by_word(text, line=0):
    eng = TutorEngine(text, M())
    eng.state = "CHILD_READING"
    eng.line, eng.p = line, text.line_words[line][0]
    eng._start_chunks(0, [])
    return eng


def _child(eng, text, t, dur=1.5):
    """The child speaks for `dur` seconds, starting a second after MYNAH stopped talking."""
    eng.on_tutor_audio_end(t - dur - 1.0)
    return eng.on_transcript(text, t, 150, dur * 1000)


def test_word_by_word_child_reads_the_rest_of_the_line_hindi():
    eng = _word_by_word(BAG)
    _child(eng, "मीना के", 5, 1)
    assert eng.chunks[0] == (2, 4)  # "घर के"
    _child(eng, "घर के पीछे एक बगीचा है", 8, 2)
    assert eng.mode == "read" and eng.line == 1 and eng.p == BAG.line_words[1][0]
    out = eng.tick(9.5)  # the child pauses: now the comeback cheer
    assert out and out[0]["kind"] == "praise" and out[0]["parts"][0][:2] == ("coach", "cheer_comeback")


def test_word_by_word_child_reads_part_way_carries_on_from_where_they_stopped():
    eng = _word_by_word(BAG)
    out = _child(eng, "मीना के घर के पीछे", 5, 1.5)
    assert eng.mode == "chunk" and eng.chunks[0][0] == 5  # from "एक", not "घर के"
    assert out[-1]["parts"][-1] == ("span", *eng.chunks[0])
    assert (0, 4) not in eng.chunks and (4, 8) in eng.chunks  # a half already read is not repeated


def test_word_by_word_child_reads_into_the_next_line_english():
    eng = _word_by_word(KITE)
    _child(eng, "i have", 5, 0.8)
    _child(eng, "a kite of red and blue it flies up high", 8, 2.5)
    assert eng.mode == "read" and eng.line == 1 and eng.p == 12  # followed into line 2, after "high"
    assert all(eng.status[j] in ("read", "helped") for j in range(0, 12))


def test_word_by_word_child_reads_the_whole_line_gujarati():
    gu = LIB["gu-patang"]
    eng = _word_by_word(gu)
    a, b = gu.line_words[0]
    _child(eng, " ".join(w.display.strip("।,.!?") for w in gu.words[a:b]), 5, 2)
    assert eng.mode == "read" and eng.line == 1


def test_word_by_word_child_reads_ahead_with_a_slip_is_corrected_at_the_slip():
    eng = _word_by_word(BAG, line=1)
    a, b = BAG.line_words[1]
    out = _child(eng, "उसमें लाल और पीले फूल मिलते हैं", 5, 2.5)
    says_ = [x for x in out if x["type"] == "say"]
    # read on well, then misread "खिलते": word by word picks up right at that word
    assert eng.mode == "chunk" and eng.chunks[0] == (a + 5, b)  # "खिलते हैं"
    assert says_[0]["parts"][0][:2] == ("coach", "slip_1") and says_[0]["parts"][1] == ("span", a + 5, b)
    assert len(eng.chunks) == len(set(eng.chunks))  # no step twice


def test_word_by_word_child_reads_the_whole_line_with_a_slip_is_corrected():
    eng = _word_by_word(KITE)
    out = _child(eng, "i have a bike of red and blue", 5, 2.5)
    assert eng.mode == "chunk" and eng.chunks[0][0] == 3  # the slip "kite" is where they continue
    assert [x for x in out if x["type"] == "say"][0]["parts"][0][:2] == ("coach", "slip_1")


def test_word_by_word_child_restarts_from_the_line_start_and_reads_on():
    eng = _word_by_word(BAG)
    _child(eng, "मीना के", 5, 1)
    _child(eng, "मीना के घर के पीछे एक", 8, 2)  # back to the start, then further
    assert eng.mode == "chunk" and eng.chunks[0] == (6, 8)  # "बगीचा है"


def test_saying_just_the_step_still_goes_step_by_step():
    eng = _word_by_word(BAG)
    _child(eng, "मीना के", 5, 1)
    assert eng.mode == "chunk" and eng.chunks[0] == (2, 4)


# ---- "I've got it, can I say the whole thing?" -------------------------------------------------------
def test_rules_understand_ready_to_read_in_three_languages():
    from backend.understand import rules
    for heard, lang in [("I get it now, can I say the whole thing?", "en-IN"), ("let me read it by myself", "en-IN"),
                        ("मेरे को आ गया, मैं पूरा बोल दूँ क्या, पूरा एक साथ?", "hi-IN"), ("mere ko aa gaya, main poora bol doon", "hi-IN"),
                        ("મને આવડી ગયું, હું આખું બોલું?", "gu-IN")]:
        r = rules(heard, lang)
        assert r and r["intent"] == "ready_to_read" and r["strategy"] == "let_child_read" and r["coach"] == "go_ahead", heard
    assert rules("I can't do it, it's too hard", "en-IN")["intent"] == "frustrated"
    assert rules("मुझे नहीं आता", "hi-IN")["intent"] == "dont_know"


def test_ready_to_read_in_word_by_word_lets_the_child_read_the_line():
    from backend.understand import rules
    eng = _word_by_word(BAG)
    _child(eng, "मीना के", 5, 1)
    heard = "मेरे को आ गया मैं पूरा बोल दूँ क्या पूरा एक साथ"
    out = _child(eng, heard, 10, 2.5)  # contains "एक", a word of the text: still talk
    assert out and out[0]["type"] == "converse"
    out = eng.respond(rules(heard, "hi-IN"), heard, 10.5)
    s = [a for a in out if a["type"] == "say"]
    assert s[0]["kind"] == "go_ahead" and s[0]["parts"][0][:2] == ("coach", "go_ahead")
    assert eng.mode == "read" and eng.p == 0 and not eng.chunks
    _child(eng, "मीना के घर के पीछे एक बगीचा है", 15, 2.5)
    assert eng.line == 1  # read it themselves


def test_ready_to_read_replies_vary():
    from backend.understand import rules
    seen = []
    for k in range(3):
        eng_line = _word_by_word(KITE)
        eng_line.coach.rng.seed(k)
        out = eng_line.respond(rules("i got it, can i read it", "en-IN"), "i got it", 2)
        seen.append(out[-1]["parts"][0][2])
    eng = _word_by_word(KITE)
    picks = [eng.respond(rules("i got it, can i read it", "en-IN"), "x", 2 + k)[-1]["parts"][0][2] for k in range(5)]
    assert len(set(picks)) == 5  # five different wordings in a row


def test_the_model_repeating_itself_gets_a_varied_wording_instead():
    eng = _word_by_word(KITE)
    res = {"intent": "ready_to_read", "strategy": "let_child_read", "reply": "Yes, go ahead!", "source": "llm"}
    first = eng.respond(res, "x", 2)[-1]["parts"][0]
    eng._start_chunks(3, [])
    second = eng.respond(res, "x", 4)[-1]["parts"][0]
    assert first == ("text", "Yes, go ahead!") and second[:2] == ("coach", "go_ahead")


def test_ready_to_read_during_end_practice_goes_to_reading_it_all_again():
    bad = "have a bike of red and blue"
    script = [(1, "ss", ""), (3, "tr", "i " + bad), (8, "tr", bad), (13, "tr", bad), (18, "tr", bad),
              (22, "tr", "it flies up high the whole day through"), (26, "tr", "it dances with the morning breeze"),
              (30, "tr", "above the roofs and tall green trees")]
    from dataclasses import replace as _r
    from backend.understand import rules
    eng, _ = simulate(KITE, script, until=33, cfg=_r(M(), scaffold=False))
    assert eng.phase == "end_practice"
    out = eng.respond(rules("i know it, let me read the whole thing", "en-IN"), "x", 34)
    s = [a for a in out if a["type"] == "say"]
    assert s[0]["kind"] == "read_again" and s[0]["parts"][0][:2] == ("coach", "go_ahead") and eng.round == 2


def test_every_kind_mynah_says_has_a_label_on_the_page():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    kinds = set(re.findall(r'_say\(now, "([a-z_]+)"', (root / "backend/tutor.py").read_text()))
    kinds |= {"praise", "milestone", "model_word"}  # chosen at run time by the coach
    page = (root / "frontend/app.js").read_text()
    assert not [k for k in kinds if not re.search(rf"^  {k}: {{", page, re.M)]
