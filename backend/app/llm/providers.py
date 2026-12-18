from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.config import settings
from app.models import CodeCitation, DiagnosisProposal


def _extract_json_block(text: str) -> Optional[Dict[str, Any]]:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", cleaned)
    if fence:
        cleaned = fence.group(1)
    else:
        brace = re.search(r"(\{[\s\S]*\})", cleaned)
        if brace:
            cleaned = brace.group(1)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _build_grounded_prompt(
    app_name: str,
    redacted_error: str,
    citations: List[CodeCitation],
) -> Tuple[str, str]:
    system_prompt = (
        "You are LegacyLens AI, a senior staff engineer diagnosing a production bug in a single isolated "
        f"application named '{app_name}'.\n"
        "STRICT GROUNDING RULES:\n"
        "1. Base your diagnosis ONLY on the provided error log and the retrieved source/documentation snippets.\n"
        "2. Cite exact file paths, class/method names, and line ranges from the snippets.\n"
        "3. Never invent classes, config keys, or fixes not supported by the retrieved context; if context is "
        "insufficient, explain what is missing in `uncertainty_notes`.\n"
        "4. Respond with a valid JSON object matching keys:\n"
        '   {"root_cause": str, "explanation": str, "suggested_fix": str, '
        '"proposed_diff": str, "verification_steps": [str], "confidence": float, "uncertainty_notes": str}'
    )

    context_blocks: List[str] = []
    for idx, c in enumerate(citations, start=1):
        context_blocks.append(
            f"[{idx}] File: {c.file_path} (lines {c.start_line}-{c.end_line}, "
            f"{c.symbol_type}: {c.symbol_name}, score={c.score})\n"
            f"```\n{c.snippet}\n```"
        )
    joined_ctx = "\n\n".join(context_blocks) if context_blocks else "(No matching code or doc chunks indexed yet.)"

    user_prompt = (
        f"### Redacted Error / Symptom\n```\n{redacted_error}\n```\n\n"
        f"### Retrieved Application Code & Documentation ({len(citations)} snippets)\n{joined_ctx}\n\n"
        "Return ONLY the JSON diagnosis object."
    )
    return system_prompt, user_prompt


def _local_grounded_fallback(
    citations: List[CodeCitation],
    redacted_error: str,
    reason: str,
) -> DiagnosisProposal:
    """
    Deterministic, zero-hallucination fallback when no LLM server/API key is active
    or when running in `mock` mode. Summarizes retrieved code/doc matches clearly.
    """
    if not citations:
        return DiagnosisProposal(
            root_cause="No matching historical bug or indexed code/documentation snippets found.",
            explanation=(
                "The application vault currently has no indexed symbols matching this error, "
                "and no external/local LLM returned a synthesis."
            ),
            suggested_fix=(
                "Index the application's source code and documentation folder first, then re-run triage."
            ),
            proposed_diff="",
            verification_steps=[
                "Index the target application repository and docs in the Knowledge panel.",
                "Verify Ollama is running locally or configure an enterprise API key in Privacy & AI Settings.",
            ],
            confidence=0.15,
            uncertainty_notes=reason,
            provider_used="grounded_fallback",
            model_used="none",
        )

    top = citations[0]
    related_locs = ", ".join(
        f"{c.file_path}:{c.start_line}-{c.end_line} ({c.symbol_name})"
        for c in citations[:3]
    )
    doc_hits = [c for c in citations if c.symbol_type in ("documentation", "pdf_doc", "config")]
    doc_note = ""
    doc_fix_hint = ""
    if doc_hits:
        dh = doc_hits[0]
        doc_note = (
            f" Related documentation/config found in {dh.file_path} (lines {dh.start_line}-{dh.end_line})."
        )
        # Extract any "Recommended Fix" line from runbook docs when offline
        for line in dh.snippet.splitlines():
            if "recommended fix" in line.lower() or "fix:" in line.lower():
                doc_fix_hint = f" Runbook guidance ({dh.file_path}): {line.strip()}"
                break

    return DiagnosisProposal(
        root_cause=f"Potential fault localized around {top.symbol_name} in {top.file_path} (lines {top.start_line}-{top.end_line}).",
        explanation=(
            f"Matched {len(citations)} relevant code/documentation sections for the error. "
            f"Top candidate locations: {related_locs}.{doc_note}"
        ),
        suggested_fix=(
            f"Inspect `{top.file_path}` around lines {top.start_line}-{top.end_line} (`{top.symbol_name}`) "
            f"against the failing stack trace/symptom.{doc_fix_hint}"
        ),
        proposed_diff="",
        verification_steps=[
            f"Inspect {top.file_path} lines {top.start_line}-{top.end_line}.",
            "Reproduce with a unit/integration test covering the failing input.",
            "Once resolved, save the verified fix to Bug Fix Memory for instant future matching.",
        ],
        confidence=min(0.65, round(0.35 + 0.35 * top.score, 2)),
        uncertainty_notes=reason,
        provider_used="grounded_fallback",
        model_used="none",
    )


