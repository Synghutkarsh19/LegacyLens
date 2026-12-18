from __future__ import annotations

from pathlib import Path

from app.ingestion.indexer import index_application_vault
from app.memory.bug_memory import match_known_bug, save_bug_fix
from app.models import BugMemoryCreate, VaultCreateRequest
from app.vault.manager import VaultManager


def test_strict_per_app_vault_isolation(tmp_path: Path) -> None:
    vaults_root = tmp_path / "vaults"
    mgr = VaultManager(vaults_root=vaults_root)

    app_a_src = tmp_path / "app_a"
    app_a_src.mkdir()
    (app_a_src / "WireTransferService.java").write_text(
        "package com.bank.wire;\npublic class WireTransferService {\n"
        "  public void executeSwiftTransfer() { throw new IllegalStateException(\"SWIFT_TIMEOUT\"); }\n}\n",
        encoding="utf-8",
    )

    app_b_src = tmp_path / "app_b"
    app_b_src.mkdir()
    (app_b_src / "PortalController.java").write_text(
        "package com.retail.portal;\npublic class PortalController {\n"
        "  public String home() { return \"index\"; }\n}\n",
        encoding="utf-8",
    )

    mgr.create_vault(VaultCreateRequest(app_id="bank-wire", name="Bank Wire App", source_path=str(app_a_src)))
    mgr.create_vault(VaultCreateRequest(app_id="retail-portal", name="Retail Portal", source_path=str(app_b_src)))

    index_application_vault(mgr, "bank-wire")
    index_application_vault(mgr, "retail-portal")

    save_bug_fix(
        mgr.get_store("bank-wire"),
        BugMemoryCreate(
            title="SWIFT timeout on settlement",
            error_signature="IllegalStateException: SWIFT_TIMEOUT",
            stack_trace="at com.bank.wire.WireTransferService.executeSwiftTransfer(WireTransferService.java:3)",
            root_cause="Settlement gateway socket timeout was 200ms.",
            fix_summary="Increase swift.gateway.timeoutMs to 5000ms.",
        ),
    )

    # App B must NEVER see App A's code or bug memory
    b_hits = mgr.get_store("retail-portal").hybrid_search_chunks("executeSwiftTransfer SWIFT_TIMEOUT")
    assert all("WireTransferService" not in hit.file_path for hit in b_hits)

    b_bug_match = match_known_bug(
        mgr.get_store("retail-portal"),
        "IllegalStateException: SWIFT_TIMEOUT at com.bank.wire.WireTransferService.executeSwiftTransfer(WireTransferService.java:3)",
    )
    assert not b_bug_match.matched

    # App A sees its own bug match immediately
    a_bug_match = match_known_bug(
        mgr.get_store("bank-wire"),
        "IllegalStateException: SWIFT_TIMEOUT at com.bank.wire.WireTransferService.executeSwiftTransfer(WireTransferService.java:3)",
    )
    assert a_bug_match.matched
    assert a_bug_match.bug is not None
    assert "5000ms" in a_bug_match.bug.fix_summary
