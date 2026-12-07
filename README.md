# AI Tooling 2026 — Attention vs. Adoption

![Dashboard preview](assets/dashboard.png)

**Business question:** if you were choosing an AI stack — or deciding where to spend DevRel and platform budget — would you follow GitHub stars? Or are stars a misleading proxy for actual use?

**Answer:** they diverge sharply. Across 24 AI developer tools, **two SDKs absorb 68% of all monthly package installs**, while several of the most-starred agent frameworks sit far below their attention. The interesting signal is the *gap* between attention and adoption — and the maintenance behaviour underneath it.

[Open the dashboard](dashboard/index.html) · 24 tools · 1.62M GitHub stars · **1.24B monthly installs**

---

## Why this project is different

Most portfolio projects start with a CSV someone handed you. This one starts with a **live ingestion pipeline**:

- GitHub REST API — stars, forks, open issues, age, last push, release history
- npm registry — monthly downloads for JS packages
- pypistats.org — monthly downloads for Python packages

The pipeline caches every response, so it is reproducible and respects API limits. The analysis then separates **attention** (stars, star velocity) from **adoption** (installs, installs per star) from **maintenance** (release cadence, repo freshness). That separation is the whole point: one number cannot answer "is this tool healthy?"

## Method

| Signal | Source | Why it matters |
|---|---|---|
| Stars, star velocity | GitHub API | Attention; easy to game, so used only for the hype score |
| Monthly installs | npm + PyPI | Closest public proxy for real use |
| Installs per star | derived | How much actual use each unit of attention buys |
| Releases (12m) | GitHub releases | Whether the tool is being actively shipped |
| Days since push, open issues | GitHub API | Maintenance and support load |

**Adoption score** (0–100, percentile composite): 45% installs, 25% installs per star, 15% releases, 15% freshness.
**Hype score** (0–100): 60% star velocity, 40% absolute stars.
**Hype gap** = hype − adoption. Positive means more talked about than used.

Platforms distributed mainly via Docker (**Dify, n8n, OpenHands**) are excluded from install-based ranking, because package downloads systematically undercount them. They are shown separately rather than quietly penalised.

## Findings

1. **Installs are extremely concentrated.** OpenAI SDK (~650M/month) and Vercel AI SDK (~194M/month) account for **68%** of all installs in the set. The rest of the market shares the remaining third.
2. **Attention is a poor proxy.** OpenAI SDK has the largest *negative* gap (−58): heavily installed, comparatively little star attention. AutoGen has the largest positive gap (+58): 62k stars, 446k installs, and **no release since September 2025** despite continued commits.
3. **LangChain is the only agent framework that is both widely discussed and widely installed** (174M installs, 150k stars). LlamaIndex has 53k stars but 105× fewer installs — a caution against reading stars as market share.
4. **Ollama and Browser Use are genuine dual winners** — high attention *and* high installs — which is rare in this set. vLLM and CrewAI sit closer to the "hyped" quadrant.
5. **Maintenance quality varies more than adoption.** Several tools shipped 100+ releases in the last year; others shipped none. High installs with no recent release is a hidden upgrade/security risk, not a badge of stability.
6. **Platforms are invisible to package metrics.** Dify (163k stars) and n8n (213k stars) are among the most-starred tools here, but Docker-first distribution means install counts cannot compare them. Any "winner" ranking that ignores distribution model is wrong.

## What I would do with this

- **If choosing a stack:** default to the high-install, actively released SDKs (OpenAI, Vercel AI SDK); use LangGraph or LangChain when you need orchestration; use pgvector if you already run Postgres; add Langfuse for observability. Treat star count as a discovery signal, not a selection criterion.
- **If running DevRel:** the largest positive gaps (AutoGen, vLLM, Browser Use, CrewAI) are where attention exists but usage lags — education, integration guides and benchmarks can convert that attention. The negative-gap tools need enterprise case studies, not more reach.
- **If doing technical due diligence:** a tool with high installs but no releases in 12 months is a maintenance risk. Check releases and issue load before standardising on it.

These are hypotheses from a single snapshot, not investment advice.

## Structure

```
01-ai-tooling-adoption/
├── dashboard/            # interactive report (open index.html)
├── data/
│   ├── raw/tools_raw.json
│   ├── cache/            # cached API responses (GitHub, npm, PyPI)
│   └── processed/tools_scored.csv
├── sql/01_adoption_metrics.sql
└── src/
    ├── collect.py        # live ingestion + caching
    └── analyze.py        # scoring, quadrants, dashboard export
```

## Reproduce

```bash
pip install -r requirements.txt
python src/collect.py        # uses cache; --refresh to re-pull
python src/analyze.py
# open dashboard/index.html
```

Set `GITHUB_TOKEN` to avoid the 60-request/hour anonymous limit.

## Caveats

- **Installs ≠ users.** CI pipelines, mirrors and metapackage splits inflate PyPI counts; some tools split installs across sub-packages, which understates them.
- **Stars are gameable** and heavily influenced by launch timing and marketing.
- **Single snapshot.** This shows stock, not growth. The next iteration should store daily snapshots and compute 30/90-day growth — the pipeline is built to support that.
- **Release counts are not quality.** Daily releases can mean instability as easily as velocity.
- **Tools are a curated set**, not the whole market. Adding/removing a tool changes percentile ranks.

## Skills demonstrated

API ingestion and caching · data modelling in SQL · metric design (attention vs adoption vs maintenance) · percentile scoring · log-scale visualisation · dashboard design · written analysis with explicit limitations
