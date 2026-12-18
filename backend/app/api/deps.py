from __future__ import annotations

from app.db.session import get_db
from app.services.runtime import Runtime, get_runtime


def db_dep():
    yield from get_db()


def runtime_dep() -> Runtime:
    return get_runtime()
