# syntax=docker/dockerfile:1
# The LiteLLM proxy with the DuckLake sink as a logging callback.
FROM litellm/litellm:v1.110.0
# The optional proxy_ca secret lets the build trust a TLS-intercepting proxy; nothing is kept in the image.
RUN --mount=type=secret,id=proxy_ca,required=false \
    sh -c 'if [ -s /run/secrets/proxy_ca ]; then export PIP_CERT=/run/secrets/proxy_ca; fi; \
    /app/.venv/bin/python -m ensurepip && \
    /app/.venv/bin/python -m pip freeze | grep "==" > /tmp/constraints.txt && \
    /app/.venv/bin/python -m pip install --no-cache-dir --constraint /tmp/constraints.txt "litellm-ducklake-sink==0.2.0" \
        "duckdb==2.0.0" "pyarrow==26.0.1" "adbc-driver-flightsql==1.13.0" "adbc-driver-manager==1.13.0"' \
 && /app/.venv/bin/python -c "import importlib.metadata as m; assert m.version('litellm-ducklake-sink') == '0.2.0'"
