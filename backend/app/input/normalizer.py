from __future__ import annotations

import base64
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import httpx
from PIL import Image

from app.config import settings

_ERROR_START_RE = re.compile(
    r"(?i)(?:\b(?:ERROR|FATAL|SEVERE|CRITICAL)\b|Exception\b|Error\b|Caused by:|Traceback \(most recent call last\)|ORA-\d{4,5}|SQLSTATE)"
)
_STACK_CONT_RE = re.compile(r"^\s*(?:at\s+|Caused by:|\.\.\.\s+\d+\s+more|File\s+\"|\|)")


def extract_error_bursts_from_log(raw_log: str, max_chars: int = 6500) -> str:
    """
    Parse a potentially huge application log file, strip INFO/DEBUG noise,
    extract error/exception blocks with small pre-context, and deduplicate
    repeated identical failures.
    """
    lines = raw_log.splitlines()
    if not lines:
        return ""

    # Support JSON-lines structured logs by normalizing lines if applicable
    normalized_lines: List[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                obj = json.loads(stripped)
                lvl = str(obj.get("level") or obj.get("severity") or "").upper()
                msg = obj.get("message") or obj.get("msg") or ""
                err = obj.get("stack_trace") or obj.get("exception") or obj.get("error") or ""
                ts = obj.get("timestamp") or obj.get("time") or ""
                if lvl or msg or err:
                    normalized_lines.append(f"{ts} {lvl} {msg} {err}".strip())
                    continue
            except json.JSONDecodeError:
                pass
        normalized_lines.append(line)

    blocks: List[List[str]] = []
    n = len(normalized_lines)
    i = 0
    while i < n:
        line = normalized_lines[i]
        if _ERROR_START_RE.search(line):
            # Include 1 preceding line only if it is not routine INFO/DEBUG/TRACE noise
            start = i
            if i > 0 and not re.search(r"\b(?:INFO|DEBUG|TRACE)\b", normalized_lines[i - 1]):
                start = i - 1
            end = i + 1
            while end < n and end - i < 40:
                nxt = normalized_lines[end]
                if _STACK_CONT_RE.match(nxt) or ("Caused by:" in nxt):
                    end += 1
                elif nxt.strip() == "" and end + 1 < n and _STACK_CONT_RE.match(normalized_lines[end + 1]):
                    end += 1
                else:
                    break
            blocks.append(normalized_lines[start:end])
            i = end
        else:
            i += 1

    if not blocks:
        # No explicit ERROR/Exception markers found; return tail of log
        tail = "\n".join(normalized_lines[-80:])
        return tail[-max_chars:]

    dedup: "OrderedDict[str, Tuple[str, int]]" = OrderedDict()
    for blk in blocks:
        body = "\n".join(blk).strip()
        # Normalize volatile prefix/thread IDs for deduplication key
        key = re.sub(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[.,\dZ+-]*", "", body)
        key = re.sub(r"\[[^\]]+\]", "[T]", key)
        key = re.sub(r"\s+", " ", key)[:220]
        if key in dedup:
            prev_body, count = dedup[key]
            dedup[key] = (prev_body, count + 1)
        else:
            dedup[key] = (body, 1)

    rendered: List[str] = []
    total_len = 0
    for body, count in dedup.values():
        suffix = f"\n[... repeated {count} times in log ...]" if count > 1 else ""
        entry = f"{body}{suffix}"
        if total_len + len(entry) > max_chars and rendered:
            break
        rendered.append(entry)
        total_len += len(entry) + 2

    return "\n\n---\n\n".join(rendered)[:max_chars]


def _decode_image_bytes(content: str) -> Tuple[bytes, str]:
    """Accept either a data URL (`data:image/png;base64,...`) or raw base64 string."""
    raw_b64 = content.strip()
    mime = "image/png"
    if raw_b64.startswith("data:"):
        header, _, b64_part = raw_b64.partition(",")
        if ";" in header:
            mime = header.split(";")[0].replace("data:", "").strip() or "image/png"
        raw_b64 = b64_part

    img_bytes = base64.b64decode(raw_b64, validate=False)
    with Image.open(io.BytesIO(img_bytes)) as img:
        img.verify()
    return img_bytes, mime


def _ocr_with_macos_vision(img_bytes: bytes) -> Optional[str]:
    """Run zero-dependency offline Apple Vision OCR if on macOS."""
    if sys.platform != "darwin":
        return None
    bin_candidate = Path(sys.executable).parent / "legacylens-ocr"
    ocr_cmd: Optional[str] = None
    if bin_candidate.exists():
        ocr_cmd = str(bin_candidate)
    elif shutil.which("legacylens-ocr"):
        ocr_cmd = "legacylens-ocr"

    if not ocr_cmd:
        swift_src = Path(__file__).resolve().parent / "macos_ocr.swift"
        if swift_src.exists() and shutil.which("swiftc"):
            try:
                bin_candidate.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(
                    [
                        "swiftc",
                        "-O",
                        "-module-cache-path",
                        "/tmp/swift-module-cache",
                        str(swift_src),
                        "-o",
                        str(bin_candidate),
                    ],
                    check=True,
                    capture_output=True,
                    timeout=30,
                )
                ocr_cmd = str(bin_candidate)
            except Exception:
                return None

    if not ocr_cmd:
        return None

    with tempfile.NamedTemporaryFile(suffix=".png", delete=True) as tmp:
        tmp.write(img_bytes)
        tmp.flush()
        try:
            proc = subprocess.run(
                [ocr_cmd, tmp.name],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        except Exception:
            return None
    return None


def _ocr_with_tesseract(img_bytes: bytes) -> Optional[str]:
    if not shutil.which("tesseract"):
        return None
    with tempfile.NamedTemporaryFile(suffix=".png", delete=True) as tmp:
        tmp.write(img_bytes)
        tmp.flush()
        proc = subprocess.run(
            ["tesseract", tmp.name, "stdout"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    return None


def _ocr_local_best(img_bytes: bytes) -> Optional[str]:
    return _ocr_with_macos_vision(img_bytes) or _ocr_with_tesseract(img_bytes)


def _vision_extract_with_provider(
    img_bytes: bytes,
    mime: str,
    provider: str,
    strict_local_only: bool,
) -> Optional[str]:
    b64 = base64.b64encode(img_bytes).decode("ascii")
    prompt = (
        "Extract the exact error message, HTTP status, exception names, and stack trace "
        "visible in this screenshot verbatim. Output only the extracted technical text."
    )

    if provider == "ollama":
        try:
            resp = httpx.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                json={
                    "model": settings.vision_model,
                    "messages": [{"role": "user", "content": prompt, "images": [b64]}],
                    "stream": False,
                },
                timeout=45.0,
            )
            resp.raise_for_status()
            txt = resp.json().get("message", {}).get("content", "").strip()
            if txt:
                return txt
        except Exception:
            return None

    if strict_local_only:
        return None

    if provider == "gemini" and settings.gemini_api_key:
        try:
            model = settings.llm_model if "gemini" in settings.llm_model else "gemini-2.0-flash"
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": settings.gemini_api_key},
                json={
                    "contents": [
                        {
                            "parts": [
                                {"text": prompt},
                                {"inline_data": {"mime_type": mime, "data": b64}},
                            ]
                        }
                    ]
                },
                timeout=45.0,
            )
            resp.raise_for_status()
            cands = resp.json().get("candidates", [])
            if cands:
                parts = cands[0].get("content", {}).get("parts", [])
                txt = "\n".join(p.get("text", "") for p in parts).strip()
                if txt:
                    return txt
        except Exception:
            return None

    if provider == "openai" and settings.openai_api_key:
        try:
            model = settings.llm_model if "gpt" in settings.llm_model else "gpt-4o-mini"
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={
                    "model": model,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                            ],
                        }
                    ],
                },
                timeout=45.0,
            )
            resp.raise_for_status()
            txt = resp.json()["choices"][0]["message"]["content"].strip()
            if txt:
                return txt
        except Exception:
            return None

    if provider == "anthropic" and settings.anthropic_api_key:
        try:
            model = settings.llm_model if "claude" in settings.llm_model else "claude-3-5-sonnet-latest"
            resp = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": settings.anthropic_api_key,
                    "anthropic-version": "2023-06-01",
                },
                json={
                    "model": model,
                    "max_tokens": 1200,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "image",
                                    "source": {"type": "base64", "media_type": mime, "data": b64},
                                },
                                {"type": "text", "text": prompt},
                            ],
                        }
                    ],
                },
                timeout=45.0,
            )
            resp.raise_for_status()
            blocks = resp.json().get("content", [])
            txt = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
            if txt:
                return txt
        except Exception:
            return None

    return None


