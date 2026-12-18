from __future__ import annotations

import re
from typing import List, Set, Tuple

from app.llm.embeddings import cosine_similarity, embed_text_sync
from app.models import BugMatchResult, BugMemoryCreate, BugMemoryItem
from app.vault.store import AppVaultStore

_TIMESTAMP_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b"
)
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_HEX_RE = re.compile(r"@[0-9a-fA-F]{4,}\b|0x[0-9a-fA-F]+")
_LINE_NUM_RE = re.compile(r"\(([^():]+\.[a-zA-Z]+):\d+\)")
_THREAD_RE = re.compile(r"\[[^\]]*(?:exec|worker|pool|thread|http-nio)[^\]]*\]", re.IGNORECASE)
_NUM_RE = re.compile(r"\b\d{4,}\b")

_EXCEPTION_RE = re.compile(
    r"\b(?:[a-zA-Z_][\w$]*\.)*(?:[A-Z][\w$]*(?:Exception|Error|Fault|Timeout|Violation))\b|\b(?:ORA|SQLSTATE|HTTP)[-:\s]?\d{3,5}\b"
)
_JAVA_FRAME_RE = re.compile(r"at\s+([a-zA-Z_][\w$.]+\.[a-zA-Z_][\w$<>]*)\(([^)]+)\)")


def extract_error_signals(text: str) -> Tuple[List[str], List[str]]:
    """Extract exception names / error codes and stack trace frames from raw error text."""
    exceptions: List[str] = []
    for m in _EXCEPTION_RE.finditer(text):
        val = m.group(0).strip()
        if val not in exceptions:
            exceptions.append(val)
        if len(exceptions) >= 12:
            break

    frames: List[str] = []
    for m in _JAVA_FRAME_RE.finditer(text):
        method_fqn = m.group(1)
        loc = m.group(2)
        frame = f"{method_fqn}({loc})"
        if frame not in frames:
            frames.append(frame)
        if len(frames) >= 15:
            break

    return exceptions, frames


