"""Tests for the HTTP layer: request validation, status codes and rate limiting.

recipe_checker and the database are replaced with fakes, so no database or API key is needed.
What the checker itself does is tested in test_recipe_checker.py.

Run:
    pytest tests/test_api.py
"""

from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from seasonality_checker import api, recipe_checker, scraper
from seasonality_checker.matching import llm
from seasonality_checker.recipe_checker import LineResult, ProduceResult, RecipeResult

RESULT = RecipeResult(
    recipe_id=1,
    url="https://www.recipetineats.com/pavlova-bombs/",
    month=1,
    lines=[LineResult(0, "1 mango", ["mango"], "lookup"), LineResult(1, "1 cup sugar", [], "none")],
    produce=[ProduceResult("mango", 10, 3, True)],
    monthly_scores=[1.0] * 12,
)

CHECK = {"url": "https://www.recipetineats.com/pavlova-bombs/", "postcode": "3000", "month": 1}
RECHECK = {"lines": [1], "postcode": "3000"}


@pytest.fixture
def calls(monkeypatch):
    """Replace the checker with fakes that record their arguments and return RESULT."""
    calls = []

    def check_recipe(*args):
        calls.append(("check", args))
        return RESULT

    def recheck_lines(*args):
        calls.append(("recheck", args))
        return RESULT

    monkeypatch.setattr(recipe_checker, "check_recipe", check_recipe)
    monkeypatch.setattr(recipe_checker, "recheck_lines", recheck_lines)
    monkeypatch.setattr(api, "recheck_limiter", api.RateLimiter(limit=2, window=60))
    return calls


@pytest.fixture
def client():
    return TestClient(api.app)


def fail_with(monkeypatch, name, error):
    def raise_error(*args):
        raise error

    monkeypatch.setattr(recipe_checker, name, raise_error)


# --- Routes ------------------------------------------------------------------------


def test_check(client, calls):
    response = client.post("/recipes/check", json=CHECK)

    assert response.status_code == 200
    assert calls == [("check", (CHECK["url"], "3000", 1))]
    body = response.json()
    assert body["lines"][0] == {"index": 0, "text": "1 mango", "produce": ["mango"], "method": "lookup"}
    assert body["produce"] == [
        {"name": "mango", "season_start": 10, "season_end": 3, "in_season": True}
    ]


def test_month_is_optional(client, calls):
    client.post("/recipes/check", json={"url": CHECK["url"], "postcode": "3000"})
    assert calls == [("check", (CHECK["url"], "3000", None))]


def test_recheck(client, calls):
    response = client.post("/recipes/1/recheck", json=RECHECK)

    assert response.status_code == 200
    assert calls == [("recheck", (1, [1], "3000", None))]


@pytest.mark.parametrize(
    "path, body",
    [
        ("/recipes/check", {**CHECK, "url": "not a url"}),
        ("/recipes/check", {**CHECK, "url": "ftp://example.com/recipe"}),
        ("/recipes/check", {**CHECK, "month": 13}),
        ("/recipes/check", {"url": CHECK["url"]}),  # no postcode
        ("/recipes/1/recheck", {**RECHECK, "lines": list(range(11))}),
        ("/recipes/abc/recheck", RECHECK),
    ],
    ids=["bad-url", "not-http", "bad-month", "no-postcode", "too-many-lines", "bad-recipe-id"],
)
def test_invalid_request_is_rejected_before_the_checker(client, calls, path, body):
    assert client.post(path, json=body).status_code == 422
    assert calls == []


# --- Errors ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "error, status",
    [
        (recipe_checker.UnknownPostcode("Unknown postcode: '9999'"), 422),
        (recipe_checker.UnsupportedRecipe("No ingredients found"), 422),
        (recipe_checker.RecipeCheckError("Month must be between 1 and 12"), 422),
        (scraper.ScrapeFailed("Couldn't fetch: timeout"), 502),
    ],
    ids=["unknown-postcode", "unsupported", "check-error", "scrape-failed"],
)
def test_check_errors(client, monkeypatch, error, status):
    fail_with(monkeypatch, "check_recipe", error)

    response = client.post("/recipes/check", json=CHECK)

    assert response.status_code == status
    assert response.json()["detail"]


@pytest.mark.parametrize(
    "error, status",
    [
        (recipe_checker.RecipeNotFound("Recipe 1 not found"), 404),
        (recipe_checker.InvalidRecheck("Line index out of range"), 422),
        (llm.LlmFailed("Claude API error: overloaded"), 502),
    ],
    ids=["not-found", "invalid", "claude-failed"],
)
def test_recheck_errors(client, calls, monkeypatch, error, status):
    fail_with(monkeypatch, "recheck_lines", error)

    response = client.post("/recipes/1/recheck", json=RECHECK)

    assert response.status_code == status
    assert response.json()["detail"]


def test_server_errors_dont_reveal_details(client, calls, monkeypatch):
    fail_with(monkeypatch, "recheck_lines", llm.LlmFailed("Claude API error: secret internals"))

    response = client.post("/recipes/1/recheck", json=RECHECK)

    assert "secret" not in response.text


# --- Rate limiting -----------------------------------------------------------------


def test_recheck_is_rate_limited(client, calls):
    statuses = [client.post("/recipes/1/recheck", json=RECHECK).status_code for _ in range(3)]

    assert statuses == [200, 200, 429]
    assert len(calls) == 2  # the third never reached the checker


def test_rate_limit_says_when_to_retry(client, calls):
    for _ in range(3):
        response = client.post("/recipes/1/recheck", json=RECHECK)

    assert 0 < int(response.headers["Retry-After"]) <= 60


def test_check_is_not_rate_limited(client, calls):
    statuses = {client.post("/recipes/check", json=CHECK).status_code for _ in range(5)}
    assert statuses == {200}


def test_rate_limiter_window_slides():
    now = [0.0]
    limiter = api.RateLimiter(limit=2, window=60, clock=lambda: now[0])

    assert limiter.check("a") is None
    now[0] = 30
    assert limiter.check("a") is None
    assert limiter.check("a") == 30  # full: the first call expires in 30 s
    assert limiter.check("b") is None  # other clients are counted separately
    now[0] = 60
    assert limiter.check("a") is None  # first call has expired


# --- Health ------------------------------------------------------------------------


class FakeCursor:
    def __init__(self, fail):
        self.fail = fail

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql):
        if self.fail:
            raise ConnectionError("database asleep")


def fake_connection(fail):
    @contextmanager
    def get_connection():
        yield type("FakeConnection", (), {"cursor": lambda self: FakeCursor(fail)})()

    return get_connection


def test_health(client, monkeypatch):
    monkeypatch.setattr(api.db, "get_connection", fake_connection(fail=False))
    response = client.get("/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_health_when_database_is_down(client, monkeypatch):
    monkeypatch.setattr(api.db, "get_connection", fake_connection(fail=True))
    assert client.get("/health").status_code == 503
