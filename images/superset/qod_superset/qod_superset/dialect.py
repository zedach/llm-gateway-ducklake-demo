"""SQLAlchemy 1.4 dialect for Quack on Demand over Arrow Flight SQL.

Builds on flightsql-dbapi 0.2.2 from PyPI; its upstream project is archived.

Token only. QoD needs the routing headers (tenant, pool, and optionally branch) on the
Basic-auth handshake, and flightsql-dbapi 0.2.2 sends that handshake without them: a
qod://user:password@... URL does not work, and the dialect raises a ValueError for any URL
without a token.

URL: qod://host:31338?tenant=acme&pool=bi&token=<jwt>[&branch=name][&tls=true]
     (identity.py signs a token per Superset user)

With tls=true the server certificate is verified. `tls_verify=false` turns that off; use it
only against a self-signed certificate you trust, never on a network you do not control,
since the bearer token travels over that connection.
"""
from typing import List

from flightsql.client import FlightSQLClient
from flightsql.sqlalchemy import DataFusionDialect
from sqlalchemy.engine import URL

ROUTING_HEADERS = ("tenant", "pool", "branch")


class QoDDialect(DataFusionDialect):
    name = "qod"
    driver = "flightsql"

    def create_connect_args(self, url: URL) -> List:
        q = {k.lower(): v for k, v in url.query.items()}
        tls = q.get("tls", "false").lower() == "true"
        verify = q.get("tls_verify", "true").lower() != "false"
        token = q.get("token")
        if not token:
            raise ValueError("qod:// needs a token: a user and password do not work with this dialect "
                             "(QoD needs the routing headers on the Basic handshake, which flightsql-dbapi omits)")
        client = FlightSQLClient(
            host=url.host,
            port=url.port or 31338,
            token=token,
            insecure=not tls,
            disable_server_verification=tls and not verify,
            metadata={k: q[k] for k in ROUTING_HEADERS if q.get(k)},
        )
        return [[client], {}]
