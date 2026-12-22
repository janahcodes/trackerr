from app.core.account import LoginGuard, password_problem


def test_password_rules():
    assert password_problem("short") is not None
    assert password_problem("password") is not None
    assert password_problem("passwordddd") is not None
    assert password_problem("aaaaaaaaaaaa") is not None
    assert password_problem("janaspeech2026", email="jana@example.com", username="x") is not None
    assert password_problem("violet-kettle-41") is None


def test_five_wrong_passwords_lock_that_email_for_a_while():
    now = [0.0]
    g = LoginGuard(clock=lambda: now[0])
    for _ in range(5):
        assert g.blocked_for("a@x.com") == 0
        g.failed("a@x.com")
    assert g.blocked_for("a@x.com") > 0
    assert g.blocked_for("b@x.com") == 0          # other people are not affected
    now[0] += 15 * 60 + 1
    assert g.blocked_for("a@x.com") == 0          # unlocked after the window


def test_a_right_password_clears_the_count():
    g = LoginGuard()
    for _ in range(4):
        g.failed("a@x.com")
    g.succeeded("a@x.com")
    g.failed("a@x.com")
    assert g.blocked_for("a@x.com") == 0
