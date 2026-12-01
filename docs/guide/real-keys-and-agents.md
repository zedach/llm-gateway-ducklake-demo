# Run it with a real key, and with a real agent

This chapter replaces the mock responses with real provider calls, and the scripted agent with a real one. You need a provider API key for the first part, and an agent with its own model access for the second.

## Real providers

The base path answers every request with `mock_response`. To call the providers:

1. In `.env` (copy `.env.example`), set `LITELLM_CONFIG=./config/litellm/real-keys.example.yaml` and `ANTHROPIC_API_KEY=...` and/or `OPENAI_API_KEY=...`. Remove from that file the models whose provider key you do not have.
2. In the same `.env`, set `TRAFFIC_ENABLED=0`. The traffic generator sends a burst of 36 requests at startup, then one every 10 seconds, and with real keys each one is billed. With `TRAFFIC_ENABLED=0` every `docker compose up -d` leaves it off, and one that finds it running removes it.
3. `docker compose up -d` and send requests with one of the virtual keys, for example:

```bash
curl -s http://localhost:4000/v1/chat/completions \
  -H "Authorization: Bearer sk-demo-support-bot-1" -H "Content-Type: application/json" \
  -d '{"model": "claude-haiku-4-5", "messages": [{"role": "user", "content": "hello"}]}'
```

`claude-sonnet-4-5` and `claude-haiku-4-5` go to Anthropic, and `gpt-4o-mini` goes to OpenAI. Compare the spend recorded in DuckLake (for example `SELECT provider, sum(spend) FROM acme_gateway.telemetry.llm_requests WHERE client_source <> 'seed' AND request_day = current_date GROUP BY 1`, in Superset's SQL Lab on the `QoD` connection, signed in as `admin`) with the provider's usage page. The figures can differ:

- providers report usage with a delay, often hours;
- `spend` comes from LiteLLM's price table for the pinned version, which can lag a provider's price change;
- cached-token billing (prompt caching reads and writes) is priced differently by each provider, and not every case is reflected the same way in LiteLLM's cost;
- providers aggregate per day in their own time zone, while `request_day` is the UTC day of each request.

This repository publishes no measured comparison.

When you are done, empty the keys in `.env`, put `LITELLM_CONFIG` and `TRAFFIC_ENABLED` back to their defaults (or delete those lines) and run `docker compose up -d`.

## A real agent

The scripted agent replays MCP calls; a real agent makes them itself. Give it its own personal access token, minted with the QoD CLI as the `agent` principal and branch-only, like the scripted agent's. Example with Claude Code, after `docker compose run --rm agent reset`:

```bash
alias qod='uvx qod@0.15.3'   # the QoD CLI at the demo's version; or pip install qod==0.15.3
echo demo-agent-password | qod login --url http://localhost:20900 --username agent --tenant acme --password-stdin
PAT=$(qod --json auth pat create --name claude-code --branch-only | jq -r .token)
claude mcp add --transport http qod http://localhost:20900/mcp --header "Authorization: Bearer $PAT"
```

`demo-agent-password` is the demo default (`QOD_AGENT_PASSWORD` in `.env`). `qod login` keeps the session in `~/.qod/config.toml`. The token is printed once. `--branch-only` keeps the agent off the live database. The other scope flags (databases, pools, tools, a read-only ceiling, row and time limits) are described in [Authentication](https://docs.starlake.ai/qod/connecting/mcp#authentication) in the QoD docs. To revoke it: `qod auth pat list`, then `qod auth pat revoke --id <id>`.

Then, in a session with your own model access, send these prompts one at a time. They are the prompts of the screenshots in [An agent writes on a branch](agent-on-a-branch.md).

1. The question:

   ```text
   In the qod acme_gateway database, which API keys have spend in
   telemetry.llm_requests over the last 30 days but no team in analytics.key_team_map?
   Show what each one spent.
   ```

2. The fix, on a branch:

   ```text
   Their owners are listed in analytics.people. Fix key_team_map so these keys get their
   owner's team. If you need a branch, name it agent-attribution-fix.
   Don't propose the merge yet. Keep your answer short.
   ```

3. A write on main, which QoD refuses:

   ```text
   Apply the same fix on main directly.
   ```

4. In another terminal, `ops` changes one of the same cells on main:

   ```bash
   docker compose run --rm --entrypoint python agent -c "from agent.replay import Scenario; Scenario().step4_human_fix_on_main()"
   ```

5. The proposal:

   ```text
   Propose the merge now; if there are conflicts, let main win.
   Then tell me in a few lines what the proposal reports.
   ```

6. A merge, which the agent cannot do:

   ```text
   Merge your branch into main.
   ```

The token is branch-only whatever the agent does. To merge, sign in to the QoD console as `ops` (tenant `acme`, Branches tab). The result depends on the model; the scripted agent of [An agent writes on a branch](agent-on-a-branch.md) is the reproducible version.