def normalize_error_signature(text: str) -> str:
    """
    Canonicalize an error message / stack trace by removing volatile timestamps,
    UUIDs, thread names, object hashes, and exact line numbers so recurring bugs
    match deterministically.
    """
    if not text:
        return ""
    cleaned = _TIMESTAMP_RE.sub(" ", text)
    cleaned = _UUID_RE.sub("<UUID>", cleaned)
    cleaned = _HEX_RE.sub("@<HEX>", cleaned)
    cleaned = _THREAD_RE.sub("[<THREAD>]", cleaned)
    cleaned = _LINE_NUM_RE.sub(r"(\1:<LINE>)", cleaned)
    cleaned = _NUM_RE.sub("<NUM>", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()

    exceptions, frames = extract_error_signals(text)
    if exceptions or frames:
        app_frames = [
            f.split("(")[0].lower()
            for f in frames
            if not f.startswith(("java.", "javax.", "jakarta.", "sun.", "jdk.", "org.apache.catalina"))
        ][:5]
        exc_part = "|".join(e.lower() for e in exceptions[:4])
        frame_part = "|".join(app_frames)
        if exc_part or frame_part:
            return f"sig::{exc_part}::{frame_part}::{cleaned[:240]}"
    return cleaned[:320]


def _token_set(text: str) -> Set[str]:
    return {t.lower() for t in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}|\b(?:ORA|SQLSTATE)-\d+\b", text)}


def save_bug_fix(store: AppVaultStore, payload: BugMemoryCreate) -> BugMemoryItem:
    sig_source = payload.error_signature or payload.stack_trace or payload.title
    norm_sig = normalize_error_signature(sig_source)
    item = store.insert_bug_memory(payload, norm_sig)
    store.append_audit(
        "bug_memory_saved",
        {"bug_id": item.id, "title": item.title, "verified": item.verified},
    )
    return item


def match_known_bug(
    store: AppVaultStore,
    error_text: str,
    semantic_threshold: float = 0.72,
) -> BugMatchResult:
    """
    Two-stage lookup against the current app's isolated Bug Fix Memory:
      1) Exact normalized signature or identical exception+frame fingerprint.
      2) Semantic vector + lexical token similarity.
    """
    entries = store.load_bug_memory_vectors()
    if not entries or not error_text.strip():
        return BugMatchResult(matched=False)

    q_norm = normalize_error_signature(error_text)
    q_excs, q_frames = extract_error_signals(error_text)
    q_exc_set = {e.lower().split(".")[-1] for e in q_excs}
    q_frame_methods = {f.split("(")[0].lower() for f in q_frames if not f.startswith(("java.", "sun.", "org.springframework."))}
    q_tokens = _token_set(error_text)

    # Stage 1: Deterministic signature match
    for bug, _ in entries:
        if bug.normalized_signature == q_norm and q_norm:
            store.increment_bug_hit(bug.id)
            updated = store.get_bug_memory(bug.id) or bug
            store.append_audit(
                "bug_memory_hit",
                {"bug_id": bug.id, "match_type": "exact_signature", "confidence": 0.99},
            )
            return BugMatchResult(
                matched=True,
                match_type="exact_signature",
                confidence=0.99,
                bug=updated,
            )

        b_excs, b_frames = extract_error_signals(f"{bug.error_signature}\n{bug.stack_trace}")
        b_exc_set = {e.lower().split(".")[-1] for e in b_excs}
        b_frame_methods = {f.split("(")[0].lower() for f in b_frames if not f.startswith(("java.", "sun.", "org.springframework."))}

        if q_exc_set and b_exc_set and q_exc_set == b_exc_set and q_frame_methods and b_frame_methods:
            overlap = len(q_frame_methods & b_frame_methods) / max(1, len(q_frame_methods | b_frame_methods))
            if overlap >= 0.5:
                conf = round(min(0.97, 0.86 + 0.11 * overlap), 4)
                store.increment_bug_hit(bug.id)
                updated = store.get_bug_memory(bug.id) or bug
                store.append_audit(
                    "bug_memory_hit",
                    {"bug_id": bug.id, "match_type": "normalized_trace", "confidence": conf},
                )
                return BugMatchResult(
                    matched=True,
                    match_type="normalized_trace",
                    confidence=conf,
                    bug=updated,
                )

    # Stage 2: Semantic + lexical similarity
    q_vec = embed_text_sync(error_text, strict_local_only=store.strict_local_only)
    best_score = 0.0
    best_bug: BugMemoryItem = entries[0][0]

    for bug, b_vec in entries:
        vec_sim = max(0.0, cosine_similarity(q_vec, b_vec))
        b_tokens = _token_set(f"{bug.title} {bug.error_signature} {bug.stack_trace} {bug.root_cause}")
        jaccard = (len(q_tokens & b_tokens) / max(1, len(q_tokens | b_tokens))) if q_tokens and b_tokens else 0.0

        b_excs, _ = extract_error_signals(f"{bug.error_signature}\n{bug.stack_trace}")
        b_exc_set = {e.lower().split(".")[-1] for e in b_excs}
        exc_bonus = 0.12 if (q_exc_set and b_exc_set and (q_exc_set & b_exc_set)) else 0.0

        score = min(0.96, 0.65 * vec_sim + 0.35 * jaccard + exc_bonus)
        if score > best_score:
            best_score = score
            best_bug = bug

    if best_score >= semantic_threshold:
        conf = round(float(best_score), 4)
        store.increment_bug_hit(best_bug.id)
        updated = store.get_bug_memory(best_bug.id) or best_bug
        store.append_audit(
            "bug_memory_hit",
            {"bug_id": best_bug.id, "match_type": "semantic", "confidence": conf},
        )
        return BugMatchResult(
            matched=True,
            match_type="semantic",
            confidence=conf,
            bug=updated,
        )

    return BugMatchResult(matched=False, match_type="none", confidence=round(float(best_score), 4))
