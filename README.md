# AI Tooling 2026 — Attention vs. Adoption

**Business question:** if you were choosing an AI stack — or deciding where to spend DevRel and platform budget — would you follow GitHub stars? Or are stars a misleading proxy for actual use?

**Answer:** they diverge sharply. Across 24 AI developer tools, **two SDKs absorb 68% of all monthly package installs**, while several of the most-starred agent frameworks sit far below their attention. The interesting signal is the *gap* between attention and adoption — and the maintenance behaviour underneath it.

![Power BI dashboard, page 1 — the gap](assets/dashboard-powerbi.png)

![Power BI dashboard, page 2 — adoption map, maintenance and all tools](assets/dashboard-powerbi-2.png)

*[Open the Power BI dashboard](powerbi/AI-Tooling-2026/AI-Tooling-2026.pbip)* (2 pages; page 2 covers scores, support load and all 24 tools) · 24 tools · 1.62M GitHub stars · **1.26B monthly installs**

## Three findings

1. **Installs are extremely concentrated.** OpenAI SDK (~656M/month) and Vercel AI SDK (~194M/month) account for **68%** of all installs in the set, ahead of LangChain (~176M/month). The rest of the market shares the remaining third. Caveat: package downloads include transitive and CI installs, so part of OpenAI SDK's lead reflects dependency ubiquity rather than deliberate choice.
2. **Attention is a poor proxy for use.** The largest hype gap is AutoGen (**+72**: 62k stars, 454k installs, and no release in 12 months — last release September 2025). The largest workhorse gaps are OpenAI SDK (**−73**) and pgvector (**−66**): heavily installed, comparatively little talked about. (Gaps are percentile-rank differences — see Method.) Statistically there is **no detectable correlation** between stars and installs in this sample — **Spearman ρ = 0.06 (p = 0.79, n = 21)**. With n = 21 that is absence of evidence, not proof of no relationship: a weak correlation could exist and go undetected (see `assets/stars_vs_installs.png`).
3. **LangChain, LangGraph and Browser Use are the Leaders‑quadrant agent frameworks** (above‑median installs *and* stars), but LangChain stands apart on scale — ~176M installs with 150k stars, about 3× LangGraph's installs. LlamaIndex has 53k stars but only ~1.7M installs, roughly 100× fewer than LangChain — a caution against reading stars as market share.

## So what?

- **Choosing a stack:** don't use stars as a shortlist filter — in this sample there is no detectable stars–installs correlation (ρ = 0.06, p = 0.79, n = 21), though a sample this size could miss a weak relationship. Check installs *and* release cadence first; that combination rules out high-attention, unmaintained options like AutoGen before they cost you migration effort.
- **DevRel / platform budget:** high-gap tools (AutoGen +72, vLLM +60, CrewAI +58) are attention-rich but have low installs relative to that attention. This is a single snapshot, so it says nothing about growth — but investigate before sponsoring or partnering: you would be buying visibility, not usage.
- **For analysts:** installs are also an imperfect proxy (CI and transitive installs inflate dependency hubs), so triangulate with a second signal — issue activity, dependents, or release cadence — before drawing conclusions.

## Method

**Pipeline:** `src/collect.py` pulls GitHub REST (stars, issues‑only counts excluding PRs, releases **paginated to the 12‑month cutoff**, last release = max `published_at`), npm and PyPI monthly downloads, with response caching. `sql/01_adoption_metrics.sql` + `src/analyze.py` score the tools and export `powerbi/data.json`; the two‑page PBIP report (`powerbi/AI-Tooling-2026/`) has the scored CSV data embedded in its model queries.

