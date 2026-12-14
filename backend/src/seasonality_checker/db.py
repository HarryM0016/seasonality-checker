"""Database connections, reused across requests.

Opening a connection to Neon takes ~135 ms (~1 s if the database was asleep), and one request
uses the database several times, so connections are kept open and handed out again.

    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(...)

The block's changes are committed if it succeeds and rolled back if it raises.
"""

import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

import psycopg2
from dotenv import load_dotenv
from psycopg2.extensions import TRANSACTION_STATUS_IDLE
from psycopg2.extensions import connection as Connection

MAX_CONNECTIONS = 10

# Neon closes connections when the database goes to sleep (after about 5 idle minutes), so a
# connection that hasn't been used for this long is tested before it's handed out.
CHECK_AFTER_IDLE_SECONDS = 60

_idle: list[tuple[Connection, float]] = []  # (open connection, when it was last returned)
_idle_lock = threading.Lock()
_slots = threading.BoundedSemaphore(MAX_CONNECTIONS)  # wait for a free connection when all are busy


@contextmanager
def get_connection() -> Iterator[Connection]:
    with _slots:
        connection = _borrow()
        try:
            yield connection
            connection.commit()
        except Exception:
            _rollback_quietly(connection)
            raise
        finally:
            _give_back(connection)


def close_all() -> None:
    """Close the idle connections (when the server shuts down)."""
    with _idle_lock:
        connections = [connection for connection, _ in _idle]
        _idle.clear()
    for connection in connections:
        connection.close()


def _borrow() -> Connection:
    while True:
        with _idle_lock:
            if not _idle:
                break
            connection, last_used = _idle.pop()  # most recently used first
        if connection.closed:
            continue
        if time.monotonic() - last_used < CHECK_AFTER_IDLE_SECONDS or _is_alive(connection):
            return connection
        connection.close()
    return psycopg2.connect(_database_url(), connect_timeout=10)


def _give_back(connection: Connection) -> None:
    """Keep the connection for reuse, unless it's broken or mid-transaction."""
    if connection.closed or connection.info.transaction_status != TRANSACTION_STATUS_IDLE:
        connection.close()
        return
    with _idle_lock:
        _idle.append((connection, time.monotonic()))


def _is_alive(connection: Connection) -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        connection.rollback()
        return True
    except psycopg2.Error:
        return False


def _rollback_quietly(connection: Connection) -> None:
    """Roll back, without letting a dead connection hide the error that caused the rollback."""
    try:
        connection.rollback()
    except psycopg2.Error:
        connection.close()


@lru_cache(maxsize=1)
def _database_url() -> str:
    load_dotenv()
    return os.environ["DATABASE_URL"]
