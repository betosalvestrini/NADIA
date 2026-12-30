"""Lightweight live internet search tool (stdlib HTML parser + httpx, zero extra bloat)."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from pydantic import BaseModel

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; ARM64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

WEB_SEARCH_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": (
            "Search the live internet for up-to-date facts, releases, news, or documentation "
            "and return concise cited snippets."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query string."},
                "max_results": {
                    "type": "integer",
                    "default": 4,
                    "description": "Maximum number of results to return.",
                },
            },
            "required": ["query"],
        },
    },
}


class SearchResult(BaseModel):
    """Single cited internet search hit."""

    title: str
    url: str
    snippet: str
    source: str = "duckduckgo"


_STOP_WORDS = {
    "what", "who", "when", "where", "why", "how", "is", "are", "was", "were", "the", "a", "an",
    "in", "on", "of", "to", "for", "and", "or", "does", "do", "did", "can", "it", "its", "use",
    "uses", "rated", "tell", "me", "about", "explain", "concise", "sentences", "two",
}


def _simplify_query(query: str) -> str:
    """Strip conversational stop words so keyword APIs (Wikipedia/DDG) return exact hits."""
    cleaned = re.sub(r"[^\w.\-+ ]+", " ", query)
    tokens = [t for t in cleaned.split() if t.lower() not in _STOP_WORDS]
    return " ".join(tokens) if tokens else query.strip()
def _clean_ddg_url(href: str) -> str:
    raw = html.unescape(href).strip()
    if raw.startswith("//"):
        raw = f"https:{raw}"
    parsed = urlparse(raw)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        if "uddg" in qs and qs["uddg"]:
            return unquote(qs["uddg"][0])
    return raw


class _DuckDuckGoHtmlParser(HTMLParser):
    """Minimal stdlib parser for https://html.duckduckgo.com/html/ results."""

    def __init__(self) -> None:
        super().__init__()
        self.results: list[SearchResult] = []
        self._in_title = False
        self._in_snippet = False
        self._cur_title: list[str] = []
        self._cur_href: str = ""
        self._cur_snippet: list[str] = []

    def _flush(self) -> None:
        title = re.sub(r"\s+", " ", "".join(self._cur_title)).strip()
        snippet = re.sub(r"\s+", " ", "".join(self._cur_snippet)).strip()
        if title and self._cur_href:
            self.results.append(
                SearchResult(
                    title=title,
                    url=_clean_ddg_url(self._cur_href),
                    snippet=snippet,
                    source="duckduckgo_html",
                )
            )
        self._cur_title = []
        self._cur_href = ""
        self._cur_snippet = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        cls = (attr_map.get("class") or "").lower()
        if tag == "a" and "result__a" in cls:
            self._flush()
            self._in_title = True
            self._cur_href = attr_map.get("href") or ""
        elif tag in {"a", "div", "span"} and "result__snippet" in cls:
            self._in_snippet = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_title:
            self._in_title = False
        elif tag in {"a", "div", "span"} and self._in_snippet:
            self._in_snippet = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._cur_title.append(data)
        elif self._in_snippet:
            self._cur_snippet.append(data)

    def finish(self) -> list[SearchResult]:
        self._flush()
        return self.results


def parse_duckduckgo_html(markup: str, max_results: int = 4) -> list[SearchResult]:
    """Parse DuckDuckGo HTML Lite markup into SearchResult entries."""
    parser = _DuckDuckGoHtmlParser()
    parser.feed(markup)
    return parser.finish()[:max_results]


