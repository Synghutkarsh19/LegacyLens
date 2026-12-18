from __future__ import annotations

from pathlib import Path

from app.ingestion.indexer import index_application_vault
from app.ingestion.java_parser import parse_java_source
from app.models import VaultCreateRequest
from app.vault.manager import VaultManager


SAMPLE_JAVA = """package com.bank.core;

import org.springframework.stereotype.Service;

@Service
public class LedgerPostingService {
    private final int maxRetries = 3;

    public LedgerPostingService() {}

    public void postEntry(String accountId, long amountCents) {
        if (accountId == null) {
            throw new IllegalArgumentException("accountId required");
        }
        if (amountCents <= 0) {
            throw new IllegalStateException("NEGATIVE_AMOUNT");
        }
    }
}
"""


def test_java_ast_parser_extracts_class_and_methods() -> None:
    chunks = parse_java_source(SAMPLE_JAVA, "src/LedgerPostingService.java")
    symbols = [c["symbol_name"] for c in chunks]
    assert "com.bank.core.LedgerPostingService" in symbols
    assert "com.bank.core.LedgerPostingService.postEntry" in symbols

    post_chunk = next(c for c in chunks if c["symbol_name"].endswith(".postEntry"))
    assert "NEGATIVE_AMOUNT" in post_chunk["content"]
    assert post_chunk["start_line"] <= post_chunk["end_line"]


def test_incremental_indexing_skips_unchanged_files(tmp_path: Path) -> None:
    src_dir = tmp_path / "repo"
    src_dir.mkdir()
    (src_dir / "LedgerPostingService.java").write_text(SAMPLE_JAVA, encoding="utf-8")
    (src_dir / "RUNBOOK.md").write_text("# Runbook\n## NEGATIVE_AMOUNT\nCheck upstream batch parser.\n", encoding="utf-8")

    mgr = VaultManager(vaults_root=tmp_path / "vaults")
    mgr.create_vault(VaultCreateRequest(app_id="ledger", name="Ledger", source_path=str(src_dir)))

    first = index_application_vault(mgr, "ledger")
    assert first.files_indexed == 2
    assert first.files_skipped_unchanged == 0
    assert first.chunks_created >= 3

    second = index_application_vault(mgr, "ledger")
    assert second.files_indexed == 0
    assert second.files_skipped_unchanged == 2
