"""The scripted agent: fix unattributed spend on a DuckLake branch, then let a person merge it.

No language model is involved. The script replays the calls an agent makes through QoD's MCP
server with its own branch-only personal access token (create_branch, run_sql, branch_changes,
diff, propose_merge), and the calls a person makes as `ops` (a fix on main, the merge), so the
scenario gives the same result every time and needs no API key.

Run it with `docker compose run --rm agent replay`; `docker compose run --rm agent reset` puts
the map back as the seed left it.
"""
import json
import sys
from dataclasses import asdict, dataclass

from gateway_demo import config, flight
from gateway_demo.mcp import MCPClient
from gateway_demo.qod_rest import QoDError, QoDRest

C = config.CATALOG
MAP = f"{C}.analytics.key_team_map"
AGENT_FIX = (f"UPDATE {MAP} AS m SET team_id = p.team_id FROM {C}.analytics.people AS p "
             f"WHERE m.owner_email = p.email AND m.team_id IS NULL")
HUMAN_FIX = f"UPDATE {MAP} SET team_id = 'data' WHERE api_key_alias = 'legacy-2'"
EXPECTED_MAP = {"legacy-1": "support", "legacy-2": "data"}


@dataclass
class StepResult:
    step: str
    ok: bool
    detail: str


def credentials() -> dict:
    with open(config.credentials_path()) as f:
        return json.load(f)


