"""
analyze.py — build the adoption view, compute quadrants, export the scored dataset.

Run:  python src/analyze.py
"""
from __future__ import annotations

import json
import pathlib

import duckdb
import pandas as pd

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
