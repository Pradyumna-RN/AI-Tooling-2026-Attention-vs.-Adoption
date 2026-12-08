# AI Tooling 2026 — Attention vs. Adoption

**Business question:** if you were choosing an AI stack — or deciding where to spend DevRel and platform budget — would you follow GitHub stars? Or are stars a misleading proxy for actual use?

**Answer:** they diverge sharply. Across 24 AI developer tools, **two SDKs absorb 68% of all monthly package installs**, while several of the most-starred agent frameworks sit far below their attention. The interesting signal is the *gap* between attention and adoption — and the maintenance behaviour underneath it.

![Power BI dashboard, page 1 — the gap](assets/dashboard-powerbi.png)

*[Open the Power BI dashboard](powerbi/AI-Tooling-2026/AI-Tooling-2026.pbip)* (2 pages; page 2 covers scores, support load and all 24 tools) · 24 tools · 1.62M GitHub stars · **1.26B monthly installs**

## Three findings

1. **Installs are extremely concentrated.** OpenAI SDK (~656M/month) and Vercel AI SDK (~194M/month) account for **68%** of all installs in the set, ahead of LangChain (~176M/month). The rest of the market shares the remaining third. Caveat: package downloads include transitive and CI installs, so part of OpenAI SDK's lead reflects dependency ubiquity rather than deliberate choice.
2. **Attention is a poor proxy for use.** The largest hype gap is AutoGen (**+62**: 62k stars, 454k installs, and no release in 12 months — last release September 2025). The largest workhorse gaps are OpenAI SDK (**−77**) and pgvector (**−68**): heavily installed, comparatively little talked about.
3. **LangChain, LangGraph and Browser Use are the Leaders‑quadrant agent frameworks** (above‑median installs *and* stars), but LangChain stands apart on scale — ~176M installs with 150k stars, about 3× LangGraph's installs. LlamaIndex has 53k stars but only ~1.7M installs, roughly 100× fewer than LangChain — a caution against reading stars as market share.

## Method

**Pipeline:** `src/collect.py` pulls GitHub REST (stars, issues‑only counts excluding PRs, releases **paginated to the 12‑month cutoff**, last release = max `published_at`), npm and PyPI monthly downloads, with response caching. `sql/01_adoption_metrics.sql` + `src/analyze.py` score the tools; `powerbi/build_dashboard.py` regenerates the report CSVs from `powerbi/data.json` and rebuilds the two‑page PBIP report.

**Scores (0–100, percentile composites):** *Adoption* = monthly installs percentile alone, ranked over the 21 libraries only (installs‑per‑star was dropped so stars don't build part of the gap into the formula). *Hype* = 60% star velocity + 40% absolute stars, over all 24 tools. *Gap* = hype − adoption. Quadrants split libraries at their median installs/stars. Maintenance (releases in 12m, days since push) is shown separately and does not enter the adoption score; no tool is stale by a 90‑day‑since‑push definition (range 0–26 days). Ages and the release window are computed as of a fixed snapshot date (2026‑12‑08), not the run date.

**Platforms & missing data:** Docker‑first platforms (Dify, n8n, OpenHands) are excluded from install‑based ranking and scoring, because package downloads undercount them. pgvector publishes versions as tags, not GitHub Releases, so its release count is treated as **missing**, not zero (AutoGen's zero is genuine: releases exist, none in the last 12 months). Vercel AI SDK's release count is a floor: it exceeds GitHub's 10,000‑item pagination cap.

**Caveats:**

- **Installs ≠ deliberate users.** Counts include CI systems, mirrors and transitive dependency installs, so they overstate human adoption for dependency hubs like OpenAI SDK.
- **Ollama is undercounted** like the platforms: most installs happen outside npm/PyPI (binaries, Docker, GitHub releases), so its package‑install rank is a floor, not a measure.
- **Stars are gameable** and launch‑timing‑sensitive; treat them as a discovery signal, not a selection criterion.
- **Single snapshot (December 2026):** this shows stock, not growth. Rerunning the pipeline overwrites the previous snapshot outputs (`tools_raw.json`, `tools_scored.csv`, `data.json` — no version history unless committed) rather than building a time series.

**Reproduce:**

```bash
pip install -r requirements.txt
GITHUB_TOKEN=<token> python src/collect.py --refresh   # token avoids the 60 req/hr anonymous limit
python src/analyze.py
python powerbi/build_dashboard.py
# open powerbi/AI-Tooling-2026/AI-Tooling-2026.pbip in Power BI Desktop and Refresh
# (the model reads CSVs via the DataFolder parameter — "data" relative to the project folder)
```
