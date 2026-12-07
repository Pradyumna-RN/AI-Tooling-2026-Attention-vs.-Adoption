-- ============================================================
-- 01_adoption_metrics.sql
-- Turns raw GitHub / npm / PyPI snapshots into an adoption view.
--
-- Two scores, deliberately separate:
--   adoption_score  = is it actually installed and maintained?
--   hype_score      = is it attracting attention?
-- The gap between them is the interesting part.
--
-- Platforms without a distributable package (e.g. Dify) are kept
-- but flagged, because download counts cannot measure them.
-- ============================================================
WITH base AS (
    SELECT
        *,
        COALESCE(npm_downloads_month, 0) + COALESCE(pypi_downloads_month, 0) AS monthly_downloads,
        DATE_DIFF('day', CAST(created_at AS TIMESTAMP), CURRENT_TIMESTAMP) / 365.25 AS age_years,
        DATE_DIFF('day', CAST(pushed_at AS TIMESTAMP), CURRENT_TIMESTAMP)          AS days_since_push,
        CASE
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
        PERCENT_RANK() OVER (ORDER BY LN(monthly_downloads + 1))        AS p_downloads,
        PERCENT_RANK() OVER (ORDER BY COALESCE(downloads_per_star, 0))  AS p_efficiency,
        PERCENT_RANK() OVER (ORDER BY releases_12m)                     AS p_releases,
        PERCENT_RANK() OVER (ORDER BY -days_since_push)                 AS p_freshness,
        PERCENT_RANK() OVER (ORDER BY stars_per_year)                   AS p_star_velocity,
        PERCENT_RANK() OVER (ORDER BY stars)                            AS p_stars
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
    ROUND(100 * (
        0.45 * p_downloads +
        0.25 * p_efficiency +
        0.15 * p_releases +
        0.15 * p_freshness
    ), 1)                                         AS adoption_score,
    ROUND(100 * (0.6 * p_star_velocity + 0.4 * p_stars), 1) AS hype_score
FROM ranked
ORDER BY adoption_score DESC NULLS LAST;
