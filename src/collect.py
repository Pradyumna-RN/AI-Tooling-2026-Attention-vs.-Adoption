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
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for repo, name, category, npm, pypi in TOOLS:
        slug = repo.replace("/", "__")
        meta = _get(f"https://api.github.com/repos/{repo}", CACHE / "github" / f"{slug}.json", refresh)
        if not meta:
            print(f"  skip {name}: repo not found")
            continue
        releases = _get(
            f"https://api.github.com/repos/{repo}/releases?per_page=100",
            CACHE / "github" / f"{slug}__releases.json",
            refresh,
        ) or []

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
            "open_issues": meta.get("open_issues_count"),
            "created_at": meta.get("created_at"),
            "pushed_at": meta.get("pushed_at"),
            "archived": meta.get("archived"),
            "license": (meta.get("license") or {}).get("spdx_id"),
            "description": meta.get("description"),
            "release_count": len(releases),
            "last_release_at": releases[0]["published_at"] if releases else None,
            "releases_12m": sum(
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
