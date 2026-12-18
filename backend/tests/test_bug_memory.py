from __future__ import annotations

from pathlib import Path

from app.memory.bug_memory import match_known_bug, save_bug_fix
from app.models import BugMemoryCreate
from app.vault.store import AppVaultStore


def test_known_bug_matches_across_volatile_timestamps_and_line_shifts(tmp_path: Path) -> None:
    store = AppVaultStore(tmp_path / "vault_1")
    save_bug_fix(
        store,
        BugMemoryCreate(
            title="NullPointerException in TaxCalculator when jurisdiction is missing",
            error_signature="java.lang.NullPointerException: Cannot invoke String.toUpperCase()",
            stack_trace=(
                "2026-10-01 09:12:44,101 ERROR [http-nio-8080-exec-1] com.bank.tax.TaxCalculator - Failed\n"
                "java.lang.NullPointerException: Cannot invoke \"String.toUpperCase()\" because \"region\" is null\n"
                "\tat com.bank.tax.TaxCalculator.computeRate(TaxCalculator.java:88)\n"
                "\tat com.bank.tax.InvoiceController.calculate(InvoiceController.java:41)"
            ),
            root_cause="Missing null guard on optional region header in legacy clients.",
            fix_summary="Default null region to 'DEFAULT' before calling toUpperCase().",
            affected_files=["src/com/bank/tax/TaxCalculator.java"],
        ),
    )

    # Same bug occurs later with different timestamp, thread, and shifted line numbers
    new_occurrence = (
        "2026-12-18 14:22:09,999 ERROR [http-nio-8080-exec-19] com.bank.tax.TaxCalculator - Failed\n"
        "java.lang.NullPointerException: Cannot invoke \"String.toUpperCase()\" because \"region\" is null\n"
        "\tat com.bank.tax.TaxCalculator.computeRate(TaxCalculator.java:95)\n"
        "\tat com.bank.tax.InvoiceController.calculate(InvoiceController.java:47)"
    )
    hit = match_known_bug(store, new_occurrence)
    assert hit.matched is True
    assert hit.match_type in ("exact_signature", "normalized_trace")
    assert hit.confidence >= 0.85
    assert hit.bug is not None
    assert hit.bug.hit_count == 1

    # Unrelated database error should NOT match the NPE
    unrelated = "java.sql.SQLTimeoutException: ORA-01013 user requested cancel of current operation"
    miss = match_known_bug(store, unrelated)
    assert miss.matched is False
