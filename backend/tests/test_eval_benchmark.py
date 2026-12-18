from __future__ import annotations

from pathlib import Path

from app.config import PROJECT_ROOT
from app.ingestion.indexer import index_application_vault
from app.memory.bug_memory import match_known_bug, save_bug_fix
from app.models import BugMemoryCreate, VaultCreateRequest
from app.privacy.redactor import redact_sensitive_text
from app.vault.manager import VaultManager


def test_retrieval_known_bug_and_redaction_benchmark(tmp_path: Path) -> None:
    """
    Evaluation benchmark over `sample_legacy_app` measuring:
      1) Code/Doc Retrieval Hit@3
      2) Known-Bug Recall@1 & False-Positive Rate
      3) Banking PII/Secret Redaction Recall
    """
    mgr = VaultManager(vaults_root=tmp_path / "vaults")
    sample_root = PROJECT_ROOT / "sample_legacy_app"
    mgr.create_vault(
        VaultCreateRequest(
            app_id="bench-app",
            name="Benchmark Settlement",
            source_path=str(sample_root / "src"),
            docs_path=str(sample_root / "docs"),
            strict_local_only=True,
        )
    )
    index_application_vault(mgr, "bench-app")
    store = mgr.get_store("bench-app")

    # 1. Retrieval Hit@3 benchmark
    retrieval_cases = [
        ("ArithmeticException splitProcessingFee BigDecimal divide", "FeeCalculator.java"),
        ("ORA-00942 T_SETTLEMENT_LEDGER LedgerRepository", "LedgerRepository.java"),
        ("NullPointerException currencyCode ISO-8583", "SettlementBatchService.java"),
    ]
    for query, expected_substr in retrieval_cases:
        hits = store.hybrid_search_chunks(query, top_k=3)
        assert any(expected_substr in h.file_path for h in hits), f"Missed {expected_substr} for '{query}'"

    # 2. Known-Bug Recall@1 & zero false positives
    save_bug_fix(
        store,
        BugMemoryCreate(
            title="BigDecimal divide without RoundingMode",
            error_signature="java.lang.ArithmeticException: Non-terminating decimal expansion",
            stack_trace="at com.bank.payments.service.FeeCalculator.splitProcessingFee(FeeCalculator.java:21)",
            root_cause="Missing RoundingMode.HALF_UP",
            fix_summary="Use divide(BigDecimal.valueOf(splitLegs), 2, RoundingMode.HALF_UP)",
        ),
    )
    assert match_known_bug(
        store,
        "2026-12-18 ERROR [exec-9] java.lang.ArithmeticException: Non-terminating decimal expansion\n"
        "\tat com.bank.payments.service.FeeCalculator.splitProcessingFee(FeeCalculator.java:44)",
    ).matched is True
    assert match_known_bug(
        store,
        "java.sql.SQLException: ORA-00942: table or view does not exist at LedgerRepository.findSettlementStatus(LedgerRepository.java:20)",
    ).matched is False

    # 3. Redaction recall benchmark
    sensitive_samples = [
        ("alice@bank.com", "EMAIL_ADDRESS"),
        ("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.xyz123456", "JWT_TOKEN"),
        ("jdbc:oracle:thin:appuser:BankPass99@10.20.30.40:1521/ORCL", "JDBC_CREDENTIALS"),
        ("account_number=ACC88776655", "BANK_ACCOUNT_KEYWORD"),
    ]
    for raw_txt, expected_cat in sensitive_samples:
        rep = redact_sensitive_text(raw_txt, enabled=True)
        assert rep.total_redactions >= 1
        assert any(f.category == expected_cat for f in rep.findings)
