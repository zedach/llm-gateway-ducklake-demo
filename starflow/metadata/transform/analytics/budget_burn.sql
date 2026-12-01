-- Month-to-date spend per budgeted team, the month-end projection at the current daily rate,
-- and the first day of the month on which that rate reaches the budget (NULL if it does not).
-- {{ref_date}} is the day of the run (the runner passes the current date).
-- The daily rate is the month's own (spend so far / days elapsed) from the 3rd of the month on;
-- on the 1st and 2nd, with too little of the month to go on, it is the average daily spend of
-- the 7 days before (0 when there are none).
-- A team's budget is its latest one up to the month: the seed writes a month's budgets only when
-- it runs, so a stack left running into a new month carries the previous amounts over until then.
-- budget_month is the month the amount was written for: before `month` when it is carried over.
WITH params AS (
    SELECT
        DATE '{{ref_date}}' AS ref_date,
        date_trunc('month', DATE '{{ref_date}}')::DATE AS month,
        day(DATE '{{ref_date}}')::INTEGER AS days_elapsed,
        day(last_day(DATE '{{ref_date}}'))::INTEGER AS days_in_month
),
requests AS (
    SELECT r.request_day, r.spend, coalesce(r.team_id, m.team_id, 'unattributed') AS team_id
    FROM acme_gateway.telemetry.llm_requests r
    LEFT JOIN acme_gateway.analytics.key_team_map m ON r.api_key_alias = m.api_key_alias
    QUALIFY row_number() OVER (PARTITION BY r.request_id ORDER BY r.request_ts) = 1
),
spend AS (
    SELECT r.team_id, sum(r.spend) AS spend_mtd
    FROM requests r CROSS JOIN params p
    WHERE r.request_day BETWEEN p.month AND p.ref_date
    GROUP BY 1
),
last_week AS (
    SELECT r.team_id, sum(r.spend) / 7 AS trailing_rate
    FROM requests r CROSS JOIN params p
    WHERE r.request_day BETWEEN p.ref_date - 7 AND p.ref_date - 1
    GROUP BY 1
),
budgets AS (
    SELECT b.team_id, b.budget_usd, date_trunc('month', b.month)::DATE AS budget_month
    FROM acme_gateway.analytics.team_budgets b
    CROSS JOIN params p
    WHERE date_trunc('month', b.month) <= p.month
    -- the later date, then the higher amount, when a month holds more than one row
    QUALIFY row_number() OVER (PARTITION BY b.team_id ORDER BY b.month DESC, b.budget_usd DESC) = 1
),
rated AS (
    SELECT
        p.month,
        b.team_id,
        b.budget_usd,
        b.budget_month,
        coalesce(s.spend_mtd, 0)::DOUBLE AS spend_mtd,
        p.days_elapsed,
        p.days_in_month,
        CASE
            WHEN p.days_elapsed >= 3 THEN coalesce(s.spend_mtd, 0) / p.days_elapsed
            ELSE coalesce(t.trailing_rate, 0)
        END::DOUBLE AS daily_rate
    FROM budgets b
    CROSS JOIN params p
    LEFT JOIN spend s ON s.team_id = b.team_id
    LEFT JOIN last_week t ON t.team_id = b.team_id
)
SELECT
    month,
    team_id,
    budget_usd,
    budget_month,
    spend_mtd,
    days_elapsed,
    days_in_month,
    (daily_rate * days_in_month)::DOUBLE AS projected_month_end,
    CASE
        WHEN daily_rate <= 0 OR daily_rate * days_in_month < budget_usd THEN NULL
        ELSE (month + (greatest(ceil(budget_usd / daily_rate), 1) - 1)::INTEGER)::DATE
    END AS projected_overrun_day
FROM rated
