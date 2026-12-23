"""core.db_connector — centralised PostgreSQL connection.

`connect(ctx)` is a context manager. `diagnose(ctx)` probes server version,
current database, and visible schemas (lifted from
`_legacy/orphans/test_connection.py`).
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from .loader import ProjectContext

try:  # pragma: no cover — soft dependency
    import psycopg2
except ImportError:  # pragma: no cover
    psycopg2 = None  # type: ignore[assignment]


@contextmanager
def connect(ctx: ProjectContext) -> Iterator[Any]:
    """Yield an open psycopg2 connection from the project's DB config."""
    if psycopg2 is None:
        raise RuntimeError("psycopg2 not installed. `pip install psycopg2-binary`.")
    if ctx.db is None:
        raise RuntimeError(
            f"Project '{ctx.project}' has no `db` block in project.yaml; "
            f"this tool requires a DB connection."
        )
    kwargs: dict[str, Any] = dict(
        host=ctx.db.host,
        port=ctx.db.port,
        dbname=ctx.db.name,
        user=ctx.db.user,
        password=ctx.db.password,
    )
    schema = getattr(ctx.db, "schema", "")
    if schema:
        kwargs["options"] = f"-c search_path={schema}"
    conn = psycopg2.connect(**kwargs)
    try:
        yield conn
    finally:
        conn.close()


def diagnose(ctx: ProjectContext) -> dict:
    """Return server version, current database, and schema names."""
    with connect(ctx) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT version()")
            version = cur.fetchone()[0]
            cur.execute("SELECT current_database()")
            current_db = cur.fetchone()[0]
            cur.execute(
                "SELECT schema_name FROM information_schema.schemata "
                "WHERE schema_name NOT LIKE 'pg_%' AND schema_name <> 'information_schema' "
                "ORDER BY schema_name"
            )
            schemas = [row[0] for row in cur.fetchall()]
    return {"version": version, "database": current_db, "schemas": schemas}
