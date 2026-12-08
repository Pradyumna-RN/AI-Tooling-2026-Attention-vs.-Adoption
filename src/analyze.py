"""
analyze.py — build the adoption view, compute quadrants, export the scored dataset.

Run:  python src/analyze.py
"""
from __future__ import annotations

import json
import pathlib

import duckdb
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = pathlib.Path(__file__).resolve().parents[1]
SNAPSHOT_DATE = "2026-12-08"  # keep in sync with collect.py / the SQL snapshot_date
SQL = ROOT / "sql" / "01_adoption_metrics.sql"
PROCESSED = ROOT / "data" / "processed"
DASH = ROOT / "powerbi" / "data.json"  # scored dataset consumed by powerbi/build_dashboard.py


def to_records(df: pd.DataFrame) -> list[dict]:
    out = df.copy()
    for c in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[c]):
            out[c] = out[c].dt.strftime("%Y-%m-%d")
    out = out.astype(object).where(pd.notna(out), None)
    return json.loads(out.to_json(orient="records", date_format="iso"))


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    df = con.execute(SQL.read_text(encoding="utf-8")).df()

    # These are self-hosted platforms (Docker-first), so package downloads
    # systematically undercount them. Keep them visible, but do not score
    # them on the same axis as libraries.
    PLATFORMS = {"Dify", "n8n", "OpenHands"}
    df.loc[df["name"].isin(PLATFORMS), "has_package"] = 0
    df.loc[df["name"].isin(PLATFORMS), "downloads_per_star"] = None

    libs = df[df["has_package"] == 1].copy()
    med_dl = libs["monthly_downloads"].median()
    med_stars = libs["stars"].median()

    def quadrant(row):
        if row["has_package"] != 1:
            return "Platform (not comparable)"
        high_dl = row["monthly_downloads"] >= med_dl
        high_stars = row["stars"] >= med_stars
        if high_dl and high_stars:
            return "Leaders"
        if high_dl:
            return "Workhorses"
        if high_stars:
            return "Hyped"
        return "Niche"

    df["quadrant"] = df.apply(quadrant, axis=1)
    df.loc[df["has_package"] == 0, "adoption_score"] = None
    df["hype_gap"] = (df["hype_score"] - df["adoption_score"]).round(1)

    # --- Statistical backing: do stars track installs at all? ---
    libs_stats = df[(df["has_package"] == 1) & (df["monthly_downloads"] > 0)].copy()
    rho, p_value = spearmanr(libs_stats["stars"], libs_stats["monthly_downloads"])
    rho_log, p_log = spearmanr(np.log10(libs_stats["stars"]), np.log10(libs_stats["monthly_downloads"]))
    print(f"Spearman stars vs installs (n={len(libs_stats)}): rho={rho:.3f} (p={p_value:.3g}); "
          f"log-log rho={rho_log:.3f} (p={p_log:.3g})")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 6))
    ax.scatter(libs_stats["monthly_downloads"], libs_stats["stars"],
               s=55, color="#4F46E5", alpha=0.85, edgecolors="white")
    for outlier in ["AutoGen", "OpenAI SDK", "LlamaIndex", "pgvector"]:
        row = libs_stats.loc[libs_stats["name"] == outlier].iloc[0]
        ax.annotate(outlier, (row["monthly_downloads"], row["stars"]),
                    fontsize=9, xytext=(6, 6), textcoords="offset points")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Monthly installs (log scale)")
    ax.set_ylabel("GitHub stars (log scale)")
    ax.set_title("Stars vs monthly package installs — 21 libraries")
    ax.grid(True, which="major", alpha=0.3)
    ax.grid(True, which="minor", alpha=0.1)
    fig.tight_layout()
    plot_path = ROOT / "assets" / "stars_vs_installs.png"
    plot_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(plot_path, dpi=150)
    plt.close(fig)
    print(f"scatter -> {plot_path}")

    # --- Sensitivity: are the top gaps robust to the hype weights? ---
    def hype_score(vel_pct, star_pct, w_velocity, w_stars):
        return 100 * (w_velocity * vel_pct + w_stars * star_pct) / (w_velocity + w_stars)

    def pct_rank(s):  # matches SQL PERCENT_RANK (min rank for ties, scaled 0..1)
        return (s.rank(method="min") - 1) / (len(s) - 1)

    sens_rows = []
    for wv, ws in [(40, 60), (50, 50), (60, 40), (70, 30)]:
        gap_v = hype_score(pct_rank(libs_stats["stars_per_year"]), pct_rank(libs_stats["stars"]), wv, ws) \
            - libs_stats["adoption_score"]
        by_gap = gap_v.sort_values(ascending=False).index
        top5 = [libs_stats.loc[i, "name"] for i in by_gap[:5]]
        workhorses = [libs_stats.loc[i, "name"] for i in by_gap[-3:]][::-1]
        sens_rows.append({
            "w_velocity": wv, "w_stars": ws,
            "top1": top5[0], "top2": top5[1], "top3": top5[2], "top4": top5[3], "top5": top5[4],
            "workhorse1": workhorses[0], "workhorse2": workhorses[1], "workhorse3": workhorses[2],
        })
        print(f"hype {wv}/{ws}: top gaps {top5} | workhorses {workhorses}")
    pd.DataFrame(sens_rows).to_csv(PROCESSED / "hype_sensitivity.csv", index=False)

    df.to_csv(PROCESSED / "tools_scored.csv", index=False)

    summary = {
        "tools": int(len(df)),
        "libraries": int(len(libs)),
        "platforms": int((df["has_package"] == 0).sum()),
        "combined_monthly_downloads": int(df["monthly_downloads"].sum()),
        "combined_stars": int(df["stars"].sum()),
        "median_downloads": int(med_dl),
        "median_stars": int(med_stars),
        "median_downloads_per_star": int(libs["downloads_per_star"].median()),
        "stale_tools": int((df["stale"] == 1).sum()),
    }

    payload = {
        "generated_at": SNAPSHOT_DATE,
        "source": "GitHub REST API · npm registry · pypistats.org",
        "summary": summary,
        "tools": to_records(df.sort_values("adoption_score", ascending=False)),
        "medians": {"downloads": float(med_dl), "stars": float(med_stars)},
    }
    DASH.parent.mkdir(parents=True, exist_ok=True)
    DASH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    print(f"{len(df)} tools | {summary['libraries']} libraries, {summary['platforms']} platforms")
    print(f"combined monthly downloads: {summary['combined_monthly_downloads']/1e6:,.0f}M")
    print()
    cols = ["name", "category", "monthly_downloads", "stars", "downloads_per_star",
            "releases_12m", "days_since_push", "adoption_score", "hype_score", "hype_gap", "quadrant"]
    print(df[cols].to_string(index=False))
    print(f"\nscored dataset -> {DASH}")


if __name__ == "__main__":
    main()
