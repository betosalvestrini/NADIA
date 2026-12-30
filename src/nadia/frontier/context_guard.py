"""Hierarchical rolling memory & attention-sink drift guard for small-context LLMs."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from nadia.frontier.prefilter import bm25_extract_sentences

_CONSTRAINT_RE = re.compile(
    r"\b(?:must|never|always|don'?t|do not|avoid|strictly|budget|allergic(?:\s+to)?|allergy|"
    r"vegan|vegetarian|gluten[- ]free|dairy[- ]free|nut[- ]free|format as|json only|"
    r"keep it under|max(?:imum)? \d+|deadline|requirement|constraint|"
    r"recovery code|secret|password|pin\b|code is)\b",
    flags=re.I,
)
_PATH_OR_ID_RE = re.compile(
    r"(?:\b(?:src|tests|docs|apps|installers)/[A-Za-z0-9_./-]+|"
    r"\b[A-Za-z0-9_-]+\.(?:py|js|ts|json|yml|yaml|toml|md|rs|kt|sh|ps1)\b|"
    r"\bport\s+\d{2,5}\b)",
    flags=re.I,
)


class ContextGuardReport(BaseModel):
    """Telemetry snapshot emitted when evaluating hierarchical context compression."""

    triggered: bool = False
    original_turns: int = 0
    kept_working_turns: int = 0
    evicted_turns: int = 0
    anchors_extracted: list[str] = Field(default_factory=list)
    archived_optically: bool = False
    estimated_tokens_before: int = 0
    estimated_tokens_after: int = 0


def _msg_text(msg: dict[str, Any]) -> str:
    content = msg.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [
            str(it.get("text") or "")
            for it in content
            if isinstance(it, dict) and it.get("type") == "text"
        ]
        return " ".join(p.strip() for p in parts if p.strip())
    return str(content or "").strip()


def estimate_messages_tokens(messages: list[dict[str, Any]]) -> int:
    """Fast character-based token estimate (~3.8 chars/tok + per-turn framing overhead)."""
    chars = sum(len(_msg_text(m)) for m in messages)
    return int(math.ceil(chars / 3.8)) + (len(messages) * 6)


def extract_anchor_facts(
    messages: list[dict[str, Any]],
    *,
    max_anchors: int = 8,
    max_chars: int = 600,
) -> list[str]:
    """Extract persistent constraints, goals, paths & identifiers from earlier user turns."""
    seen: set[str] = set()
    anchors: list[str] = []
    used = 0
    for msg in messages:
        if msg.get("role") != "user":
            continue
        txt = _msg_text(msg)
        if not txt:
            continue
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", txt) if s.strip()]
        for sent in sentences:
            if not (_CONSTRAINT_RE.search(sent) or _PATH_OR_ID_RE.search(sent)):
                continue
            compact = re.sub(r"\s+", " ", sent).strip()
            if len(compact) > 220:
                compact = compact[:220].rsplit(" ", 1)[0].rstrip(",;:") + "…"
            key = compact.lower()
            if key in seen or len(compact) < 8:
                continue
            if used + len(compact) + 2 > max_chars or len(anchors) >= max_anchors:
                return anchors
            seen.add(key)
            anchors.append(compact)
            used += len(compact) + 2
    return anchors


def compress_episode_summary(old_turns: list[dict[str, Any]], *, max_chars: int = 700) -> str:
    """Produce compact 1-line chronological bullets summarizing evicted middle turns."""
    bullets: list[str] = []
    used = 0
    for msg in old_turns:
        role = str(msg.get("role") or "").lower()
        if role not in {"user", "assistant"}:
            continue
        txt = re.sub(r"\s+", " ", _msg_text(msg))
        if not txt:
            continue
        prefix = "U: " if role == "user" else "A: "
        line = f"- {prefix}{txt[:105]}{'…' if len(txt) > 105 else ''}"
        if used + len(line) + 1 > max_chars:
            break
        bullets.append(line)
        used += len(line) + 1
    return "\n".join(bullets)


def _prepend_to_last_user(messages: list[dict[str, Any]], block: str) -> list[dict[str, Any]]:
    updated = list(messages)
    for i in range(len(updated) - 1, -1, -1):
        if updated[i].get("role") == "user":
            orig = updated[i].get("content")
            if isinstance(orig, list):
                new_parts = list(orig)
                for j, item in enumerate(new_parts):
                    if isinstance(item, dict) and item.get("type") == "text":
                        txt = str(item.get("text") or "")
                        new_parts[j] = {**item, "text": f"{block}\n\n{txt}"}
                        break
                else:
                    new_parts.insert(0, {"type": "text", "text": block})
                updated[i] = {**updated[i], "content": new_parts}
            else:
                updated[i] = {**updated[i], "content": f"{block}\n\n{orig or ''}"}
            break
    return updated


def _compress_single_user_text(
    text: str,
    *,
    allowed_chars: int,
    extra_anchors: list[str] | None = None,
) -> tuple[str, list[str]]:
    """Compress an oversized single user message via BM25 while keeping the question verbatim."""
    raw = str(text or "").strip()
    if len(raw) <= allowed_chars:
        return raw, []

    paras = [p.strip() for p in re.split(r"\n{2,}", raw) if p.strip()]
    tail_q = ""
    head_q = ""
    if len(paras) >= 2:
        last_p = paras[-1]
        if len(last_p) <= min(450, max(120, allowed_chars // 3)):
            tail_q = last_p
            body_paras = paras[:-1]
        else:
            body_paras = paras
        if (
            len(body_paras) >= 2
            and len(body_paras[0]) <= 300
            and body_paras[0].endswith(("?", ":"))
        ):
            head_q = body_paras[0]
            body_paras = body_paras[1:]
        body = "\n\n".join(body_paras)
    else:
        tail_len = min(300, max(100, allowed_chars // 4))
        tail_q = raw[-tail_len:].strip()
        body = raw[:-tail_len].strip()

    if not tail_q:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", raw) if s.strip()]
        tail_q = sentences[-1][:350] if sentences else ""
        body = raw

    query_hint = " ".join(p for p in (head_q, tail_q) if p).strip() or raw[:200]
    found_anchors = extract_anchor_facts(
        [{"role": "user", "content": body}],
        max_anchors=6,
        max_chars=360,
    )
    existing_low = {a.lower() for a in (extra_anchors or [])}
    new_anchors = [a for a in found_anchors if a.lower() not in existing_low]

    overhead = len(head_q) + len(tail_q) + 80
    excerpt_budget = max(240, allowed_chars - overhead)
    excerpt = bm25_extract_sentences(
        query_hint,
        body,
        max_sentences=12,
        neighbor_window=1,
        max_chars=excerpt_budget,
    )
    parts: list[str] = []
    if head_q:
        parts.append(head_q)
    parts.append("[DOCUMENT EXCERPT — COMPRESSED TO FIT CONTEXT WINDOW]\n" + excerpt.strip())
    if tail_q:
        parts.append(tail_q)
    compressed = "\n\n".join(parts)
    if len(compressed) > allowed_chars:
        keep_tail = tail_q[: min(len(tail_q), max(80, allowed_chars // 3))]
        trim_excerpt = max(120, allowed_chars - len(keep_tail) - 70)
        compressed = (
            "[DOCUMENT EXCERPT — COMPRESSED TO FIT CONTEXT WINDOW]\n"
            + excerpt.strip()[:trim_excerpt]
            + ("\n\n" + keep_tail if keep_tail else "")
        )
    return compressed, new_anchors


def _set_last_user_text(messages: list[dict[str, Any]], new_text: str) -> list[dict[str, Any]]:
    updated = list(messages)
    for i in range(len(updated) - 1, -1, -1):
        if updated[i].get("role") == "user":
            orig = updated[i].get("content")
            if isinstance(orig, list):
                new_parts = list(orig)
                for j, item in enumerate(new_parts):
                    if isinstance(item, dict) and item.get("type") == "text":
                        new_parts[j] = {**item, "text": new_text}
                        break
                else:
                    new_parts.insert(0, {"type": "text", "text": new_text})
                updated[i] = {**updated[i], "content": new_parts}
            else:
                updated[i] = {**updated[i], "content": new_text}
            break
    return updated


def apply_hierarchical_context_guard(
    messages: list[dict[str, Any]],
    *,
    max_ctx_tokens: int = 4096,
    working_turns: int = 6,
    reserve_reply_tokens: int = 512,
    optical_archive_fn: Callable[[list[dict[str, Any]]], Any] | None = None,
    trigger_ratio: float = 0.72,
) -> tuple[list[dict[str, Any]], ContextGuardReport]:
    """Compress evicted turns or oversized docs while preserving `system` for KV cache reuse."""
    est_before = estimate_messages_tokens(messages)
    budget = max(512, max_ctx_tokens - reserve_reply_tokens)
    threshold = int(budget * trigger_ratio)

    if est_before < threshold:
        return messages, ContextGuardReport(
            triggered=False,
            original_turns=len(messages),
            kept_working_turns=len(messages),
            estimated_tokens_before=est_before,
            estimated_tokens_after=est_before,
        )

    # Keep leading system prompt verbatim so llama-server's KV prefix cache remains valid.
    system_msgs: list[dict[str, Any]] = []
    conv_msgs = list(messages)
    if conv_msgs and conv_msgs[0].get("role") == "system":
        system_msgs = [conv_msgs[0]]
        conv_msgs = conv_msgs[1:]

    if not conv_msgs:
        return messages, ContextGuardReport(
            triggered=False,
            original_turns=len(messages),
            kept_working_turns=len(messages),
            estimated_tokens_before=est_before,
            estimated_tokens_after=est_before,
        )

    # Try progressively tighter working windows (always keeping at least the latest turn).
    candidates: list[int] = []
    for k in (working_turns, 4, 2, 1):
        clamped = max(1, min(len(conv_msgs), k))
        if clamped not in candidates:
            candidates.append(clamped)

    best_msgs: list[dict[str, Any]] = messages
    best_working: list[dict[str, Any]] = conv_msgs
    best_evicted: list[dict[str, Any]] = []
    best_anchors: list[str] = []
    best_est = est_before
    archived = False
    did_archive = False

    def _extract_evicted_bm25(
        evicted_turns: list[dict[str, Any]],
        working_turns_list: list[dict[str, Any]],
        existing_anchors: list[str],
        *,
        max_chars: int = 360,
    ) -> str:
        """Recover query-relevant sentences from evicted turns that lack constraint keywords."""
        query = ""
        for msg in reversed(working_turns_list):
            if msg.get("role") == "user":
                query = _msg_text(msg)
                break
        if not query or not evicted_turns:
            return ""
        pool_parts: list[str] = []
        for msg in evicted_turns:
            role = str(msg.get("role") or "").lower()
            if role not in {"user", "assistant"}:
                continue
            txt = _msg_text(msg)
            if txt:
                pool_parts.append(txt)
        if not pool_parts:
            return ""
        picked = bm25_extract_sentences(
            query,
            "\n".join(pool_parts),
            max_sentences=4,
            neighbor_window=0,
            max_chars=max_chars,
        ).strip()
        if not picked:
            return ""
        anchor_low = " ".join(a.lower() for a in existing_anchors)
        kept: list[str] = []
        for sent in re.split(r"(?<=[.!?])\s+|\n+", picked):
            s = sent.strip()
            if not s or len(s) < 8:
                continue
            if s.lower() in anchor_low:
                continue
            kept.append(s)
        return " ".join(kept)[:max_chars].strip()

    def _build_anchor_block(
        anchors: list[str],
        summary: str,
        is_archived: bool,
        recalled_details: str = "",
    ) -> str:
        sections = ["[CONTEXT ANCHORS & EARLIER SUMMARY]"]
        if anchors:
            sections.append("Pinned constraints & facts:\n" + "\n".join(f"- {a}" for a in anchors))
        if recalled_details:
            sections.append("Relevant earlier details:\n" + recalled_details)
        if summary:
            sections.append("Earlier turns:\n" + summary)
        if is_archived:
            sections.append(
                "(Full evicted turns archived optically — recall if exact quote needed.)"
            )
        return "\n".join(sections)

    for keep_n in candidates:
        if len(conv_msgs) <= keep_n:
            evicted: list[dict[str, Any]] = []
            working = list(conv_msgs)
        else:
            evicted = conv_msgs[:-keep_n]
            working = list(conv_msgs[-keep_n:])

        if evicted:
            anchors = extract_anchor_facts(evicted)
            recalled_details = _extract_evicted_bm25(evicted, working, anchors)
            summary_cap = 700 if keep_n >= 4 else (420 if keep_n >= 2 else 280)
            summary = compress_episode_summary(evicted, max_chars=summary_cap)
            if optical_archive_fn is not None and not did_archive:
                did_archive = True
                try:
                    optical_archive_fn(evicted)
                    archived = True
                except Exception:
                    archived = False
            anchor_block = _build_anchor_block(anchors, summary, archived, recalled_details)
            guarded_working = _prepend_to_last_user(working, anchor_block)
        else:
            anchors = []
            guarded_working = working

        cand_msgs = [*system_msgs, *guarded_working]
        cand_est = estimate_messages_tokens(cand_msgs)
        best_msgs = cand_msgs
        best_working = working
        best_evicted = evicted
        best_anchors = anchors
        best_est = cand_est
        if cand_est <= budget and (evicted or cand_est < est_before):
            break

    # Hard ceiling: if even [system, latest_user (+ anchors)] exceeds budget, BM25-excerpt it.
    if best_est > budget and best_working:
        last_user_idx = next(
            (
                i
                for i in range(len(best_working) - 1, -1, -1)
                if best_working[i].get("role") == "user"
            ),
            None,
        )
        if last_user_idx is not None:
            raw_last = _msg_text(best_working[last_user_idx])
            anchor_prefix = ""
            user_body = raw_last
            if best_evicted:
                summary_small = compress_episode_summary(best_evicted, max_chars=240)
                anchor_prefix = _build_anchor_block(best_anchors, summary_small, archived)
                if raw_last.startswith("[CONTEXT ANCHORS & EARLIER SUMMARY]"):
                    parts = raw_last.split("\n\n", 1)
                    if len(parts) == 2:
                        user_body = parts[1]

            non_user_msgs = [
                *system_msgs,
                *[m for idx, m in enumerate(best_working) if idx != last_user_idx],
            ]
            fixed_tok = estimate_messages_tokens(non_user_msgs) + 12
            if anchor_prefix:
                fixed_tok += int(math.ceil(len(anchor_prefix) / 3.8)) + 4
            avail_tok = max(128, budget - fixed_tok)
            allowed_chars = max(360, int(avail_tok * 3.5))

            comp_body, doc_anchors = _compress_single_user_text(
                user_body,
                allowed_chars=allowed_chars,
                extra_anchors=best_anchors,
            )
            if doc_anchors:
                best_anchors = [*best_anchors, *doc_anchors]
                if best_evicted:
                    summary_small = compress_episode_summary(best_evicted, max_chars=200)
                    anchor_prefix = _build_anchor_block(best_anchors, summary_small, archived)
                else:
                    anchor_prefix = (
                        "[CONTEXT ANCHORS & EARLIER SUMMARY]\n"
                        "Pinned constraints & facts:\n"
                        + "\n".join(f"- {a}" for a in doc_anchors)
                    )
                anchor_tok = int(math.ceil(len(anchor_prefix) / 3.8)) + 4
                re_avail_tok = max(
                    128, budget - estimate_messages_tokens(non_user_msgs) - anchor_tok - 12
                )
                re_allowed = max(300, int(re_avail_tok * 3.5))
                if len(comp_body) > re_allowed:
                    comp_body, _ = _compress_single_user_text(
                        user_body,
                        allowed_chars=re_allowed,
                        extra_anchors=best_anchors,
                    )

            final_user = f"{anchor_prefix}\n\n{comp_body}" if anchor_prefix else comp_body
            best_working = _set_last_user_text(best_working, final_user)
            best_msgs = [*system_msgs, *best_working]
            best_est = estimate_messages_tokens(best_msgs)

            if best_est > budget and anchor_prefix and best_evicted:
                minimal_anchor = _build_anchor_block(best_anchors[:6], "", archived)
                final_user = f"{minimal_anchor}\n\n{comp_body}"
                best_working = _set_last_user_text(best_working, final_user)
                best_msgs = [*system_msgs, *best_working]
                best_est = estimate_messages_tokens(best_msgs)

    triggered = bool(best_evicted) or best_est < est_before
    return best_msgs, ContextGuardReport(
        triggered=triggered,
        original_turns=len(messages),
        kept_working_turns=len(best_working),
        evicted_turns=len(best_evicted),
        anchors_extracted=best_anchors,
        archived_optically=archived,
        estimated_tokens_before=est_before,
        estimated_tokens_after=best_est,
    )