def extract_text_from_screenshot(
    content: str,
    provider: str,
    strict_local_only: bool,
    extra_context: str = "",
) -> str:
    """Validate screenshot bytes and extract error text via Vision LLM or local Tesseract OCR."""
    img_bytes, mime = _decode_image_bytes(content)

    # Prefer local OCR first when strict_local_only is enabled
    if strict_local_only:
        ocr_text = _ocr_local_best(img_bytes)
        if ocr_text:
            return ocr_text
        vision_text = _vision_extract_with_provider(img_bytes, mime, "ollama", True)
        if vision_text:
            return vision_text
    else:
        vision_text = _vision_extract_with_provider(img_bytes, mime, provider, False)
        if vision_text:
            return vision_text
        ocr_text = _ocr_local_best(img_bytes)
        if ocr_text:
            return ocr_text

    if extra_context.strip():
        return f"[Screenshot uploaded; OCR/Vision unavailable locally. User context:]\n{extra_context.strip()}"
    raise ValueError(
        "Could not extract text from screenshot: neither a Vision LLM (Ollama llava / Gemini / OpenAI / Anthropic) "
        "nor local Tesseract OCR is currently configured/running."
    )


def normalize_triage_input(
    input_mode: str,
    content: str,
    extra_context: str = "",
    provider: Optional[str] = None,
    strict_local_only: bool = False,
) -> str:
    """Normalize any of the 4 input modes (text, log_file, screenshot, prompt) into clean error text."""
    eff_provider = (provider or settings.llm_provider or "ollama").lower()

    if input_mode == "log_file":
        extracted = extract_error_bursts_from_log(content)
    elif input_mode == "screenshot":
        extracted = extract_text_from_screenshot(
            content=content,
            provider=eff_provider,
            strict_local_only=strict_local_only,
            extra_context=extra_context,
        )
    else:
        extracted = content.strip()

    if extra_context.strip() and input_mode != "screenshot":
        return f"{extracted}\n\n[Additional Engineer Context]\n{extra_context.strip()}"
    return extracted
