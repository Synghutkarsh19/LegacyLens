from __future__ import annotations

import re
from collections import Counter
from typing import List, Tuple

from app.models import RedactionFinding, RedactionReport

# Ordered carefully so high-specificity secret tokens are scrubbed before generic numeric patterns.
_REDACTION_RULES: List[Tuple[str, re.Pattern]] = [
    (
        "PRIVATE_KEY",
        re.compile(
            r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----[\s\S]*?-----END (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----",
            re.MULTILINE,
        ),
    ),
    (
        "JWT_TOKEN",
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
    ),
    (
        "BEARER_OR_AUTH_HEADER",
        re.compile(r"(?i)(Authorization\s*[:=]\s*Bearer\s+)[A-Za-z0-9._~+/-]+=*"),
    ),
    (
        "API_KEY_OR_SECRET",
        re.compile(
            r"(?i)\b((?:api[_-]?key|secret[_-]?key|client[_-]?secret|access[_-]?token|password|passwd|pwd|db_pass|jdbc\.password)\s*[:=]\s*)([^\s,;\"']+)"
        ),
    ),
    (
        "JDBC_CREDENTIALS",
        re.compile(r"(?i)(jdbc:[a-z0-9:]+(?://)?[^:\s/@]+[:/])([^@\s]+)(@)"),
    ),
    (
        "KNOWN_TOKEN_PREFIX",
        re.compile(r"\b(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{25,}|AKIA[0-9A-Z]{16})\b"),
    ),
    (
        "EMAIL_ADDRESS",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "CREDIT_CARD_OR_PAN",
        re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
    ),
    (
        "SSN_OR_TAX_ID",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    ),
    (
        "BANK_ACCOUNT_KEYWORD",
        re.compile(r"(?i)\b((?:acct|account|iban|routing|swift|pan|cif)[_-]?(?:no|num|number|id)?\s*[:=#]\s*)([A-Z0-9-]{6,34})"),
    ),
    (
        "IPV4_ADDRESS",
        re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"),
    ),
]


def _luhn_looks_plausible(digits_only: str) -> bool:
    """Quick Luhn check to avoid redacting benign 13-19 digit timestamps/trace IDs as PANs."""
    if not (13 <= len(digits_only) <= 19) or not digits_only.isdigit():
        return False
    total = 0
    reverse_digits = digits_only[::-1]
    for i, ch in enumerate(reverse_digits):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def redact_sensitive_text(text: str, enabled: bool = True) -> RedactionReport:
    """
    Locally scrub secrets, credentials, PII, and banking identifiers before
    storing prompts or sending context to any LLM provider.
    """
    if not enabled or not text:
        return RedactionReport(redacted_text=text, total_redactions=0, findings=[])

    counts: Counter = Counter()
    scrubbed = text

    for category, pattern in _REDACTION_RULES:
        if category in ("API_KEY_OR_SECRET", "BEARER_OR_AUTH_HEADER", "BANK_ACCOUNT_KEYWORD"):
            def _repl_kv(m: re.Match, cat: str = category) -> str:
                counts[cat] += 1
                return f"{m.group(1)}[REDACTED_{cat}]"

            scrubbed = pattern.sub(_repl_kv, scrubbed)
        elif category == "JDBC_CREDENTIALS":
            def _repl_jdbc(m: re.Match) -> str:
                counts["JDBC_CREDENTIALS"] += 1
                return f"{m.group(1)}[REDACTED_PASSWORD]{m.group(3)}"

            scrubbed = pattern.sub(_repl_jdbc, scrubbed)
        elif category == "CREDIT_CARD_OR_PAN":
            def _repl_pan(m: re.Match) -> str:
                raw = m.group(0)
                digits = re.sub(r"\D", "", raw)
                if _luhn_looks_plausible(digits):
                    counts["CREDIT_CARD_OR_PAN"] += 1
                    return "[REDACTED_PAN]"
                return raw

            scrubbed = pattern.sub(_repl_pan, scrubbed)
        elif category == "IPV4_ADDRESS":
            def _repl_ip(m: re.Match) -> str:
                ip = m.group(0)
                # Preserve localhost and wildcard bind indicators if useful, redact all other IPs
                if ip in ("127.0.0.1", "0.0.0.0"):
                    return ip
                counts["IPV4_ADDRESS"] += 1
                return "[REDACTED_IP]"

            scrubbed = pattern.sub(_repl_ip, scrubbed)
        else:
            def _repl_simple(m: re.Match, cat: str = category) -> str:
                counts[cat] += 1
                return f"[REDACTED_{cat}]"

            scrubbed = pattern.sub(_repl_simple, scrubbed)

    findings = [
        RedactionFinding(category=k, count=v)
        for k, v in sorted(counts.items())
    ]
    total = sum(counts.values())
    return RedactionReport(redacted_text=scrubbed, total_redactions=total, findings=findings)
