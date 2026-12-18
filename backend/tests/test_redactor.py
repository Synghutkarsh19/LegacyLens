from __future__ import annotations

from app.privacy.redactor import redact_sensitive_text


def test_redacts_secrets_pii_and_banking_identifiers() -> None:
    raw = (
        "2026-12-18 ERROR AuthService failed for user alice.smith@bankcorp.com "
        "from 10.24.88.19 with Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.abcDEF123456 "
        "jdbc:postgresql://prod_user:SuperSecret99@db.internal:5432/ledger "
        "account_number=ACC99887766 card 4532 0151 1283 0366 api_key=sk-1234567890abcdefghijklmno "
        "at com.bank.ledger.PaymentService.charge(PaymentService.java:142) on 127.0.0.1"
    )
    report = redact_sensitive_text(raw, enabled=True)

    assert "alice.smith@bankcorp.com" not in report.redacted_text
    assert "10.24.88.19" not in report.redacted_text
    assert "SuperSecret99" not in report.redacted_text
    assert "eyJhbGciOiJIUzI1NiJ9" not in report.redacted_text
    assert "4532 0151 1283 0366" not in report.redacted_text
    assert "ACC99887766" not in report.redacted_text
    assert "sk-1234567890" not in report.redacted_text

    # Preserves technical debugging signals and localhost
    assert "com.bank.ledger.PaymentService.charge(PaymentService.java:142)" in report.redacted_text
    assert "127.0.0.1" in report.redacted_text
    assert report.total_redactions >= 6
