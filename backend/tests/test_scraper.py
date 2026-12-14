"""Tests for the scraper's handling of unsupported sites and network errors (no network used).

Run:
    pytest tests/test_scraper.py
"""

import pytest
import requests

from seasonality_checker import scraper


@pytest.fixture
def fetched(monkeypatch):
    """Record every URL fetched; each fetch fails like a timeout."""
    urls = []

    def get(url, **kwargs):
        urls.append(url)
        assert kwargs["timeout"] == scraper.TIMEOUT_SECONDS
        raise requests.Timeout("timed out")

    monkeypatch.setattr(scraper.requests, "get", get)
    return urls


@pytest.mark.parametrize(
    "url",
    ["https://example.com/recipe", "http://169.254.169.254/latest/meta-data", "http://localhost:8000/"],
)
def test_unsupported_sites_are_never_fetched(fetched, url):
    assert scraper.scrape_ingredients(url) == []
    assert fetched == []


def test_network_errors_raise_scrape_failed(fetched):
    with pytest.raises(scraper.ScrapeFailed):
        scraper.scrape_ingredients("https://www.recipetineats.com/pavlova-bombs/")
    assert len(fetched) == 1
