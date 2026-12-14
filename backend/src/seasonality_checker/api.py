"""The HTTP API: thin wrappers around recipe_checker.

    POST /recipes/check               check a recipe by URL
    POST /recipes/{recipe_id}/recheck  send selected lines to Claude (rate limited)
    GET  /health                      server is up and can reach the database

Run locally, then try the routes at http://127.0.0.1:8000/docs
    uvicorn seasonality_checker.api:app --reload

Errors are returned as {"detail": "<message>"}, the same shape FastAPI uses for its own.
"""

import logging
import os
import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import AnyHttpUrl, BaseModel, Field

from seasonality_checker import db, recipe_checker, scraper
from seasonality_checker.matching import llm
from seasonality_checker.recipe_checker import RecipeResult

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Browser origins allowed to call the API, comma-separated (the Vite dev server by default)
ALLOWED_ORIGINS = os.environ.get("ALLOWED_ORIGINS", "http://localhost:5173").split(",")

RECHECKS_PER_HOUR = 20


class RateLimiter:
    """At most `limit` calls per `window` seconds for each key (a client IP address).

    Kept in memory, so the count is per server process and resets on restart.
    """

    def __init__(self, limit: int, window: float, clock: Callable[[], float] = time.monotonic):
        self.limit = limit
        self.window = window
        self.clock = clock
        self._calls: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> float | None:
        """Record a call and return None, or return the seconds to wait if over the limit."""
        now = self.clock()
        with self._lock:
            calls = self._calls.setdefault(key, deque())
            while calls and calls[0] <= now - self.window:
                calls.popleft()
            if len(calls) >= self.limit:
                return calls[0] + self.window - now
            calls.append(now)
            return None


recheck_limiter = RateLimiter(RECHECKS_PER_HOUR, 60 * 60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    db.close_all()


app = FastAPI(title="Seasonality Checker", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


# --- Requests --------------------------------------------------------------------


class CheckRequest(BaseModel):
    url: AnyHttpUrl
    postcode: str = Field(max_length=10, examples=["3000"])
    month: int | None = Field(default=None, ge=1, le=12, description="Defaults to this month")


class RecheckRequest(BaseModel):
    lines: list[int] = Field(
        max_length=recipe_checker.MAX_RECHECK_LINES, description="Line indices to send to Claude"
    )
    postcode: str = Field(max_length=10, examples=["3000"])
    month: int | None = Field(default=None, ge=1, le=12, description="Defaults to this month")


# --- Routes ------------------------------------------------------------------------
# Plain `def` (not `async def`): the database, scraper and Claude calls block, so FastAPI runs
# these in a thread pool where they can't hold up other requests.


@app.post("/recipes/check")
def check(body: CheckRequest) -> RecipeResult:
    return recipe_checker.check_recipe(str(body.url), body.postcode, body.month)


@app.post("/recipes/{recipe_id}/recheck")
def recheck(recipe_id: int, body: RecheckRequest, request: Request) -> RecipeResult:
    wait = recheck_limiter.check(request.client.host if request.client else "unknown")
    if wait is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many rechecks, try again later",
            headers={"Retry-After": str(int(wait) + 1)},
        )
    return recipe_checker.recheck_lines(recipe_id, body.lines, body.postcode, body.month)


@app.get("/health")
def health() -> dict[str, str]:
    try:
        with db.get_connection() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception as error:
        logger.exception("Health check couldn't reach the database")
        raise HTTPException(status_code=503, detail="Database unavailable") from error
    return {"status": "ok"}


# --- Errors ------------------------------------------------------------------------
# The most specific handler wins, so RecipeNotFound gets 404 and other RecipeCheckErrors 422.


@app.exception_handler(recipe_checker.RecipeNotFound)
async def recipe_not_found(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=404)


@app.exception_handler(recipe_checker.RecipeCheckError)
async def invalid_request(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=422)


@app.exception_handler(scraper.ScrapeFailed)
async def scrape_failed(request: Request, error: Exception) -> JSONResponse:
    logger.warning("%s", error)
    return JSONResponse({"detail": "Couldn't load the recipe page, try again later"}, status_code=502)


@app.exception_handler(llm.LlmFailed)
async def llm_failed(request: Request, error: Exception) -> JSONResponse:
    logger.error("%s", error)
    return JSONResponse({"detail": "The recheck failed, try again later"}, status_code=502)
