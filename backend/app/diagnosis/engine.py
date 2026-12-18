from __future__ import annotations

from app.config import settings
from app.input.normalizer import normalize_triage_input
from app.llm.providers import generate_grounded_diagnosis
from app.memory.bug_memory import extract_error_signals, match_known_bug
from app.models import TriageRequest, TriageResponse
from app.privacy.redactor import redact_sensitive_text
from app.vault.manager import VaultManager


def run_triage(vault_manager: VaultManager, app_id: str, req: TriageRequest) -> TriageResponse:
    """
    End-to-end single-application triage pipeline:
      1. Resolve strict isolated App Vault.
      2. Normalize multimodal error input (text / log_file / screenshot / prompt).
      3. Run local PII & secret redactor.
      4. Check Bug Fix Memory first -> instant fix if known bug matches.
      5. Otherwise run hybrid search over app codebase + docs and synthesize grounded fix.
      6. Append audit event inside this vault only.
    """
    manifest = vault_manager.get_manifest(app_id)
    store = vault_manager.get_store(app_id)
    strict_local = bool(manifest.get("strict_local_only", False)) or settings.strict_local_only

    extracted = normalize_triage_input(
        input_mode=req.input_mode,
        content=req.content,
        extra_context=req.extra_context,
        provider=req.llm_provider,
        strict_local_only=strict_local,
    )

    should_redact = req.redact_pii and settings.redaction_enabled
    redaction = redact_sensitive_text(extracted, enabled=should_redact)
    clean_error = redaction.redacted_text

    exceptions, frames = extract_error_signals(clean_error)

    # Stage 1: Check Bug Fix Memory
    bug_match = match_known_bug(store, clean_error)

    # Retrieve relevant code & doc citations in all cases (helpful context even for known bugs)
    search_query = "\n".join(
        part
        for part in [
            " ".join(exceptions[:5]),
            " ".join(f.split("(")[0] for f in frames[:6]),
            clean_error[:2000],
        ]
        if part
    )
    citations = store.hybrid_search_chunks(search_query, top_k=6)

    if bug_match.matched:
        store.append_audit(
            "triage_resolved_from_memory",
            {
                "input_mode": req.input_mode,
                "redactions": redaction.total_redactions,
                "bug_id": bug_match.bug.id if bug_match.bug else None,
                "match_type": bug_match.match_type,
                "confidence": bug_match.confidence,
            },
        )
        return TriageResponse(
            app_id=app_id,
            input_mode=req.input_mode,
            extracted_error_text=extracted,
            redacted_error_text=clean_error,
            redaction_report=redaction,
            detected_exceptions=exceptions,
            detected_frames=frames,
            bug_match=bug_match,
            citations=citations[:3],
            diagnosis=None,
            resolution_source="bug_memory",
        )

    # Stage 2: New bug -> Read app code + docs and generate grounded diagnosis
    diagnosis = generate_grounded_diagnosis(
        app_name=manifest["name"],
        redacted_error=clean_error,
        citations=citations,
        provider=req.llm_provider,
        model=req.llm_model,
        strict_local_only=strict_local,
    )

    store.append_audit(
        "triage_ai_diagnosis",
        {
            "input_mode": req.input_mode,
            "redactions": redaction.total_redactions,
            "citations_count": len(citations),
            "provider_used": diagnosis.provider_used,
            "model_used": diagnosis.model_used,
            "strict_local_only": strict_local,
        },
    )

    return TriageResponse(
        app_id=app_id,
        input_mode=req.input_mode,
        extracted_error_text=extracted,
        redacted_error_text=clean_error,
        redaction_report=redaction,
        detected_exceptions=exceptions,
        detected_frames=frames,
        bug_match=bug_match,
        citations=citations,
        diagnosis=diagnosis,
        resolution_source="ai_diagnosis",
    )
