"""URL shortener — the teaching app for autoscaling-cache-demo.

Two request paths, deliberately asymmetric to make the caching/replica
pattern concrete rather than theoretical:

  POST /links   — WRITE path. Always hits the RDS primary (DB_WRITE_HOST).
                  Never touches the cache; a write invalidates nothing
                  because nothing's cached yet for a brand-new code.

  GET /{code}   — READ path (the hot one — every redirect click). Checks
                  Redis first. On a hit, redirects without touching
                  Postgres at all. On a miss, reads the RDS *read replica*
                  (DB_READ_HOST) — never the primary — then populates the
                  cache with a TTL so the next N clicks in that window are
                  cache hits.

This is "read-through caching" (docs/AUTOSCALING_CACHE_PRIMER.md): the app
owns the cache-population logic, as opposed to a cache that sits
transparently in front of the database and populates itself.
"""
import os
import secrets as secrets_module
import string
from contextlib import asynccontextmanager

import psycopg2
import psycopg2.extras
import redis
from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

CACHE_TTL_SECONDS = 300
CODE_ALPHABET = string.ascii_letters + string.digits
CODE_LENGTH = 7

_redis_client: redis.Redis | None = None


def _redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(
            host=os.environ["REDIS_HOST"],
            port=int(os.environ.get("REDIS_PORT", "6379")),
            decode_responses=True,
            socket_connect_timeout=2,
        )
    return _redis_client


def _db_connect(host_env: str):
    return psycopg2.connect(
        host=os.environ[host_env],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connect_timeout=3,
    )


def _ensure_schema() -> None:
    """Runs once at startup against the primary. A real deployment would
    use a migration tool (alembic, matching this repo's own pattern) —
    inlined here to keep the demo app to one file."""
    with _db_connect("DB_WRITE_HOST") as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS links (
                    code TEXT PRIMARY KEY,
                    destination_url TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
        conn.commit()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    _ensure_schema()
    yield


app = FastAPI(title="autoscaling-cache-demo shortener", lifespan=_lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


class CreateLinkIn(BaseModel):
    url: str


@app.post("/links", status_code=201)
def create_link(payload: CreateLinkIn):
    """WRITE path — always the primary."""
    code = "".join(secrets_module.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    with _db_connect("DB_WRITE_HOST") as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO links (code, destination_url) VALUES (%s, %s)",
                (code, payload.url),
            )
        conn.commit()
    return {"code": code, "short_path": f"/{code}"}


@app.get("/{code}")
def redirect(code: str):
    """READ path — cache first, replica on miss."""
    cache_key = f"short:{code}"
    cached = _redis().get(cache_key)
    if cached is not None:
        return RedirectResponse(url=cached, status_code=302)

    with (
        _db_connect("DB_READ_HOST") as conn,
        conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur,
    ):
        cur.execute("SELECT destination_url FROM links WHERE code = %s", (code,))
        row = cur.fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail=f"no link for code '{code}'")

    _redis().setex(cache_key, CACHE_TTL_SECONDS, row["destination_url"])
    return RedirectResponse(url=row["destination_url"], status_code=302)