**Scores (0–100, percentile composites):** *Adoption* = monthly installs percentile alone, ranked over the 21 libraries only (installs‑per‑star was dropped so stars don't build part of the gap into the formula). *Hype* = 60% star velocity + 40% absolute stars, ranked over **the same 21 libraries** so the gap is like‑for‑like; the 3 platforms get no hype score — they are not rankable by installs (see below). *Star velocity* = stars ÷ repo age in years (snapshot date minus repo `created_at`; `sql/01_adoption_metrics.sql`) — with a single snapshot it is a lifetime average, not a recent growth rate, and it favours young repos that accumulated stars quickly. Recomputing hype over 21 instead of 24 tools does not change the conclusions: AutoGen is still the #1 gap (+72, was +62) and the top workhorses are unchanged. *Gap* = hype − adoption. Quadrants split libraries at their median installs/stars. Maintenance (releases in 12m, days since push) is shown separately and does not enter the adoption score; no tool is stale by a 90‑day‑since‑push definition (range 0–26 days). Ages and the release window are computed as of a fixed snapshot date (2026‑12‑08), not the run date.

**Reading the gap:** scores are percentile ranks (0–100) over 21 libraries, so adoption steps in even 5-point increments and the gap is a *rank* difference, not a percentage or a ratio of counts. OpenAI SDK's −73 means its hype rank sits 73 percentile points below its adoption rank — read it as "near the top on installs, near the bottom on attention", not "73% more used than talked about".

**How the 24 tools were chosen:** a hand-picked, purposive sample — well-known open-source AI developer tools across agent frameworks (LangChain, AutoGen, CrewAI, …), model SDKs, vector stores, observability, evaluation and inference, plus 3 Docker-first platforms (full list in `src/collect.py`). It is not a random sample or a market census, and other significant tools are missing. Both the correlation result and the 68% concentration figure are conditional on this sample: adding or removing a few tools would move them, so treat both as properties of this set, not of "the AI tooling market".

**Sensitivity:** varying the hype weights (velocity/stars) leaves the rankings unchanged — top gaps are robust to weight choice:

| Velocity / stars | Top‑5 hype gaps | Top‑3 workhorses |
|---|---|---|
| 40 / 60 | AutoGen, vLLM, CrewAI, LlamaIndex, Browser Use | OpenAI SDK, pgvector, Vercel AI SDK |
| 50 / 50 | AutoGen, vLLM, CrewAI, LlamaIndex, Browser Use | OpenAI SDK, pgvector, Vercel AI SDK |
| 60 / 40 (used) | AutoGen, vLLM, CrewAI, LlamaIndex, Browser Use | OpenAI SDK, pgvector, Vercel AI SDK |
| 70 / 30 | AutoGen, vLLM, CrewAI, LlamaIndex, Browser Use | OpenAI SDK, pgvector, Vercel AI SDK |

(Full output: `data/processed/hype_sensitivity.csv`.)

**Sample limits:** n = 24 tools, single snapshot, so findings are exploratory, not conclusive.

![Stars vs monthly installs (log scales, 21 libraries) — no visible relationship](assets/stars_vs_installs.png)

**Platforms & missing data:** Docker‑first platforms (Dify, n8n, OpenHands) are excluded from install‑based ranking and scoring, because package downloads undercount them. pgvector publishes versions as tags, not GitHub Releases, so its release count is treated as **missing**, not zero (AutoGen's zero is genuine: releases exist, none in the last 12 months). Vercel AI SDK's release count is a floor: it exceeds GitHub's 10,000‑item pagination cap.

**Caveats:**

- **Installs ≠ deliberate users.** Counts include CI systems, mirrors and transitive dependency installs, so they overstate human adoption for dependency hubs like OpenAI SDK.
- **Ollama is undercounted** like the platforms: most installs happen outside npm/PyPI (binaries, Docker, GitHub releases), so its package‑install rank is a floor, not a measure.
- **Stars are gameable** and launch‑timing‑sensitive; treat them as a discovery signal, not a selection criterion.
- **Open issues per 1,000 stars is a ratio with a small‑denominator problem:** low‑star tools (e.g. Phoenix, ~12.5k stars) get inflated values, so read the support‑load chart as a rough flag, not a ranking of support quality. Maintenance conclusions are likewise modest: in this snapshot exactly one library (AutoGen) shipped zero releases in 12 months, so page 2 headlines one outlier, not a pattern.
- **Single snapshot (December 2026):** this shows stock, not growth. Rerunning the pipeline overwrites the previous snapshot outputs (`tools_raw.json`, `tools_scored.csv`, `data.json` — no version history unless committed) rather than building a time series.

**Reproduce:**

```bash
pip install -r requirements.txt
GITHUB_TOKEN=<token> python src/collect.py --refresh   # token avoids the 60 req/hr anonymous limit
python src/analyze.py
# open powerbi/AI-Tooling-2026/AI-Tooling-2026.pbip in Power BI Desktop and Refresh
# (CSV data is embedded in the model queries — no file paths or parameters to set, works from any folder)
```

**Skills demonstrated:** API data collection (GitHub REST, npm, PyPI) · SQL (DuckDB percentile scoring) · Python (pandas, scipy, matplotlib) · Power BI (PBIP, DAX, custom theme) · data‑quality handling (missing vs zero, pagination caps, renamed repos) · metric design (like‑for‑like populations, sensitivity checks)