class Scenario:
    def __init__(self):
        creds = credentials()
        self.ops_password = creds["ops"]["password"]
        self.agent = MCPClient(creds["agent"]["pat"])
        self.agent_pat = creds["agent"]["pat"]
        self.ops = QoDRest()
        self.ops.login("ops", self.ops_password, tenant=config.TENANT)
        self.proposal_id = None
        self.branch_catalog = None
        self.branch_author = None
        self.merge = {}
        self.results: list[StepResult] = []

    def record(self, step: str, ok: bool, detail: str) -> StepResult:
        result = StepResult(step, ok, detail)
        self.results.append(result)
        print(f"{'PASS' if ok else 'FAIL'}  {step}\n      {detail}", flush=True)
        return result

    def ops_sql(self, sql: str) -> list[tuple]:
        with flight.connect("ops", self.ops_password) as conn:
            return flight.query(conn, sql)

    def map_on_main(self) -> dict:
        return dict(self.ops_sql(f"SELECT api_key_alias, team_id FROM {MAP} WHERE api_key_alias LIKE 'legacy-%' ORDER BY 1"))

    # 1. Where may it write? Not on main.
    def step1_write_main_refused(self):
        ok, text = self.agent.call("run_sql", database=C, pool=config.POOL, sql=AGENT_FIX)
        refused = not ok and "write_requires_branch" in text
        return self.record("1 agent: UPDATE key_team_map on main", refused,
                           f"refused before it runs: {text.strip()[:160]}" if refused else f"unexpected: {text[:300]}")

    # 2. It writes on a zero-copy branch instead.
    def step2_create_branch(self):
        ok, text = self.agent.call("create_branch", database=C, name=config.BRANCH, ttl_hours=24)
        detail = text[:300]
        if ok:
            b = json.loads(text)
            self.branch_catalog = b["catalogDb"]
            detail = f"branch {b['name']} (owner {b['owner']}, fork snapshot {b['forkSnapshot']}, pool {b['pool']})"
        return self.record("2 agent: create_branch", ok, detail)

    # 3. The fix itself, written on the branch and stamped with the agent's identity.
    def step3_fix_on_branch(self):
        ok, text = self.agent.call_retry("run_sql", database=C, pool=config.POOL, branch=config.BRANCH, sql=AGENT_FIX)
        rows = json.loads(text)["rows"][0][0] if ok else None
        snaps = self.ops.get(f"/api/catalog/tenant/{config.TENANT}/database/{self.branch_catalog}/snapshots", params={"limit": 1})
        last = (snaps["snapshots"] if isinstance(snaps, dict) else snaps)[0]
        self.branch_author = last.get("author")
        return self.record("3 agent: attribute legacy keys on the branch", ok and rows == 2 and "user:agent" in (self.branch_author or ""),
                           f"{rows} rows updated from analytics.people; branch snapshot {last.get('snapshotId')} "
                           f"author {self.branch_author}" if ok else text[:300])

    # 4. Meanwhile a person fixes one of the same cells on main.
    def step4_human_fix_on_main(self):
        self.ops_sql(HUMAN_FIX)
        return self.record("4 ops: set legacy-2 -> data on main", True, f"main now: {self.map_on_main()}")

    # 5. What would the merge change?
    def step5_review(self):
        ok1, changes = self.agent.call("branch_changes", database=C, branch=config.BRANCH)
        ok2, diff = self.agent.call("diff", database=C, branch=config.BRANCH, schema="analytics", table="key_team_map")
        detail = "changes unreadable"
        if ok1 and ok2:
            tables = [f"{t['schema']}.{t['table']}: {t['kind']}, {t['updated']} updated" for t in json.loads(changes)["tables"]]
            rows = [f"{r['before'][0]}: {r['before'][2]} -> {r['after'][2]}" for r in json.loads(diff)["rows"]]
            detail = f"{'; '.join(tables)}. Diff: {'; '.join(rows)}"
        return self.record("5 agent: branch_changes and diff", ok1 and ok2, detail)

    # 6. Propose, naming the winner of conflicts: main.
    def step6_propose(self):
        ok, text = self.agent.call("propose_merge", database=C, branch=config.BRANCH, on_conflict="main")
        detail = text[:300]
        if ok:
            reply = json.loads(text)
            self.proposal_id = reply["merge"]["id"]
            conflicts = [t["rowConflicts"] for t in reply["changes"]["tables"] if t.get("rowConflicts")]
            cells = sum(c.get("cellConflicts", 0) for c in conflicts)
            cols = {k: v for c in conflicts for k, v in c.get("columnConflicts", {}).items()}
            detail = (f"proposal {self.proposal_id} by {reply['merge']['proposer']}, on conflict: main; "
                      f"{cells} cell conflict(s) {cols}")
            ok = cells >= 1
        return self.record("6 agent: propose_merge (on conflict: main)", ok, detail)

    # 7. Who decides it counts? Not the agent.
    def step7_agent_merge_refused(self):
        rest = QoDRest(token=self.agent_pat)
        try:
            rest.post("/api/branch/merge", {"tenant": config.TENANT, "tenantDb": C, "branch": config.BRANCH,
                                            "proposalId": self.proposal_id})
            return self.record("7 agent: merge its own proposal", False, "the merge was accepted")
        except QoDError as e:
            refused = e.status == 403
            return self.record("7 agent: merge its own proposal", refused, f"refused: {e.status} {e.body[:160]}")

    # 8. A person who is an admin, and not the proposer, merges.
    def step8_ops_merge(self):
        reply = self.ops.post("/api/branch/merge", {"tenant": config.TENANT, "tenantDb": C, "branch": config.BRANCH,
                                                    "proposalId": self.proposal_id})
        m = reply["merge"]
        self.merge = m
        return self.record("8 ops: merge", m["status"] == "merged",
                           f"status {m['status']}, proposer {m['proposer']}, approver {m['approver']}, "
                           f"main snapshot {m['mainSnapshotAtPropose']} -> {m['mainSnapshotAfter']}, tag {m['tagName']}")

    # 9. Main after the merge, and the ledger entry.
    def step9_read_back(self):
        main = self.map_on_main()
        snaps = self.ops.get(f"/api/catalog/tenant/{config.TENANT}/database/{C}/snapshots", params={"limit": 50})
        rows = snaps["snapshots"] if isinstance(snaps, dict) else snaps
        merge = next((s for s in rows if s.get("snapshotId") == self.merge["mainSnapshotAfter"]
                      or "proposed by" in (s.get("commitMessage") or "")), {})
        before_snapshot = self.merge["mainSnapshotAfter"] - 1
        before = dict(self.ops_sql(f"SELECT api_key_alias, team_id FROM {MAP} AT (VERSION => {before_snapshot}) "
                                   f"WHERE api_key_alias LIKE 'legacy-%' ORDER BY 1"))
        ok = main == EXPECTED_MAP and self.merge["proposer"] == "agent" and self.merge["approver"] == "ops"
        return self.record("9 main after the merge", ok,
                           f"{main}; time travel to snapshot {before_snapshot}: {before}; ledger: snapshot "
                           f"{merge.get('snapshotId')} author {merge.get('author')}, message '{merge.get('commitMessage')}'")

    STEPS = ("step1_write_main_refused", "step2_create_branch", "step3_fix_on_branch", "step4_human_fix_on_main",
             "step5_review", "step6_propose", "step7_agent_merge_refused", "step8_ops_merge", "step9_read_back")

    def run(self, first: int = 1, last: int = 9) -> list[StepResult]:
        for name in self.STEPS[first - 1:last]:
            if not getattr(self, name)().ok:
                break
        return self.results


def replay(first: int = 1, last: int = 9, scenario: Scenario | None = None) -> list[StepResult]:
    return (scenario or Scenario()).run(first, last)


def main() -> int:
    results = replay()
    print(json.dumps([asdict(r) for r in results], indent=2))
    return 0 if len(results) == len(Scenario.STEPS) and all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
