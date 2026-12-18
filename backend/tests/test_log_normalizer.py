from __future__ import annotations

import base64
import io

import pytest
from PIL import Image

from app.input.normalizer import extract_error_bursts_from_log, normalize_triage_input


def test_log_burst_extractor_strips_info_and_deduplicates_errors() -> None:
    lines = ["2026-12-18 10:00:00 INFO Heartbeat ok" for _ in range(50)]
    err_block = [
        "2026-12-18 10:01:00 ERROR [exec-1] BatchJob failed",
        "java.lang.IllegalStateException: Batch lock held",
        "\tat com.bank.batch.JobRunner.run(JobRunner.java:55)",
    ]
    lines.extend(err_block)
    lines.extend(["2026-12-18 10:02:00 INFO Retrying..." for _ in range(20)])
    lines.extend([
        "2026-12-18 10:03:00 ERROR [exec-2] BatchJob failed",
        "java.lang.IllegalStateException: Batch lock held",
        "\tat com.bank.batch.JobRunner.run(JobRunner.java:55)",
    ])

    extracted = extract_error_bursts_from_log("\n".join(lines))
    assert "Heartbeat ok" not in extracted
    assert "IllegalStateException: Batch lock held" in extracted
    assert "repeated 2 times" in extracted


def test_screenshot_validation_rejects_corrupt_bytes_and_accepts_png_with_context() -> None:
    with pytest.raises(Exception):
        normalize_triage_input("screenshot", "not-valid-image-bytes", provider="mock")

    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="red").save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    out = normalize_triage_input(
        "screenshot",
        f"data:image/png;base64,{b64}",
        extra_context="UI showed 500 Internal Server Error on /api/transfer",
        provider="mock",
    )
    assert "500 Internal Server Error" in out
