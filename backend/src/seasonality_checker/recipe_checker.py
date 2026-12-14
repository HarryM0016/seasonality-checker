"""Checks a recipe: the two entry points the API routes will call.

    check_recipe(url, postcode)                 scrape (or load) -> lookup -> seasonality -> score
    recheck_lines(recipe_id, indices, postcode) Claude on the lines the user selected -> save -> same result

The lookup runs on every request (it's fast and picks up new aliases). Scraped text and
Claude's results are stored in the `recipe` table, since those are slow or cost money.
Seasonality and scores depend on the user's postcode and month, so they're never stored.
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from seasonality_checker import recipe_store, scraper, seasonality
from seasonality_checker.matching import alias_suggestions, llm, lookup

MAX_RECHECK_LINES = 10

TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


# --- Errors (the API will turn these into 4xx responses) -----------------------


class RecipeCheckError(Exception):
    """Base class: something about the request is wrong, not the server."""


class UnknownPostcode(RecipeCheckError):
    pass


class UnsupportedRecipe(RecipeCheckError):
    """The page couldn't be scraped, or it has no ingredient list."""


class RecipeNotFound(RecipeCheckError):
    pass


class InvalidRecheck(RecipeCheckError):
    pass


# --- Results -------------------------------------------------------------------


@dataclass(frozen=True)
class LineResult:
    index: int
    text: str
    produce: list[str]
    method: Literal[
        "lookup", "llm", "none"
    ]  # "llm": Claude checked it (produce may be [])


@dataclass(frozen=True)
class ProduceResult:
    name: str
    # season_start/season_end are months 1-12; the season runs over New Year when end < start.
    # Both are None when there's no season: in_season is then False if it isn't grown in this
    # climate, or None if there's no seasonality data at all.
    season_start: int | None
    season_end: int | None
    in_season: bool | None  # in the requested month


@dataclass(frozen=True)
class RecipeResult:
    recipe_id: int
    url: str
    month: int
    lines: list[LineResult]
    produce: list[ProduceResult]
    monthly_scores: list[float]  # index 0 = January


# --- Entry points ----------------------------------------------------------------


def check_recipe(url: str, postcode: str, month: int | None = None) -> RecipeResult:
    climate_id = _climate_for(postcode)  # validate before doing any slow work
    month = _validate_month(month)
    url = normalise_url(url)

    stored = recipe_store.get_by_url(url)
    if stored is None:
        texts = scraper.scrape_ingredients(url)
        if not texts:
            raise UnsupportedRecipe(f"No ingredients found at {url}")
        stored = recipe_store.insert(url, texts)

    return _build_result(stored, climate_id, month)


def recheck_lines(
    recipe_id: int, indices: list[int], postcode: str, month: int | None = None
) -> RecipeResult:
    climate_id = _climate_for(postcode)
    month = _validate_month(month)

    stored = recipe_store.get_by_id(recipe_id)
    if stored is None:
        raise RecipeNotFound(f"Recipe {recipe_id} not found")

    indices = sorted(set(indices))
    if not indices:
        raise InvalidRecheck("Select at least one line")
    if len(indices) > MAX_RECHECK_LINES:
        raise InvalidRecheck(f"Select at most {MAX_RECHECK_LINES} lines")
    if indices[0] < 0 or indices[-1] >= len(stored.lines):
        raise InvalidRecheck("Line index out of range")

    texts = [stored.lines[i].text for i in indices]
    matches = llm.match_lines(texts)
    stored = recipe_store.save_llm_results(
        recipe_id,
        {
            index: [match.produce for match in found]
            for index, found in zip(indices, matches)
        },
    )

    alias_suggestions.save_suggestions(texts, matches)

    return _build_result(stored, climate_id, month)


# --- Helpers ----------------------------------------------------------------------


def normalise_url(url: str) -> str:
    """One cache key per recipe: drop the #fragment and tracking parameters, lowercase the host.

    "HTTPS://www.RecipeTinEats.com/pavlova/?utm_source=x#recipe" -> "https://www.recipetineats.com/pavlova/"
    """
    parts = urlsplit(url.strip())
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS
    ]
    return urlunsplit(
        (
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path or "/",
            urlencode(query),
            "",
        )
    )


def _climate_for(postcode: str) -> int:
    climate_id = seasonality.get_climate_id(postcode)
    if climate_id is None:
        raise UnknownPostcode(f"Unknown postcode: {postcode!r}")
    return climate_id


def _validate_month(month: int | None) -> int:
    if month is None:
        return date.today().month
    if not 1 <= month <= 12:
        raise RecipeCheckError("Month must be between 1 and 12")
    return month


def _build_result(
    stored: recipe_store.StoredRecipe, climate_id: int, month: int
) -> RecipeResult:
    lookup_matches = lookup.match_lines([line.text for line in stored.lines])

    lines = []
    for index, (line, found) in enumerate(zip(stored.lines, lookup_matches)):
        if (
            line.llm is not None
        ):  # the user asked Claude to check this line; its answer wins
            lines.append(LineResult(index, line.text, line.llm, "llm"))
        elif found:
            lines.append(LineResult(index, line.text, found, "lookup"))
        else:
            lines.append(LineResult(index, line.text, [], "none"))

    # Unique produce across the recipe, in the order it first appears
    produce_names = list(dict.fromkeys(name for line in lines for name in line.produce))

    seasons = seasonality.get_seasonality(produce_names, climate_id)
    by_name = {season.name: season for season in seasons}
    produce = []
    for name in produce_names:
        season = by_name.get(name)
        if season is None:
            produce.append(ProduceResult(name, None, None, None))
        elif not season.grows_here:
            produce.append(
                ProduceResult(
                    name,
                    None,
                    None,
                    False,
                )
            )
        else:
            produce.append(
                ProduceResult(
                    name,
                    season.season_start,
                    season.season_end,
                    season.is_in_season(month),
                )
            )

    return RecipeResult(
        recipe_id=stored.id,
        url=stored.url,
        month=month,
        lines=lines,
        produce=produce,
        monthly_scores=seasonality.score_recipe(seasons),
    )
