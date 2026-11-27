"""Superset settings for the demo (demo-only secrets; see docs/guide/production.md)."""
import os

from qod_superset.identity import make_mutator, parse_principals

SECRET_KEY = os.environ.get("SUPERSET_SECRET_KEY", "demo-only-superset-secret-key-change-me")
SQLALCHEMY_DATABASE_URI = os.environ["SUPERSET_DATABASE_URI"]
# The bootstrap drives Superset through its REST API with a bearer token.
WTF_CSRF_ENABLED = False
# Dashboard access by role: support_lead and ops open their dashboards without any data permission
# in Superset; which rows they get is decided by QoD.
FEATURE_FLAGS = {"DASHBOARD_RBAC": True}
# Every query reads QoD live as the signed-in user: no result is cached, so none can be served
# to another user.
CACHE_CONFIG = {"CACHE_TYPE": "NullCache"}
DATA_CACHE_CONFIG = {"CACHE_TYPE": "NullCache"}
SQLLAB_TIMEOUT = 120
SUPERSET_WEBSERVER_TIMEOUT = 120

# Each Superset user queries QoD as one QoD principal: a password-less qod:// connection gets a
# short-lived token signed for that principal (images/superset/qod_superset/identity.py).
DB_CONNECTION_MUTATOR = make_mutator(
    parse_principals(os.environ.get("QOD_SUPERSET_PRINCIPALS", "admin:analyst,support_lead:support_lead,ops:ops")),
    os.environ["QOD_JWT_SECRET"],
)
