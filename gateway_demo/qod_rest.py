"""The parts of QoD's REST API the demo uses (sessions, PATs, tenants, databases, pools, branches)."""
import time

import httpx

from gateway_demo import config


class QoDError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"{status} {body}")
        self.status = status
        self.body = body


class QoDRest:
    def __init__(self, base_url: str | None = None, token: str | None = None, timeout: float = 600):
        self.http = httpx.Client(base_url=base_url or config.manager_url(), timeout=timeout)
        self.token = token

    def _headers(self):
        return {"X-API-Key": self.token} if self.token else {}

    def request(self, method: str, path: str, **kw):
        r = self.http.request(method, path, headers=self._headers(), **kw)
        if r.status_code >= 400:
            raise QoDError(r.status_code, r.text)
        return r.json() if r.content else None

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.request("POST", path, json=body if body is not None else {}, **kw)

    def login(self, username: str, password: str, tenant: str | None = None) -> str:
        body = {"username": username, "password": password}
        if tenant:
            body["tenant"] = tenant
        self.token = self.post("/api/auth/login", body)["token"]
        return self.token

    def wait_ready(self, timeout: float = 300) -> None:
        deadline = time.time() + timeout
        while True:
            try:
                if self.http.get("/health").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            if time.time() > deadline:
                raise TimeoutError("QoD manager did not become healthy")
            time.sleep(2)
