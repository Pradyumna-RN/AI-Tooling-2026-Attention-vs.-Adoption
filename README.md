# AI Tooling 2026 — Attention vs. Adoption

> **Question:** if you were choosing an AI stack, or deciding where to spend DevRel budget, would you follow GitHub stars?
> **Answer:** no. Across 24 AI developer tools, stars and installs are essentially uncorrelated, and two SDKs account for **68%** of all installs.

**Stack:** Python · SQL (DuckDB) · Power BI · GitHub / npm / PyPI APIs

| Tools analysed | GitHub stars | Monthly installs | Stars vs installs (Spearman) |
|:---:|:---:|:---:|:---:|
| 24 | 1.62M | 1.26B | ρ = 0.06 (p = 0.79, n = 21) |

![Power BI dashboard, page 1: the attention vs adoption gap](assets/dashboard-powerbi.png)

![Power BI dashboard, page 2: adoption map, maintenance and all tools](assets/dashboard-powerbi-2.png)

*Power BI project: [`powerbi/AI-Tooling-2026/AI-Tooling-2026.pbip`](powerbi/AI-Tooling-2026/AI-Tooling-2026.pbip) (needs Power BI Desktop; the screenshots above show both pages).*

---

## Key findings

1. **Installs are extremely concentrated.** OpenAI SDK (~656M/month) and Vercel AI SDK (~194M/month) make up **68%** of installs, ahead of LangChain (~176M/month). Package downloads include CI and transitive installs, so part of OpenAI SDK's lead is dependency ubiquity rather than deliberate choice.
2. **Attention is a poor proxy for use.** The biggest hype gap is **AutoGen (+72)**: 62k stars, 454k installs, and no release in 12 months. The biggest "workhorses" are **OpenAI SDK (−73)** and **pgvector (−66)**: heavily installed, rarely talked about. With n = 21 this is absence of evidence of a correlation, not proof there is none.
3. **Stars are not market share.** LangChain, LangGraph and Browser Use are the only agent frameworks in the "Leaders" quadrant. LlamaIndex has 53k stars but ~1.7M installs, roughly 100× fewer than LangChain.

![Stars vs monthly installs, log scales, 21 libraries](assets/stars_vs_installs.png)

## So what?

- **Choosing a stack:** don't shortlist by stars. Check installs *and* release cadence first; that rules out high-attention, unmaintained options like AutoGen before they cost migration effort.
- **DevRel / platform budget:** high-gap tools (AutoGen +72, vLLM +60, CrewAI +58) are attention-rich but low on installs. Investigate before sponsoring: you may be buying visibility, not usage.
- **For analysts:** installs are also an imperfect proxy. Triangulate with a second signal (issue activity, dependents, release cadence) before concluding anything.

---

## Repository structure

```
├── assets/                 Dashboard screenshots and scatter plot
├── data/
│   ├── raw/                tools_raw.json  (API snapshot, 2026-12-08)
│   └── processed/          tools_scored.csv, hype_sensitivity.csv
├── sql/
│   └── 01_adoption_metrics.sql   Percentile scoring in DuckDB
├── src/
│   ├── collect.py          Pulls GitHub, npm and PyPI data
│   └── analyze.py          Runs the SQL, quadrants, Spearman test, sensitivity check, exports
├── powerbi/
│   ├── AI-Tooling-2026/    Power BI project (PBIP): 2-page report, DAX, custom theme
│   └── data.json           Scored dataset exported for the report
└── requirements.txt
```

## Reproduce

```bash
pip install -r requirements.txt
GITHUB_TOKEN=<token> python src/collect.py --refresh   # token avoids the 60 req/hr anonymous limit
python src/analyze.py
# then open powerbi/AI-Tooling-2026/AI-Tooling-2026.pbip in Power BI Desktop and Refresh
```

The Power BI model has its CSV data embedded, so there are no file paths or parameters to set.

---

## Method

<details>
<summary><b>Scoring, definitions and sensitivity check</b> (click to expand)</summary>

**Pipeline:** `collect.py` pulls GitHub REST (stars, issues excluding PRs, releases paginated to the 12-month cutoff), plus npm and PyPI monthly downloads, with response caching. `01_adoption_metrics.sql` and `analyze.py` score the tools and export `powerbi/data.json`.

**Scores (0–100, percentile ranks over the 21 libraries):**

- **Adoption** = monthly installs percentile. Installs-per-star was dropped so stars don't build part of the gap into the formula.
- **Hype** = 60% star velocity + 40% absolute stars, ranked over the same 21 libraries so the gap is like-for-like. Star velocity is stars ÷ repo age in years: with one snapshot it is a lifetime average, and it favours young repos.
- **Gap** = hype − adoption. It is a *rank* difference: OpenAI SDK's −73 means near the top on installs, near the bottom on attention, not "73% more used than talked about".
- **Quadrants** split libraries at median installs and median stars (Leaders / Workhorses / Hyped / Niche).
- **Maintenance** (releases in 12m, days since push) is shown separately and does not enter the adoption score. No tool is stale by a 90-day-since-push definition.
- All ages and the release window use a fixed snapshot date (2026-12-08), not the run date.

**Sensitivity:** varying the hype weights leaves the rankings unchanged (full output in `data/processed/hype_sensitivity.csv`).

| Velocity / stars | Top-5 hype gaps | Top-3 workhorses |
|---|---|---|
| 40 / 60 | AutoGen, vLLM, CrewAI, LlamaIndex, Browser Use | OpenAI SDK, pgvector, Vercel AI SDK |
| 50 / 50 | same | same |
| 60 / 40 (used) | same | same |
| 70 / 30 | same | same |

**How the 24 tools were chosen:** a hand-picked sample of well-known open-source AI developer tools (agent frameworks, model SDKs, vector stores, observability, evaluation, inference, plus 3 Docker-first platforms; full list in `src/collect.py`). It is not random and not a market census, so the correlation result and the 68% figure describe this set, not "the AI tooling market".

**Platforms and missing data:** Dify, n8n and OpenHands are excluded from install-based scoring because package downloads undercount them. pgvector publishes versions as tags, not GitHub Releases, so its release count is *missing*, not zero (AutoGen's zero is genuine). Vercel AI SDK's release count is a floor (it hits GitHub's pagination cap).

</details>

## Limitations

- **Installs ≠ deliberate users.** CI, mirrors and transitive installs inflate dependency hubs like OpenAI SDK.
- **Package installs undercount tools used outside npm/PyPI**, e.g. Ollama (binaries, Docker) and the platforms above. For vector stores, the package is often the client library rather than the server, so installs measure client usage.
- **Stars are gameable** and sensitive to launch timing.
- **Open issues per 1,000 stars** has a small-denominator problem for low-star tools (e.g. Phoenix); read the support-load chart as a rough flag.
- **Single snapshot (December 2026):** this shows stock, not growth. Re-running overwrites the previous outputs unless you commit them.
- **n = 24 tools:** findings are exploratory, not conclusive.

## Skills demonstrated

API data collection (GitHub REST, npm, PyPI) · SQL (DuckDB window functions, percentile scoring) · Python (pandas, scipy, matplotlib) · Power BI (PBIP, DAX, custom theme) · data-quality handling (missing vs zero, pagination caps, renamed repos) · metric design (like-for-like populations, sensitivity checks)
