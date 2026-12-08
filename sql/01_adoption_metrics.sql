-- ============================================================
-- 01_adoption_metrics.sql
-- Turns raw GitHub / npm / PyPI snapshots into an adoption view.
--
-- Two scores, deliberately separate:
--   adoption_score  = is it actually installed? (monthly installs percentile
--                     alone -- installs-per-star was dropped because it puts
--                     stars in the adoption denominator, mechanically
--                     inflating the hype gap for well-starred tools)
--   hype_score      = is it attracting attention?
-- Maintenance (releases in 12m, days since push, stale flag) is reported
-- alongside but does NOT enter the adoption score -- mixing it in would
-- blur the attention-vs-adoption gap this project is about.
-- The gap between the scores is the interesting part.
--
-- Platforms without a distributable package (e.g. Dify) are kept
-- but flagged, because download counts cannot measure them. They are
-- excluded from the adoption-score percentile ranks below (partitioned
-- by has_package), so their download counts cannot shift library scores;
-- hype ranks stay over all tools because attention is comparable.
-- ============================================================
WITH params AS (
    -- Fixed snapshot date (keep in sync with collect.py SNAPSHOT_DATE) so
    -- re-running this SQL later reproduces the same ages and scores.
    SELECT DATE '2026-12-08' AS snapshot_date
),
base AS (
    SELECT
        *,
        COALESCE(npm_downloads_month, 0) + COALESCE(pypi_downloads_month, 0) AS monthly_downloads,
        DATE_DIFF('day', CAST(created_at AS TIMESTAMP), CAST((SELECT snapshot_date FROM params) AS TIMESTAMP)) / 365.25 AS age_years,
        DATE_DIFF('day', CAST(pushed_at AS TIMESTAMP), CAST((SELECT snapshot_date FROM params) AS TIMESTAMP))          AS days_since_push,
        CASE
            WHEN name IN ('Dify', 'n8n', 'OpenHands') THEN 0  -- Docker-first platforms, not package-ranked
            WHEN COALESCE(npm_downloads_month, 0) + COALESCE(pypi_downloads_month, 0) > 0
            THEN 1 ELSE 0
        END AS has_package
    FROM read_json_auto('data/raw/tools_raw.json')
),
derived AS (
    SELECT
        *,
        monthly_downloads::DOUBLE / NULLIF(stars, 0)          AS downloads_per_star,
        stars::DOUBLE / NULLIF(age_years, 0)                  AS stars_per_year,
        open_issues::DOUBLE / NULLIF(stars, 0)                AS open_issue_ratio,
        -- a repo that has not been pushed in 90 days is cooling off
        CASE WHEN days_since_push > 90 THEN 1 ELSE 0 END      AS stale
    FROM base
),
ranked AS (
    SELECT
        *,
        -- Adoption component: libraries only (partitioned out), so platform
        -- download counts cannot move library percentile ranks. Installs alone:
        -- no installs-per-star (stars in the denominator would build part of
        -- the hype gap into the formula), no releases/freshness (maintenance
        -- is shown separately).
        PERCENT_RANK() OVER (PARTITION BY has_package ORDER BY LN(monthly_downloads + 1))        AS p_downloads,
        -- Hype components: same 21-library population as adoption, so the
        -- hype-adoption gap is like-for-like. Platforms get NULL hype below.
        PERCENT_RANK() OVER (PARTITION BY has_package ORDER BY stars_per_year)                   AS p_star_velocity,
        PERCENT_RANK() OVER (PARTITION BY has_package ORDER BY stars)                            AS p_stars
    FROM derived
)
SELECT
    name,
    repo,
    category,
    has_package,
    stars,
    monthly_downloads,
    npm_downloads_month,
    pypi_downloads_month,
    ROUND(COALESCE(downloads_per_star, 0), 0)     AS downloads_per_star,
    ROUND(stars_per_year, 0)                      AS stars_per_year,
    releases_12m,
    last_release_at,
    days_since_push,
    open_issues,
    ROUND(open_issue_ratio * 1000, 1)             AS open_issues_per_1k_stars,
    stale,
    ROUND(age_years, 1)                           AS age_years,
    -- Installs percentile alone (0-100). Platforms are not adoption-scored.
    CASE
        WHEN has_package = 0 THEN NULL
        ELSE ROUND(100 * p_downloads, 1)
    END                                         AS adoption_score,
    CASE WHEN has_package = 0 THEN NULL
         ELSE ROUND(100 * (0.6 * p_star_velocity + 0.4 * p_stars), 1)
    END                                         AS hype_score
FROM ranked
ORDER BY adoption_score DESC NULLS LAST;
