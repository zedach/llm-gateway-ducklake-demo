# syntax=docker/dockerfile:1
# One image for the demo's one-shot jobs: bootstrap, seed, traffic and the scripted agent.
FROM python:3.12.16-slim
WORKDIR /app
COPY images/tools/requirements.txt /tmp/requirements.txt
# The optional proxy_ca secret lets the build trust a TLS-intercepting proxy; nothing is kept in the image.
RUN --mount=type=secret,id=proxy_ca,required=false \
    sh -c 'if [ -s /run/secrets/proxy_ca ]; then export PIP_CERT=/run/secrets/proxy_ca; fi; \
    pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt'
COPY gateway_demo /app/gateway_demo
COPY bootstrap /app/bootstrap
COPY seed /app/seed
COPY traffic /app/traffic
COPY superset /app/superset
COPY agent /app/agent
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1 QOD_NO_UPDATE_CHECK=1
