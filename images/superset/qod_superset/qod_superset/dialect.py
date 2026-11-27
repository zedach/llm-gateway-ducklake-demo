"""SQLAlchemy 1.4 dialect for Quack on Demand over Arrow Flight SQL.

Builds on flightsql-dbapi, from the zedach/flightsql-dbapi fork: QoD needs the routing headers
(tenant, pool, and optionally branch) on the Basic-auth handshake itself, which flightsql-dbapi
0.2.2 sends without them. The fork sends them; upstream is archived.

URL: qod://user:password@host:31338?tenant=acme&pool=bi[&branch=name][&tls=true]
 or: qod://host:31338?tenant=acme&pool=bi&token=<jwt>  (a bearer token instead of a password;
     see identity.py, which signs one per Superset user)

With tls=true the server certificate is verified. `tls_verify=false` turns that off; use it
only against a self-signed certificate you trust, never on a network you do not control,
since the principal's password travels over that connection.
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
        client = FlightSQLClient(
            host=url.host,
            port=url.port or 31338,
            # a token replaces the password: no Basic handshake then
            user=None if token else url.username,
            password=None if token else url.password,
            token=token,
            insecure=not tls,
            disable_server_verification=tls and not verify,
            metadata={k: q[k] for k in ROUTING_HEADERS if q.get(k)},
        )
        return [[client], {}]
