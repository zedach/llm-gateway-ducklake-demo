"""Superset users reach QoD as their own QoD principal.

Superset calls DB_CONNECTION_MUTATOR before it opens a connection, with the signed-in user's
name. For a `qod://` connection that carries no password, the mutator signs a short-lived token
(HS256 JWT, claim `sub`) for the QoD principal mapped to that user and puts it in the URL; the
`qod` dialect sends it as `Authorization: Bearer`. QoD checks the signature with the same secret
(its JWT_SECRET_KEY) and applies that principal's grants and row policies. Superset decides who
the user is; QoD decides which rows they get.
"""
import base64
import hashlib
import hmac
import json
import time


def parse_principals(text: str) -> dict[str, str]:
    """'superset_user:qod_principal, ...' -> mapping."""
    pairs = (item.split(":", 1) for item in text.split(",") if item.strip())
    return {user.strip(): principal.strip() for user, principal in pairs}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def sign_token(principal: str, secret: str, ttl: int = 300, now: int | None = None) -> str:
    issued = int(time.time()) if now is None else now
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps({"sub": principal, "iat": issued, "exp": issued + ttl}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


def make_mutator(principals: dict[str, str], secret: str, ttl: int = 300):
    def mutate(url, params, username, security_manager, source):
        if url.drivername.split("+")[0] != "qod" or url.password:
            return url, params  # another database, or a connection with its own credentials
        principal = principals.get(username or "")
        if principal is None:
            raise PermissionError(f"Superset user {username!r} has no QoD principal")
        return url.update_query_dict({"token": sign_token(principal, secret, ttl)}), params
    return mutate
