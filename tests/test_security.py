"""The security building blocks, tested on their own."""
import os
import stat
import sys

import pytest

from app.security import (
    MIN_PASSWORD_LENGTH, USERNAME_RE, RateLimiter, generate_password, hash_password,
    load_or_create_secret, password_problem, verify_password,
)
from app.web.auth import safe_next


# ---- passwords ----

def test_correct_password_verifies_and_wrong_one_does_not():
    stored = hash_password("correct horse battery")
    assert verify_password("correct horse battery", stored)
    assert not verify_password("correct horse batterY", stored)
    assert not verify_password("", stored)


def test_hash_is_salted_and_never_contains_the_password():
    a, b = hash_password("same password 1"), hash_password("same password 1")
    assert a != b and "same password 1" not in a
    assert verify_password("same password 1", a) and verify_password("same password 1", b)


def test_unicode_passwords_work():
    stored = hash_password("पासवर्ड-পাসওয়ার্ড-1")
    assert verify_password("पासवर्ड-পাসওয়ার্ড-1", stored)


@pytest.mark.parametrize("broken", ["", "garbage", "scrypt$1$2$3", "md5$a$b$c$d$e", "scrypt$x$8$1$AAAA$AAAA", "scrypt$16384$8$1$!!!$!!!"])
def test_damaged_stored_hashes_fail_safely(broken):
    assert verify_password("anything", broken) is False


def test_password_rules():
    assert password_problem("short") and str(MIN_PASSWORD_LENGTH) in password_problem("short")
    assert password_problem("x" * (MIN_PASSWORD_LENGTH - 1))
    assert password_problem("x" * MIN_PASSWORD_LENGTH) is None
    assert password_problem("x" * 201)


def test_generated_passwords_are_long_random_and_readable():
    passwords = {generate_password() for _ in range(50)}
    assert len(passwords) == 50
    for p in passwords:
        assert len(p) == 14 and not set(p) & set("0O1lI")
        assert password_problem(p) is None


@pytest.mark.parametrize("name, ok", [("agent1", True), ("a.b-c_d", True), ("abc", True), ("ab", False), ("Admin", False),
                                      ("-bad", False), ("has space", False), ("x" * 51, False), ("a;drop", False)])
def test_username_rule(name, ok):
    assert bool(USERNAME_RE.match(name)) is ok


# ---- rate limiter ----

class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_limiter_allows_up_to_the_limit_then_refuses():
    clock = Clock()
    limiter = RateLimiter(3, 60, clock)
    assert [limiter.attempt("a") for _ in range(3)] == [None, None, None]
    wait = limiter.attempt("a")
    assert wait is not None and 1 <= wait <= 61


def test_limiter_frees_up_after_the_window():
    clock = Clock()
    limiter = RateLimiter(2, 60, clock)
    limiter.attempt("a"), limiter.attempt("a")
    assert limiter.attempt("a") is not None
    clock.now += 61
    assert limiter.attempt("a") is None


def test_refused_attempts_do_not_extend_the_wait():
    clock = Clock()
    limiter = RateLimiter(1, 60, clock)
    limiter.attempt("a")
    for _ in range(20):
        clock.now += 1
        assert limiter.attempt("a") is not None
    clock.now += 41     # 61 seconds after the only recorded event
    assert limiter.attempt("a") is None


def test_keys_are_independent_and_reset_works():
    clock = Clock()
    limiter = RateLimiter(1, 60, clock)
    limiter.attempt("a")
    assert limiter.attempt("b") is None
    assert limiter.attempt("a") is not None
    limiter.reset("a")
    assert limiter.attempt("a") is None


def test_retry_after_and_hit_can_be_used_separately():
    clock = Clock()
    limiter = RateLimiter(2, 60, clock)
    assert limiter.retry_after("a") is None
    limiter.hit("a"), limiter.hit("a")
    assert limiter.retry_after("a") is not None


def test_limiter_does_not_keep_memory_for_idle_keys():
    clock = Clock()
    limiter = RateLimiter(5, 10, clock, sweep_at=20)
    for i in range(100):
        limiter.hit(f"key{i}")
    clock.now += 11                      # every key above has now expired
    for i in range(30):
        limiter.hit(f"later{i}")         # new traffic triggers the clean-up
    assert len(limiter._events) <= 31


# ---- secret key ----

def test_secret_is_created_once_and_reused(tmp_path, monkeypatch):
    monkeypatch.delenv("HELPDESK_SECRET_KEY", raising=False)
    path = tmp_path / "data" / "secret.key"
    first = load_or_create_secret(path)
    assert len(first) == 64 and load_or_create_secret(path) == first


@pytest.mark.skipif(sys.platform == "win32", reason="file modes work differently on Windows")
def test_secret_file_is_private(tmp_path, monkeypatch):
    monkeypatch.delenv("HELPDESK_SECRET_KEY", raising=False)
    path = tmp_path / "secret.key"
    load_or_create_secret(path)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_secret_can_come_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("HELPDESK_SECRET_KEY", "from-environment")
    assert load_or_create_secret(tmp_path / "nothing.key") == "from-environment"
    assert not (tmp_path / "nothing.key").exists()


# ---- redirect safety ----

@pytest.mark.parametrize("target, expected", [
    ("/queues/3", "/queues/3"), ("/tickets/HD-000001?x=1", "/tickets/HD-000001?x=1"),
    ("https://evil.example/", "/queues"), ("//evil.example", "/queues"), ("/\\evil.example", "/queues"),
    ("javascript:alert(1)", "/queues"), ("", "/queues"), ("/login", "/queues"), ("/login?next=/x", "/queues"),
])
def test_safe_next_only_allows_paths_on_this_site(target, expected):
    assert safe_next(target) == expected
