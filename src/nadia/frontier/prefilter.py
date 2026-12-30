"""Extractive sub-context pre-filtering (pure-Python BM25 windowing & JSON projection)."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from typing import Any

_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how", "in", "is", "it",
    "of", "on", "or", "that", "the", "this", "to", "was", "what", "when", "where", "which",
    "who", "why", "with", "me", "my", "you", "your",
}


def _tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(str(text or "").lower()) if t not in _STOPWORDS]


def bm25_extract_sentences(
    query: str,
    text: str,
    *,
    max_sentences: int = 5,
    neighbor_window: int = 1,
    max_chars: int = 1200,
) -> str:
    """Select the highest-scoring BM25 sentences (with neighbor context) in original order."""
    src = str(text or "").strip()
    if not src:
        return ""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", src) if s.strip()]
    if len(sentences) <= max_sentences and len(src) <= max_chars:
        return src

    q_tokens = _tokenize(query)
    if not q_tokens:
        return " ".join(sentences[:max_sentences])[:max_chars]

    doc_tokens = [_tokenize(s) for s in sentences]
    n_docs = len(doc_tokens)
    avgdl = sum(len(d) for d in doc_tokens) / max(1, n_docs)
    df: Counter[str] = Counter()
    for toks in doc_tokens:
        for tok in set(toks):
            df[tok] += 1

    k1, b = 1.2, 0.75
    scores: list[tuple[float, int]] = []
    for idx, toks in enumerate(doc_tokens):
        if not toks:
            continue
        tf = Counter(toks)
        dl = len(toks)
        score = 0.0
        for qt in set(q_tokens):
            freq = tf.get(qt, 0)
            if not freq:
                continue
            idf = math.log(1.0 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
            denom = freq + k1 * (1.0 - b + b * dl / max(1.0, avgdl))
            score += idf * (freq * (k1 + 1.0)) / max(1e-6, denom)
        if score > 0:
            scores.append((score, idx))

    if not scores:
        return " ".join(sentences[:max_sentences])[:max_chars]

    scores.sort(key=lambda item: (-item[0], item[1]))
    chosen: set[int] = set()
    for _, center in scores[: max(1, max_sentences)]:
        chosen.add(center)
        if len(chosen) >= max_sentences:
            break
        for offset in range(1, neighbor_window + 1):
            if center - offset >= 0 and len(chosen) < max_sentences:
                chosen.add(center - offset)
            if center + offset < n_docs and len(chosen) < max_sentences:
                chosen.add(center + offset)

    ordered = [sentences[i] for i in sorted(chosen)]
    out: list[str] = []
    used = 0
    for s in ordered:
        if used + len(s) + 1 > max_chars and out:
            break
        out.append(s)
        used += len(s) + 1
    return " ".join(out)[:max_chars]


def _score_obj(q_tokens: set[str], obj: Any) -> int:
    if not q_tokens:
        return 1
    blob = _tokenize(json.dumps(obj, ensure_ascii=False)[:600])
    return sum(1 for t in blob if t in q_tokens)


def _prune_nulls(obj: Any) -> Any:
    if isinstance(obj, dict):
        cleaned = {}
        for k, v in obj.items():
            if v is None or v == "" or str(k).lower() in {"uuid", "etag", "raw_html", "trace"}:
                continue
            cleaned[k] = _prune_nulls(v)
        return cleaned
    if isinstance(obj, list):
        return [_prune_nulls(x) for x in obj]
    return obj


def project_json_for_query(
    query: str,
    data: Any,
    *,
    max_items: int = 8,
    max_chars: int = 1200,
) -> str:
    """Compact noisy JSON payloads to query-relevant keys & items while preserving numbers."""
    q_tokens = set(_tokenize(query))
    clean = _prune_nulls(data)

    if isinstance(clean, list):
        scored = sorted(
            enumerate(clean),
            key=lambda pair: (-_score_obj(q_tokens, pair[1]), pair[0]),
        )
        projected: Any = [item for _, item in scored[:max_items]]
    elif isinstance(clean, dict):
        out: dict[str, Any] = {}
        for k, v in clean.items():
            k_hit = bool(q_tokens & set(_tokenize(str(k))))
            if isinstance(v, list):
                scored = sorted(
                    enumerate(v),
                    key=lambda pair: (-_score_obj(q_tokens, pair[1]), pair[0]),
                )
                out[k] = [item for _, item in scored[:max_items]]
            elif (
                k_hit
                or isinstance(v, (int, float, bool))
                or str(k).lower() in {"name", "title", "status", "error", "balance", "total"}
                or len(clean) <= max_items
            ):
                out[k] = v
        projected = out or clean
    else:
        projected = clean

    txt = json.dumps(projected, ensure_ascii=False, separators=(",", ":"))
    return txt[:max_chars]
