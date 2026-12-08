"""
collect.py — pull live adoption signals for AI developer tools.

Sources (all public, no API key required):
  * GitHub REST API      -> stars, forks, open issues, age, last push, releases
  * npm registry API     -> monthly downloads for JS packages
  * pypistats.org API    -> monthly downloads for Python packages

Responses are cached in data/cache/ so the analysis is reproducible and we
stay inside GitHub's 60 requests/hour unauthenticated limit. Re-run with
--refresh to pull fresh numbers (set GITHUB_TOKEN to avoid the limit).

Run:  python src/collect.py [--refresh]
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache"
TOKEN = os.environ.get("GITHUB_TOKEN")
# Fixed snapshot date for reproducibility: the 12-month release window, ages
# and scores are all computed as of this date, not the run date. Bump it when
# re-pulling fresh data (--refresh).
SNAPSHOT_DATE = dt.date(2026, 12, 8)

# repo, display name, category, npm package, pypi package
TOOLS = [
    ("langchain-ai/langchain", "LangChain", "Agent framework", "langchain", "langchain"),
    ("langchain-ai/langgraph", "LangGraph", "Agent framework", None, "langgraph"),
    ("run-llama/llama_index", "LlamaIndex", "RAG framework", None, "llama-index"),
    ("crewAIInc/crewAI", "CrewAI", "Agent framework", None, "crewai"),
    ("microsoft/autogen", "AutoGen", "Agent framework", None, "autogen-agentchat"),
    ("microsoft/semantic-kernel", "Semantic Kernel", "Agent framework", None, "semantic-kernel"),
    ("pydantic/pydantic-ai", "Pydantic AI", "Agent framework", None, "pydantic-ai"),
    ("openai/openai-python", "OpenAI SDK", "Model SDK", "openai", "openai"),
    ("vercel/ai", "Vercel AI SDK", "Model SDK", "ai", None),
    ("browser-use/browser-use", "Browser Use", "Agent framework", None, "browser-use"),
    ("All-Hands-AI/OpenHands", "OpenHands", "Agent platform", None, "openhands-ai"),
    ("langgenius/dify", "Dify", "Agent platform", None, None),
    ("n8n-io/n8n", "n8n", "Agent platform", "n8n", None),
    ("chroma-core/chroma", "Chroma", "Vector store", "chromadb", "chromadb"),
    ("qdrant/qdrant", "Qdrant", "Vector store", None, "qdrant-client"),
    ("weaviate/weaviate", "Weaviate", "Vector store", None, "weaviate-client"),
    ("pgvector/pgvector", "pgvector", "Vector store", None, "pgvector"),
    ("milvus-io/milvus", "Milvus", "Vector store", None, "pymilvus"),
    ("langfuse/langfuse", "Langfuse", "Observability", "langfuse", "langfuse"),
    ("Arize-ai/phoenix", "Phoenix", "Observability", None, "arize-phoenix"),
    ("promptfoo/promptfoo", "promptfoo", "Evaluation", "promptfoo", "promptfoo"),
    ("confident-ai/deepeval", "DeepEval", "Evaluation", None, "deepeval"),
    ("ollama/ollama", "Ollama", "Inference", "ollama", "ollama"),
    ("vllm-project/vllm", "vLLM", "Inference", None, "vllm"),
]

HEADERS = {"User-Agent": "portfolio-analytics/1.0", "Accept": "application/json"}


def _get(url: str, path: pathlib.Path, refresh: bool, retries: int = 3):
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = dict(HEADERS)
    if TOKEN and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {TOKEN}"
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as r:
                payload = json.load(r)
            path.write_text(json.dumps(payload), encoding="utf-8")
            return payload
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                wait = 2 ** attempt * 5
                print(f"  rate limited ({e.code}), waiting {wait}s", flush=True)
                time.sleep(wait)
                continue
            if e.code == 404:
                return None
            raise
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(2)
    return None


def main() -> int:
    refresh = "--refresh" in sys.argv

    # cheap budget check (only counts if not cached)
    if not refresh and (CACHE / "github").exists() and any((CACHE / "github").glob("*.json")):
        print("using cached responses (pass --refresh to re-pull)")
    elif not TOKEN:
        rl = _get("https://api.github.com/rate_limit", CACHE / "rate_limit.json", True)
        remaining = rl["resources"]["core"]["remaining"] if rl else 0
        needed = len(TOOLS) * 2
        print(f"GitHub anonymous budget: {remaining} left, {needed} needed")
        if remaining < needed:
            print("Not enough GitHub calls. Set GITHUB_TOKEN or run later.", file=sys.stderr)
            return 1

    rows = []
    cutoff = (dt.datetime.combine(SNAPSHOT_DATE, dt.time.min, tzinfo=dt.timezone.utc) - dt.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for repo, name, category, npm, pypi in TOOLS:
        slug = repo.replace("/", "__")
        meta = _get(f"https://api.github.com/repos/{repo}", CACHE / "github" / f"{slug}.json", refresh)
        if not meta:
            print(f"  skip {name}: repo not found")
            continue
        # Paginate releases until a whole page is older than the 12-month
        # cutoff. (Fetching only page 1 caps counts at 100 -- several tools
        # ship far more than that in a year, so counts would understate them.)
        releases = []
        releases_failed = False
        releases_capped = False
        page = 1
        while True:  # terminates via the break conditions (finite release history)
            try:
                page_data = _get(
                    f"https://api.github.com/repos/{repo}/releases?per_page=100&page={page}",
                    CACHE / "github" / f"{slug}__releases_p{page}.json",
                    refresh,
                )
            except Exception as e:
                # GitHub caps list pagination at 1000 items (422 beyond that).
                # Past page 1 that means "count is a floor", not missing data.
                if page == 1:
                    raise
                print(f"  WARNING {name}: releases pagination stopped at page {page} ({e}); count is a floor")
                releases_capped = True
                break
            if page_data is None:
                releases_failed = True
                break
            releases.extend(page_data)
            if len(page_data) < 100:
                break
            published = [r.get("published_at") for r in page_data if r.get("published_at")]
            if not published or max(published) < cutoff:
                break
            page += 1
        if releases_failed:
            print(f"  WARNING {name}: releases fetch incomplete")

        # Open issues excluding PRs: meta["open_issues_count"] counts issues +
        # pull requests together, which would mislabel the support-load chart.
        # The search API's type:issue total is issues only (1 request/tool).
        meta_issues = meta.get("open_issues_count")
        issues_only = None
        # Use the canonical full_name from meta: renamed orgs (e.g. OpenHands)
        # redirect on the repo endpoint but fail validation in Search.
        search_repo = meta.get("full_name") or repo
        try:
            search = _get(
                f"https://api.github.com/search/issues?q=repo:{search_repo}+type:issue+state:open&per_page=1",
                CACHE / "github" / f"{slug}__open_issues.json",
                refresh,
            )
        except Exception as e:
            print(f"  WARNING {name}: issues search failed ({e})")
            search = None
        if search is not None:
            issues_only = search.get("total_count")
        if issues_only is None:
            print(f"  WARNING {name}: issues-only count unavailable, falling back to meta count (includes PRs)")
            issues_only = meta_issues

        npm_dl = None
        if npm:
            npm_dl = _get(
                f"https://api.npmjs.org/downloads/point/last-month/{npm}",
                CACHE / "npm" / f"{npm.replace('/', '__')}.json",
                refresh,
            )
        pypi_dl = None
        if pypi:
            pypi_dl = _get(
                f"https://pypistats.org/api/packages/{pypi}/recent",
                CACHE / "pypi" / f"{pypi}.json",
                refresh,
            )

        rows.append({
            "repo": repo,
            "name": name,
            "category": category,
            "npm_package": npm,
            "pypi_package": pypi,
            "stars": meta.get("stargazers_count"),
            "forks": meta.get("forks_count"),
            "open_issues": issues_only,
            "open_prs": (meta_issues - issues_only) if (meta_issues is not None and issues_only is not None) else None,
            "created_at": meta.get("created_at"),
            "pushed_at": meta.get("pushed_at"),
            "archived": meta.get("archived"),
            "license": (meta.get("license") or {}).get("spdx_id"),
            "description": meta.get("description"),
            "release_count": len(releases),
            "releases_pagination_capped": releases_capped,
            # releases[0] is not necessarily the latest published (drafts/prerelease
            # ordering), so take the max published_at explicitly (e.g. Chroma).
            "last_release_at": max(
                (r["published_at"] for r in releases if r.get("published_at")), default=None
            ),
            # Missing != zero: a repo with no GitHub Releases at all (e.g. pgvector,
            # which publishes versions as tags) or a failed fetch has releases_12m =
            # null, so scoring renormalizes instead of penalising it as "unmaintained".
            "releases_12m": None if (releases_failed or not releases) else sum(
                1 for r in releases
                if r.get("published_at") and r["published_at"] >= cutoff
            ),
            "npm_downloads_month": (npm_dl or {}).get("downloads") if npm_dl else None,
            "pypi_downloads_month": ((pypi_dl or {}).get("data") or {}).get("last_month") if pypi_dl else None,
        })
        print(f"  {name:<16} stars={rows[-1]['stars']:>7,}  "
              f"npm={rows[-1]['npm_downloads_month'] or 0:>12,}  "
              f"pypi={rows[-1]['pypi_downloads_month'] or 0:>12,}")

    out = ROOT / "data" / "raw" / "tools_raw.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"\n{len(rows)} tools -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
