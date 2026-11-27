# syntax=docker/dockerfile:1
# Superset 6.1.0 (Python 3.12) with a dialect and engine spec for Quack on Demand over Flight SQL.
#
# Superset 6.1.0 ships SQLAlchemy 1.4.54, and sqlalchemy-adbc requires SQLAlchemy >= 2.0, so the
# image uses flightsql-dbapi (SQLAlchemy < 2.0) plus qod_superset: a `qod://` dialect that sends
# QoD's routing headers (tenant, pool, branch), and an engine spec that gives Superset DuckDB's
# SQL and time grains. flightsql-dbapi comes from the zedach fork, pinned to a commit: 0.2.2 sends
# the headers only after the Basic-auth handshake, which QoD refuses, and upstream is archived.
FROM apache/superset:6.1.0-py312
USER root
COPY images/superset/qod_superset /opt/qod_superset
# The optional proxy_ca secret lets the build trust a TLS-intercepting proxy; nothing is kept in the image.
RUN --mount=type=secret,id=proxy_ca,required=false \
    sh -c 'if [ -s /run/secrets/proxy_ca ]; then export SSL_CERT_FILE=/run/secrets/proxy_ca; fi; \
    uv pip freeze --python /app/.venv/bin/python | grep "==" > /tmp/constraints.txt && \
    uv pip install --python /app/.venv/bin/python --constraint /tmp/constraints.txt \
        "flightsql-dbapi @ https://github.com/zedach/flightsql-dbapi/archive/af228238bcbadcad48550c03605649a9434db201.tar.gz#sha256=30c4df80fe38211a3efdc5c9f625a9020ff6140ba162e34abfbb1a74b197bf5f" "protobuf==7.36.2" "psycopg2-binary==2.9.13" /opt/qod_superset' \
 && /app/.venv/bin/python -c "import sqlalchemy, flightsql, psycopg2; assert sqlalchemy.__version__ == '1.4.54', sqlalchemy.__version__"
COPY images/superset/superset_config.py /app/pythonpath/superset_config.py
USER superset
