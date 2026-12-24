"""Steadier scores: a quick look away is not an alarm, a real drift is."""
import steady

T = 0.62


def run(scores, every=10, sid="s"):
    steady.forget(sid)
    return [steady.update(sid, s, i * every, T) for i, s in enumerate(scores)]


def test_a_20_second_look_at_something_else_is_not_an_alarm():
    out = run([0.2] * 12 + [0.95, 0.95] + [0.2] * 6)
    assert not any(flag for _, flag in out)


def test_staying_distracted_raises_an_alarm_within_a_minute():
    out = run([0.2] * 6 + [0.95] * 8)
    first = next(i for i, (_, flag) in enumerate(out) if flag)
    assert first - 6 <= 6          # within 60 seconds of drifting


def test_no_flicker_around_the_threshold():
    out = run([0.95] * 6 + [0.60, 0.66, 0.58, 0.65, 0.61, 0.64])
    assert all(flag for _, flag in out[6:])     # stays on: does not drop out at every dip


def test_back_to_work_clears_the_alarm():
    out = run([0.95] * 8 + [0.1] * 8)
    assert out[7][1] and not out[-1][1]


def test_a_long_gap_starts_fresh():
    steady.forget("g")
    steady.update("g", 0.95, 0, T)
    avg, flag = steady.update("g", 0.1, 3600, T)
    assert avg < 0.5 and not flag


def test_sessions_are_separate():
    steady.forget("a"); steady.forget("b")
    steady.update("a", 0.95, 0, T)
    assert steady.update("b", 0.1, 0, T)[0] < 0.5


def test_a_new_session_does_not_alarm_on_its_first_page():
    out = run([0.95, 0.95], every=3)
    assert not any(flag for _, flag in out)
