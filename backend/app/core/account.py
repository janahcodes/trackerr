"""Account safety: password rules and slowing down password guessing."""
import time

MIN_LENGTH = 10
TOO_COMMON = {"password", "passw0rd", "1234567890", "qwertyuiop", "trackerr", "iloveyou", "letmein", "welcome", "abc123", "123456789"}


def password_problem(password: str, email: str = "", username: str = "") -> str | None:
    """None if the password is fine, else a short reason to show."""
    p = password or ""
    if len(p) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    low = p.lower()
    if low in TOO_COMMON or any(low.startswith(c) and len(set(low[len(c):])) <= 1 for c in TOO_COMMON):
        return "That password is too common."
    if len(set(p)) < 4:
        return "Use more different characters."
    for own in (email.split("@")[0].lower() if email else "", (username or "").lower()):
        if len(own) >= 4 and own in low:
            return "Don't put your email or username in your password."
    return None


class LoginGuard:
    """After MAX_FAILS wrong passwords for one email within WINDOW_S, refuse that email for
    the rest of the window, so passwords cannot be guessed quickly. Kept in memory: a restart
    clears it, which is fine for a one-person, self-hosted app."""
    MAX_FAILS = 5
    WINDOW_S = 15 * 60

    def __init__(self, clock=time.monotonic):
        self.clock, self.fails = clock, {}

    def _recent(self, key):
        now = self.clock()
        self.fails[key] = [t for t in self.fails.get(key, []) if now - t < self.WINDOW_S]
        return self.fails[key]

    def blocked_for(self, key: str) -> int:
        """Seconds until this email may try again (0 = allowed)."""
        recent = self._recent(key)
        if len(recent) < self.MAX_FAILS:
            return 0
        return int(self.WINDOW_S - (self.clock() - recent[0])) + 1

    def failed(self, key: str):
        self._recent(key).append(self.clock())

    def succeeded(self, key: str):
        self.fails.pop(key, None)