def _search_ddg_html(client: httpx.Client, query: str, max_results: int) -> list[SearchResult]:
    resp = client.post(
        "https://html.duckduckgo.com/html/",
        data={"q": query, "b": ""},
        headers={"User-Agent": _USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
    )
    if resp.status_code != 200:
        return []
    return parse_duckduckgo_html(resp.text, max_results=max_results)


def _search_ddg_instant(client: httpx.Client, query: str, max_results: int) -> list[SearchResult]:
    resp = client.get(
        "https://api.duckduckgo.com/",
        params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
        headers={"User-Agent": _USER_AGENT},
    )
    if resp.status_code != 200:
        return []
    data = resp.json()
    results: list[SearchResult] = []
    abstract = str(data.get("AbstractText") or "").strip()
    if abstract:
        results.append(
            SearchResult(
                title=str(data.get("Heading") or query),
                url=str(data.get("AbstractURL") or ""),
                snippet=abstract,
                source="duckduckgo_instant",
            )
        )
    for topic in data.get("RelatedTopics") or []:
        if len(results) >= max_results:
            break
        if isinstance(topic, dict) and topic.get("Text") and topic.get("FirstURL"):
            results.append(
                SearchResult(
                    title=str(topic["Text"]).split(" - ", 1)[0][:80],
                    url=str(topic["FirstURL"]),
                    snippet=str(topic["Text"])[:280],
                    source="duckduckgo_instant",
                )
            )
    return results[:max_results]


def _search_wikipedia(
    client: httpx.Client, query: str, max_results: int
) -> list[SearchResult]:
    kw = _simplify_query(query)
    resp = client.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": kw,
            "srlimit": str(max_results),
            "format": "json",
        },
        headers={
            "User-Agent": "NADIA-Local-Assistant/0.1 (https://github.com/betosalvestrini/NADIA)"
        },
    )
    if resp.status_code != 200:
        return []
    data = resp.json()
    hits = data.get("query", {}).get("search", [])
    results: list[SearchResult] = []
    for hit in hits[:max_results]:
        title = str(hit.get("title") or "")
        raw_snippet = str(hit.get("snippet") or "")
        snippet = re.sub(r"<[^>]+>", "", html.unescape(raw_snippet)).strip()
        url = f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}" if title else ""
        if title:
            results.append(
                SearchResult(title=title, url=url, snippet=snippet, source="wikipedia")
            )
    return results


def _search_github_repo(
    client: httpx.Client, query: str, max_results: int
) -> list[SearchResult]:
    """Optional focused fallback for open-source library/repo queries (e.g. llama.cpp)."""
    kw = _simplify_query(query)
    if not any(tok in kw.lower() for tok in ("llama.cpp", "github", "repo", "license", "release")):
        return []
    resp = client.get(
        "https://api.github.com/search/repositories",
        params={"q": kw.split()[0], "per_page": str(min(max_results, 2))},
        headers={"Accept": "application/vnd.github+json", "User-Agent": "NADIA-Local-Assistant"},
    )
    if resp.status_code != 200:
        return []
    items = resp.json().get("items") or []
    results: list[SearchResult] = []
    for repo in items[:max_results]:
        lic = (repo.get("license") or {}).get("spdx_id") or "unknown"
        desc = str(repo.get("description") or "").strip()
        stars = repo.get("stargazers_count", 0)
        results.append(
            SearchResult(
                title=str(repo.get("full_name") or ""),
                url=str(repo.get("html_url") or ""),
                snippet=f"{desc} | License: {lic} | Stars: {stars}",
                source="github_api",
            )
        )
    return results


def _search_ddg_lite(client: httpx.Client, query: str, max_results: int) -> list[SearchResult]:
    """Fallback parser for https://lite.duckduckgo.com/lite/ when HTML endpoint throttles."""
    resp = client.post(
        "https://lite.duckduckgo.com/lite/",
        data={"q": query},
        headers={"User-Agent": _USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
    )
    if resp.status_code != 200:
        return []
    links = re.findall(
        r'<a[^>]+href="([^"]+)"[^>]+class=[\'"]result-link[\'"][^>]*>(.*?)</a>',
        resp.text,
        flags=re.S | re.I,
    )
    snippets = re.findall(
        r'<td[^>]+class=[\'"]result-snippet[\'"][^>]*>(.*?)</td>',
        resp.text,
        flags=re.S | re.I,
    )
    results: list[SearchResult] = []
    for idx, (href, raw_title) in enumerate(links[:max_results]):
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", raw_title))).strip()
        raw_snip = snippets[idx] if idx < len(snippets) else ""
        snippet = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", raw_snip))).strip()
        if title and href:
            results.append(
                SearchResult(
                    title=title,
                    url=_clean_ddg_url(href),
                    snippet=snippet,
                    source="duckduckgo_lite",
                )
            )
    return results


def _fetch_wikipedia_extract(client: httpx.Client, title: str, max_chars: int = 1100) -> str:
    """Fetch a clean plain-text intro extract for a Wikipedia article title."""
    resp = client.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "prop": "extracts",
            "exintro": "1",
            "explaintext": "1",
            "exchars": str(max_chars),
            "titles": title,
            "format": "json",
        },
        headers={
            "User-Agent": "NADIA-Local-Assistant/0.3 (https://github.com/betosalvestrini/NADIA)"
        },
    )
    if resp.status_code != 200:
        return ""
    pages = resp.json().get("query", {}).get("pages") or {}
    for page in pages.values():
        ext = str(page.get("extract") or "").strip()
        if ext:
            return re.sub(r"\s+", " ", ext)
    return ""


