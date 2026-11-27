"""Arrow Flight SQL access to QoD through ADBC.

QoD routes every session by the `tenant` and `pool` call headers (plus `branch` for a branch),
and needs them on the Basic-auth handshake too.
"""
import time
from collections.abc import Sequence

import adbc_driver_flightsql.dbapi as flight_sql
from adbc_driver_flightsql import DatabaseOptions

from gateway_demo import config

HEADER = DatabaseOptions.RPC_CALL_HEADER_PREFIX.value


def connect(user: str, password: str, *, branch: str | None = None, superuser: bool = False,
            host: str | None = None, port: int | None = None):
    headers = {"tenant": config.TENANT, "pool": config.POOL}
    if branch:
        headers["branch"] = branch
    if superuser:
        headers["superuser"] = "true"
    db_kwargs = {"username": user, "password": password}
    db_kwargs.update({HEADER + k: v for k, v in headers.items()})
    uri = f"grpc://{host or config.qod_host()}:{port or config.flight_port()}"
    return flight_sql.connect(uri, db_kwargs=db_kwargs, autocommit=True)


# Errors after which a statement can be sent again: the pool is starting, or DuckLake refused the
# commit because another writer committed to the same table first (nothing was written).
TRANSIENT = ("Unavailable", "no node with role", "resuming", "still starting", "is starting", "ConnectException",
             "concurrent write conflict")


def query(conn, sql: str, retry_for: float = 0) -> list[tuple]:
    """Run one statement and fetch its rows. With retry_for > 0, retry errors that mean the
    pool is still starting (a fresh pool reports ready a moment before its node routes)."""
    deadline = time.time() + retry_for
    while True:
        try:
            with conn.cursor() as cur:
                cur.execute(sql)
                return cur.fetchall()
        except Exception as e:  # noqa: BLE001 - ADBC raises several classes for the same cause
            if time.time() >= deadline or not any(t in str(e) for t in TRANSIENT):
                raise
            time.sleep(3)


def execute_many(conn, statements: Sequence[str]) -> None:
    for sql in statements:
        query(conn, sql)