def _parse_llm_proposal(raw_text: str, provider: str, model: str, citations: List[CodeCitation], redacted_error: str) -> DiagnosisProposal:
    parsed = _extract_json_block(raw_text)
    if not parsed:
        return DiagnosisProposal(
            root_cause="AI analysis completed (unstructured response).",
            explanation=raw_text[:2500],
            suggested_fix="Review the explanation and cited code locations below.",
            proposed_diff="",
            verification_steps=[],
            confidence=0.55,
            uncertainty_notes="Model did not return strict JSON; raw analysis preserved.",
            provider_used=provider,
            model_used=model,
        )

    steps = parsed.get("verification_steps") or []
    if isinstance(steps, str):
        steps = [steps]

    try:
        conf = float(parsed.get("confidence", 0.6))
    except (TypeError, ValueError):
        conf = 0.6
    conf = max(0.0, min(1.0, conf))

    return DiagnosisProposal(
        root_cause=str(parsed.get("root_cause") or "See explanation"),
        explanation=str(parsed.get("explanation") or ""),
        suggested_fix=str(parsed.get("suggested_fix") or ""),
        proposed_diff=str(parsed.get("proposed_diff") or ""),
        verification_steps=[str(s) for s in steps],
        confidence=conf,
        uncertainty_notes=str(parsed.get("uncertainty_notes") or ""),
        provider_used=provider,
        model_used=model,
    )


def generate_grounded_diagnosis(
    app_name: str,
    redacted_error: str,
    citations: List[CodeCitation],
    provider: Optional[str] = None,
    model: Optional[str] = None,
    strict_local_only: bool = False,
) -> DiagnosisProposal:
    eff_provider = (provider or settings.llm_provider or "ollama").lower()
    eff_model = model or settings.llm_model
    eff_strict = strict_local_only or settings.strict_local_only

    if eff_provider == "mock":
        return _local_grounded_fallback(
            citations,
            redacted_error,
            reason="Running in offline mock/grounded-retrieval mode.",
        )

    if eff_strict and eff_provider in ("gemini", "openai", "anthropic"):
        return _local_grounded_fallback(
            citations,
            redacted_error,
            reason=(
                f"Blocked outbound call to '{eff_provider}' because Strict Local-Only mode is enabled "
                "for this application vault. Switch provider to 'ollama' for local inference."
            ),
        )

    system_prompt, user_prompt = _build_grounded_prompt(app_name, redacted_error, citations)

    if eff_provider == "ollama":
        try:
            resp = httpx.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                json={
                    "model": eff_model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "stream": False,
                    "options": {"temperature": 0.1},
                },
                timeout=60.0,
            )
            resp.raise_for_status()
            txt = resp.json().get("message", {}).get("content", "")
            if txt.strip():
                return _parse_llm_proposal(txt, "ollama", eff_model, citations, redacted_error)
        except Exception as exc:
            return _local_grounded_fallback(
                citations,
                redacted_error,
                reason=(
                    f"Local Ollama ({settings.ollama_base_url}) is not running ({exc}). "
                    "Showing offline code/doc retrieval results instead. "
                    "To enable AI patch synthesis: start Ollama (`ollama serve` & `ollama pull qwen2.5-coder:7b`), "
                    "or add a Gemini/OpenAI/Anthropic API key in .env."
                ),
            )

    if eff_provider == "gemini":
        if not settings.gemini_api_key:
            return _local_grounded_fallback(
                citations, redacted_error, reason="GEMINI_API_KEY is not configured."
            )
        gem_model = eff_model if "gemini" in eff_model else "gemini-2.0-flash"
        try:
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{gem_model}:generateContent",
                params={"key": settings.gemini_api_key},
                json={
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"parts": [{"text": user_prompt}]}],
                    "generationConfig": {"temperature": 0.1},
                },
                timeout=60.0,
            )
            resp.raise_for_status()
            cands = resp.json().get("candidates", [])
            if cands:
                parts = cands[0].get("content", {}).get("parts", [])
                txt = "\n".join(p.get("text", "") for p in parts)
                if txt.strip():
                    return _parse_llm_proposal(txt, "gemini", gem_model, citations, redacted_error)
        except Exception as exc:
            return _local_grounded_fallback(
                citations, redacted_error, reason=f"Gemini API request failed: {exc}"
            )

    if eff_provider == "openai":
        if not settings.openai_api_key:
            return _local_grounded_fallback(
                citations, redacted_error, reason="OPENAI_API_KEY is not configured."
            )
        oa_model = eff_model if "gpt" in eff_model or eff_model.startswith("o") else "gpt-4o-mini"
        try:
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={
                    "model": oa_model,
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=60.0,
            )
            resp.raise_for_status()
            txt = resp.json()["choices"][0]["message"]["content"]
            if txt.strip():
                return _parse_llm_proposal(txt, "openai", oa_model, citations, redacted_error)
        except Exception as exc:
            return _local_grounded_fallback(
                citations, redacted_error, reason=f"OpenAI API request failed: {exc}"
            )

    if eff_provider == "anthropic":
        if not settings.anthropic_api_key:
            return _local_grounded_fallback(
                citations, redacted_error, reason="ANTHROPIC_API_KEY is not configured."
            )
        cl_model = eff_model if "claude" in eff_model else "claude-3-5-sonnet-latest"
        try:
            resp = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": settings.anthropic_api_key,
                    "anthropic-version": "2023-06-01",
                },
                json={
                    "model": cl_model,
                    "max_tokens": 1800,
                    "temperature": 0.1,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_prompt}],
                },
                timeout=60.0,
            )
            resp.raise_for_status()
            blocks = resp.json().get("content", [])
            txt = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")
            if txt.strip():
                return _parse_llm_proposal(txt, "anthropic", cl_model, citations, redacted_error)
        except Exception as exc:
            return _local_grounded_fallback(
                citations, redacted_error, reason=f"Anthropic API request failed: {exc}"
            )

    return _local_grounded_fallback(
        citations, redacted_error, reason=f"Unsupported or inactive provider '{eff_provider}'."
    )
