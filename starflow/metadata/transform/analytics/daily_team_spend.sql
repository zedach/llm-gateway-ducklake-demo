-- Spend, tokens, requests, errors and p95 latency per day, team and model.
-- A key with no team in the gateway takes its team from key_team_map, else 'unattributed'.
-- The sink delivers at least once, so rows are deduplicated by request_id.
WITH requests AS (
    SELECT *
    FROM acme_gateway.telemetry.llm_requests
    QUALIFY row_number() OVER (PARTITION BY request_id ORDER BY request_ts) = 1
)
SELECT
    r.request_day,
    coalesce(r.team_id, m.team_id, 'unattributed') AS team_id,
    r.model_group,
    r.provider,
    count(*)::BIGINT AS requests,
    coalesce(sum(r.prompt_tokens), 0)::BIGINT AS prompt_tokens,
    coalesce(sum(r.completion_tokens), 0)::BIGINT AS completion_tokens,
    coalesce(sum(r.spend), 0)::DOUBLE AS spend,
    count(*) FILTER (WHERE r.status <> 'success')::BIGINT AS errors,
    quantile_cont(r.latency_ms, 0.95)::DOUBLE AS p95_latency_ms,
    count(*) FILTER (WHERE r.client_source <> 'seed')::BIGINT AS live_requests
FROM requests r
LEFT JOIN acme_gateway.analytics.key_team_map m ON r.api_key_alias = m.api_key_alias
GROUP BY ALL
