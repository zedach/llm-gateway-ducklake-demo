-- API keys whose spend yesterday or today is at least 3x their own average daily spend over
-- the 14 days before, counting only keys with at least 3 days of data in that window.
WITH params AS (SELECT DATE '{{ref_date}}' AS ref_date),
requests AS (
    SELECT *
    FROM acme_gateway.telemetry.llm_requests
    QUALIFY row_number() OVER (PARTITION BY request_id ORDER BY request_ts) = 1
),
daily AS (
    SELECT
        r.request_day,
        r.api_key_alias,
        coalesce(r.team_id, m.team_id, 'unattributed') AS team_id,
        sum(r.spend) AS spend
    FROM requests r
    LEFT JOIN acme_gateway.analytics.key_team_map m ON r.api_key_alias = m.api_key_alias
    GROUP BY ALL
),
target AS (
    SELECT d.*
    FROM daily d CROSS JOIN params p
    WHERE d.request_day IN (p.ref_date - 1, p.ref_date)
),
baseline AS (
    SELECT t.request_day, t.api_key_alias, avg(h.spend) AS baseline_avg, count(*) AS history_days
    FROM target t
    JOIN daily h
      ON h.api_key_alias = t.api_key_alias
     AND h.request_day BETWEEN t.request_day - 14 AND t.request_day - 1
    GROUP BY ALL
)
SELECT
    t.request_day,
    t.api_key_alias,
    t.team_id,
    t.spend::DOUBLE AS spend,
    b.baseline_avg::DOUBLE AS baseline_avg,
    (t.spend / b.baseline_avg)::DOUBLE AS ratio
FROM target t
JOIN baseline b USING (request_day, api_key_alias)
WHERE b.history_days >= 3 AND b.baseline_avg > 0 AND t.spend / b.baseline_avg >= 3.0
ORDER BY t.request_day, ratio DESC
