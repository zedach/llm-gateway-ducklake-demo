"""Put the agent scenario back to its starting point, so `replay` can run again.

Discarding a branch does not undo a merge that already landed on main, so the reset is a
targeted SQL change on main (the two legacy keys lose their team again) plus discarding any
open branch. Both run as ops.
"""
import json
import sys

from gateway_demo import config, flight
from gateway_demo.qod_rest import QoDError, QoDRest

C = config.CATALOG
RESET_SQL = f"UPDATE {C}.analytics.key_team_map SET team_id = NULL WHERE api_key_alias IN ('legacy-1', 'legacy-2')"


def reset() -> None:
    with open(config.credentials_path()) as f:
        ops_password = json.load(f)["ops"]["password"]
    rest = QoDRest()
    rest.login("ops", ops_password, tenant=config.TENANT)
    path = f"/api/branch/tenant/{config.TENANT}/database/{C}/branches/{config.BRANCH}"
    try:
        status = rest.get(path)["branch"]["status"]
    except QoDError as e:
        if e.status != 404:
            raise
        status = None
    if status in ("open", "proposed"):
        rest.post("/api/branch/discard", {"tenant": config.TENANT, "tenantDb": C, "branch": config.BRANCH})
        print(f"[reset] branch {config.BRANCH} discarded", flush=True)
    with flight.connect("ops", ops_password) as conn:
        flight.query(conn, RESET_SQL, retry_for=60)
    print("[reset] legacy-1 and legacy-2 are unattributed again on main", flush=True)


def main() -> int:
    reset()
    return 0


if __name__ == "__main__":
    sys.exit(main())
