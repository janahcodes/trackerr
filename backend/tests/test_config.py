import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_example_key_is_refused(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("TRACKERR_DEV", raising=False)
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(_env_file=None)


def test_short_key_is_refused():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, SECRET_KEY="abc123")


def test_random_key_is_accepted():
    assert Settings(_env_file=None, SECRET_KEY="a" * 64).SECRET_KEY == "a" * 64


def test_dev_mode_allows_example_key():
    assert Settings(_env_file=None, TRACKERR_DEV=True).TRACKERR_DEV
