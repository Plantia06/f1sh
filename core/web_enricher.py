"""Fast, free, zero-quota web enrichment via official Wikipedia API (VI & EN).

Used to supplement museum exhibit records with broader historical context,
weapon comparisons, technical background, and museum visitor details without
hitting Free Tier Google Search Grounding 429 limits.
"""
from __future__ import annotations

import concurrent.futures
import re
from typing import Any

import requests

HEADERS = {"User-Agent": "WarRemnantsMuseumGuide/1.0 (educational museum assistant)"}


def _search_wiki_lang(query: str, lang: str = "vi", limit: int = 2) -> list[dict[str, str]]:
    endpoint = f"https://{lang}.wikipedia.org/w/api.php"
    try:
        r = requests.get(
            endpoint,
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": limit,
                "format": "json",
            },
            headers=HEADERS,
            timeout=2.5,
        )
        if r.status_code != 200:
            return []
        hits = r.json().get("query", {}).get("search", [])
        titles = [h["title"] for h in hits if h.get("title")]
        if not titles:
            return []

        r2 = requests.get(
            endpoint,
            params={
                "action": "query",
                "prop": "extracts|info",
                "exintro": 1,
                "explaintext": 1,
                "exchars": 700,
                "inprop": "url",
                "titles": "|".join(titles),
                "format": "json",
            },
            headers=HEADERS,
            timeout=2.5,
        )
        if r2.status_code != 200:
            return []
        pages = r2.json().get("query", {}).get("pages", {})
        out: list[dict[str, str]] = []
        for p in pages.values():
            extract = (p.get("extract") or "").strip()
            title = (p.get("title") or "").strip()
            url = (p.get("fullurl") or "").strip()
            if title and extract:
                out.append({
                    "title": f"{title} (Wikipedia {lang.upper()})",
                    "url": url,
                    "extract": re.sub(r"\s+", " ", extract)[:650],
                })
        return out
    except Exception:
        return []


VI_DIACRITIC_RE = re.compile(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.I)


def fetch_historical_context(queries: list[str], max_results: int = 3) -> tuple[str, list[dict[str, str]]]:
    """Run up to 2 lightweight Wikipedia lookups in parallel (total budget ~1s).
    Routes Vietnamese queries to vi.wikipedia.org and English queries to en.wikipedia.org.
    """
    clean_queries = [q.strip() for q in queries if q and len(q.strip()) >= 3][:2]
    if not clean_queries:
        return "", []

    results: list[dict[str, str]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futs = []
        for q in clean_queries:
            if VI_DIACRITIC_RE.search(q):
                futs.append(pool.submit(_search_wiki_lang, q, "vi", 2))
            else:
                futs.append(pool.submit(_search_wiki_lang, q, "en", 2))
        for fut in concurrent.futures.as_completed(futs, timeout=3.5):
            try:
                results.extend(fut.result())
            except Exception:
                pass

    seen_urls: set[str] = set()
    unique: list[dict[str, str]] = []
    for item in results:
        u = item["url"]
        if u and u not in seen_urls:
            seen_urls.add(u)
            unique.append(item)
        if len(unique) >= max_results:
            break

    if not unique:
        return "", []

    context_blocks = [
        f"- **{it['title']}**: {it['extract']}"
        for it in unique
    ]
    sources = [{"title": it["title"], "url": it["url"]} for it in unique]
    return "\n".join(context_blocks), sources
