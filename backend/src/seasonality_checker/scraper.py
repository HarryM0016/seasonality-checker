"""Fetch a recipe page and pull out its ingredient lines."""

import recipe_scrapers
import requests
from recipe_scrapers._exceptions import RecipeScrapersExceptions

TIMEOUT_SECONDS = 5


class ScrapeFailed(Exception):
    """The page couldn't be fetched: network error, timeout or an error status."""


def scrape_ingredients(url: str) -> list[str]:
    """The raw ingredient lines from a recipe page, or [] if the site isn't supported or the
    page has no recipe on it.

    Unsupported sites are rejected before anything is fetched. That's faster, and it stops the
    server being used to request arbitrary URLs (such as addresses on its own network).
    """
    if not recipe_scrapers.scraper_exists_for(url):
        return []

    try:
        response = requests.get(
            url, headers=recipe_scrapers.HEADERS, timeout=TIMEOUT_SECONDS
        )
        response.raise_for_status()
    except requests.RequestException as error:
        raise ScrapeFailed(f"Couldn't fetch {url}: {error}") from error

    try:
        return recipe_scrapers.scrape_html(response.text, org_url=url).ingredients()
    except RecipeScrapersExceptions:  # a supported site, but not a recipe page
        return []