def _enrich_wikipedia_hit(
    client: httpx.Client, item: SearchResult, query: str = ""
) -> SearchResult:
    """Enrich a Wikipedia hit with its intro extract without discarding matched snippet text."""
    if "en.wikipedia.org/wiki/" not in item.url:
        return item
    try:
        title = unquote(urlparse(item.url).path.split("/wiki/", 1)[1]).replace("_", " ")
        ext = _fetch_wikipedia_extract(client, title)
        if not ext:
            return item
        orig = item.snippet.strip()
        if not orig:
            return item.model_copy(update={"snippet": ext})
        # Never discard query-matched snippet keywords missing from the article intro.
        q_tokens = [t.lower() for t in _simplify_query(query).split() if len(t) >= 3]
        orig_low = orig.lower()
        ext_low = ext.lower()
        missing_in_ext = [t for t in q_tokens if t in orig_low and t not in ext_low]
        if missing_in_ext:
            combined = f"{orig} | {ext}"
            return item.model_copy(update={"snippet": combined[:1300]})
        if len(ext) > len(orig):
            return item.model_copy(update={"snippet": ext})
    except (httpx.HTTPError, ValueError, IndexError):
        pass
    return item


def search_web_live(
    query: str,
    max_results: int = 4,
    timeout: float = 10.0,
    use_cache: bool = True,
    force_refresh: bool = False,
) -> list[SearchResult]:
    """Run live internet search with Hot/Cold cache, offline fallback & multi-engine cascade."""
    cleaned = query.strip()
    if not cleaned:
        return []

    cache = None
    if use_cache:
        from nadia.tools.web_knowledge_cache import get_web_knowledge_cache

        cache = get_web_knowledge_cache()
        if not force_refresh:
            hit = cache.lookup(cleaned, allow_stale_offline=False)
            if hit is not None and hit.results:
                out_cached: list[SearchResult] = []
                for item in hit.results[:max_results]:
                    sr = SearchResult.model_validate(item)
                    out_cached.append(
                        sr.model_copy(update={"source": f"cached_{hit.tier}:{sr.source}"})
                    )
                return out_cached

    results: list[SearchResult] = []
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        for fn in (
            _search_ddg_html,
            _search_ddg_lite,
            _search_github_repo,
            _search_ddg_instant,
            _search_wikipedia,
        ):
            try:
                found = fn(client, cleaned, max_results)
            except (httpx.HTTPError, ValueError):
                found = []
            if found:
                for item in found:
                    if len(results) >= max_results:
                        break
                    if item.url and any(existing.url == item.url for existing in results):
                        continue
                    results.append(item)
            if len(results) >= max_results:
                break
        enriched_count = 0
        for idx, item in enumerate(results):
            if enriched_count >= 2:
                break
            if "en.wikipedia.org/wiki/" in item.url:
                results[idx] = _enrich_wikipedia_hit(client, item, query=cleaned)
                enriched_count += 1

    final = results[:max_results]
    if cache is not None:
        if final:
            cache.store(cleaned, [r.model_dump() for r in final])
        else:
            # Offline or transient failure: fall back gracefully to stale Cold FTS5 hit.
            stale = cache.lookup(cleaned, allow_stale_offline=True)
            if stale is not None and stale.results:
                return [
                    SearchResult.model_validate(item).model_copy(
                        update={"source": f"cached_offline:{item.get('source', 'web')}"}
                    )
                    for item in stale.results[:max_results]
                ]
    return final


def format_search_context(query: str, results: list[SearchResult], voice_mode: bool = False) -> str:
    """Format search hits into crisp bulleted facts tailored for small 1.5B-8B models."""
    if not results:
        return f"No live web search results were found for: {query}"
    if voice_mode:
        lines = [
            f"[WEB SEARCH FACTS for '{query}'] "
            "Use ONLY these facts to answer clearly and naturally (do not read bracket citations):"
        ]
        for res in results:
            lines.append(f"- {res.title}: {res.snippet}")
        return "\n".join(lines)
    lines = [
        f"[WEB SEARCH FACTS for '{query}'] "
        "State ONLY facts present below, cite [n], and do not invent extra model names or details:"
    ]
    for idx, res in enumerate(results, start=1):
        lines.append(f"- [{idx}] {res.title} ({res.source}) — {res.snippet}")
    return "\n".join(lines)


def augment_prompt_with_search(
    prompt: str,
    max_results: int = 4,
) -> tuple[str, list[SearchResult]]:
    """Run live web search for prompt and return (augmented_prompt, results)."""
    results = search_web_live(prompt, max_results=max_results)
    context = format_search_context(prompt, results)
    augmented = f"{context}\n\nQuestion: {prompt}\nAnswer concisely with [n] citations:"
    return augmented, results
