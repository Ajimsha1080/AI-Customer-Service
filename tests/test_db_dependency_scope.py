"""The write session must commit *before* the response is sent.

With FastAPI's default (request) scope, a yield dependency exits after the response
has gone out. For ``get_db`` that means a client can receive 200 for a write whose
commit later fails, and a fast follow-up request (e.g. the first page load after
login) can run before the login session row is committed. Every route must therefore
use ``Depends(get_db, scope="function")``.
"""
import pathlib
import re

from fastapi.routing import APIRoute

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_no_request_scoped_get_db_in_source():
    offenders = []
    for base in ("apps", "services"):
        for path in (ROOT / base).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for m in re.finditer(r"Depends\(\s*get_db\s*\)", text):
                line = text.count("\n", 0, m.start()) + 1
                offenders.append(f"{path.relative_to(ROOT)}:{line}")
    assert not offenders, "Use Depends(get_db, scope=\"function\"): " + ", ".join(offenders)


def test_every_route_uses_function_scoped_get_db():
    from apps.api.main import app
    from services.database.session import get_db

    def walk(dependant):
        for sub in dependant.dependencies:
            yield sub
            yield from walk(sub)

    bad = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for dep in walk(route.dependant):
            if dep.call is get_db and getattr(dep, "scope", None) != "function":
                bad.append(f"{','.join(sorted(route.methods))} {route.path}")
    assert not bad, f"Routes with request-scoped get_db: {sorted(set(bad))}"
