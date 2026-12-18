from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api import routes
from app.main import app
from app.vault.manager import VaultManager


def test_end_to_end_vault_ingest_diagnose_and_learn_memory(tmp_path: Path, monkeypatch) -> None:
    test_mgr = VaultManager(vaults_root=tmp_path / "vaults")
    monkeypatch.setattr(routes, "vault_manager", test_mgr)

    repo = tmp_path / "legacy_banking_app"
    repo.mkdir()
    (repo / "AccountService.java").write_text(
        "package com.bank.accounts;\npublic class AccountService {\n"
        "  public void freezeAccount(String id) {\n"
        "    if (id == null) throw new IllegalArgumentException(\"MISSING_ACCOUNT_ID\");\n"
        "  }\n}\n",
        encoding="utf-8",
    )
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "TROUBLESHOOTING.md").write_text(
        "# Troubleshooting\n## MISSING_ACCOUNT_ID\nEnsure X-Account-Id header is forwarded by gateway.\n",
        encoding="utf-8",
    )

    client = TestClient(app)

    # 1. Create isolated app vault
    r = client.post(
        "/api/vaults",
        json={
            "app_id": "core-accounts",
            "name": "Core Accounts Legacy",
            "source_path": str(repo),
            "docs_path": str(docs),
            "strict_local_only": True,
        },
    )
    assert r.status_code == 201

    # 2. Ingest code + docs
    r = client.post("/api/vaults/core-accounts/ingest", json={})
    assert r.status_code == 200
    assert r.json()["files_indexed"] == 2

    # 3. Triage a brand-new bug -> grounded AI diagnosis (offline mock mode)
    r = client.post(
        "/api/vaults/core-accounts/triage",
        json={
            "input_mode": "text",
            "content": (
                "2026-12-18 ERROR user=john@bank.com IllegalArgumentException: MISSING_ACCOUNT_ID\n"
                "\tat com.bank.accounts.AccountService.freezeAccount(AccountService.java:4)"
            ),
            "llm_provider": "mock",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["resolution_source"] == "ai_diagnosis"
    assert "john@bank.com" not in body["redacted_error_text"]
    assert body["redaction_report"]["total_redactions"] >= 1
    assert len(body["citations"]) >= 1
    assert body["diagnosis"] is not None

    # 4. Save verified fix into Bug Fix Memory
    r = client.post(
        "/api/vaults/core-accounts/bugs",
        json={
            "title": "Missing X-Account-Id header causes freezeAccount failure",
            "error_signature": "IllegalArgumentException: MISSING_ACCOUNT_ID",
            "stack_trace": "at com.bank.accounts.AccountService.freezeAccount(AccountService.java:4)",
            "root_cause": "API gateway stripped X-Account-Id on retry.",
            "fix_summary": "Preserve X-Account-Id in GatewayRetryFilter.java.",
        },
    )
    assert r.status_code == 201

    # 5. Same bug re-appears -> instant Bug Fix Memory match
    r = client.post(
        "/api/vaults/core-accounts/triage",
        json={
            "input_mode": "text",
            "content": (
                "2026-12-19 ERROR IllegalArgumentException: MISSING_ACCOUNT_ID\n"
                "\tat com.bank.accounts.AccountService.freezeAccount(AccountService.java:12)"
            ),
            "llm_provider": "mock",
        },
    )
    assert r.status_code == 200
    hit_body = r.json()
    assert hit_body["resolution_source"] == "bug_memory"
    assert hit_body["bug_match"]["matched"] is True
    assert "GatewayRetryFilter.java" in hit_body["bug_match"]["bug"]["fix_summary"]

    # 6. Audit trail recorded inside vault
    audit = client.get("/api/vaults/core-accounts/audit").json()
    event_types = {e["event_type"] for e in audit}
    assert "vault_created" in event_types
    assert "ingestion_completed" in event_types
    assert "triage_resolved_from_memory" in event_types


def test_demo_bootstrap_indexes_sample_legacy_app(tmp_path: Path, monkeypatch) -> None:
    test_mgr = VaultManager(vaults_root=tmp_path / "vaults")
    monkeypatch.setattr(routes, "vault_manager", test_mgr)

    client = TestClient(app)
    r = client.post("/api/demo/bootstrap")
    assert r.status_code == 200
    demo = r.json()
    assert demo["app_id"] == "demo-bank-settlement"
    assert demo["file_count"] >= 6
    assert demo["bug_count"] == 1

    # Known NPE matches immediately
    hit = client.post(
        "/api/vaults/demo-bank-settlement/triage",
        json={
            "input_mode": "text",
            "content": (
                'java.lang.NullPointerException: Cannot invoke "String.trim()" because "currencyCode" is null\n'
                "\tat com.bank.payments.service.SettlementBatchService.processSettlement(SettlementBatchService.java:24)"
            ),
            "llm_provider": "mock",
        },
    )
    assert hit.status_code == 200
    assert hit.json()["resolution_source"] == "bug_memory"

    # New FeeCalculator ArithmeticException triggers grounded diagnosis + redaction
    new_bug = client.post(
        "/api/vaults/demo-bank-settlement/triage",
        json={
            "input_mode": "text",
            "content": (
                "ERROR user=ops_lead@bankcorp.com account_number=ACC44556677\n"
                "java.lang.ArithmeticException: Non-terminating decimal expansion; no exact representable decimal result.\n"
                "\tat com.bank.payments.service.FeeCalculator.splitProcessingFee(FeeCalculator.java:21)"
            ),
            "llm_provider": "mock",
        },
    )
    assert new_bug.status_code == 200
    nb_body = new_bug.json()
    assert nb_body["resolution_source"] == "ai_diagnosis"
    assert nb_body["redaction_report"]["total_redactions"] >= 2
    assert any("FeeCalculator.java" in c["file_path"] for c in nb_body["citations"])
