from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from pypdf import PdfReader

from app.ingestion.java_parser import parse_file_to_chunks, parse_markdown_or_doc
from app.models import IngestResult
from app.vault.manager import VaultManager

IGNORED_DIRS: Set[str] = {
    ".git",
    ".svn",
    ".idea",
    ".vscode",
    ".settings",
    "node_modules",
    "target",
    "build",
    "dist",
    "out",
    ".gradle",
    ".mvn",
    "__pycache__",
    ".venv",
    "venv",
}

SUPPORTED_EXTENSIONS: Dict[str, str] = {
    ".java": "java",
    ".jsp": "jsp",
    ".jspx": "jsp",
    ".tag": "jsp",
    ".xml": "xml",
    ".tld": "xml",
    ".sql": "sql",
    ".properties": "properties",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".json": "json",
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
    ".rst": "text",
    ".adoc": "text",
    ".pdf": "pdf",
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".cbl": "cobol",
    ".cob": "cobol",
    ".cpy": "cobol",
    ".jcl": "jcl",
    ".c": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".h": "c",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".sh": "shell",
    ".bat": "batch",
    ".gradle": "gradle",
    ".kt": "kotlin",
}

MAX_FILE_BYTES = 1_500_000


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_pdf_text(path: Path) -> str:
    reader = PdfReader(str(path))
    pages: List[str] = []
    for idx, page in enumerate(reader.pages, start=1):
        txt = page.extract_text() or ""
        if txt.strip():
            pages.append(f"## Page {idx}\n{txt}")
    return "\n\n".join(pages)


def _walk_supported_files(root: Path, label: str) -> List[Tuple[Path, str, str]]:
    """Return list of (abs_path, logical_rel_path, language)."""
    found: List[Tuple[Path, str, str]] = []
    if not root.exists():
        raise FileNotFoundError(f"Path does not exist: {root}")

    if root.is_file():
        ext = root.suffix.lower()
        if ext in SUPPORTED_EXTENSIONS:
            found.append((root, f"{label}/{root.name}", SUPPORTED_EXTENSIONS[ext]))
        return found

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS and not d.startswith("."))
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            ext = fpath.suffix.lower()
            if ext not in SUPPORTED_EXTENSIONS:
                continue
            try:
                if fpath.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            rel = fpath.relative_to(root).as_posix()
            found.append((fpath, f"{label}/{rel}", SUPPORTED_EXTENSIONS[ext]))
    return found


def index_application_vault(
    vault_manager: VaultManager,
    app_id: str,
    source_path: Optional[str] = None,
    docs_path: Optional[str] = None,
    force_reindex: bool = False,
) -> IngestResult:
    """
    Incrementally ingest an application's source code and documentation into its
    isolated vault. Only reads from the specified paths for this single app.
    """
    manifest = vault_manager.get_manifest(app_id)
    store = vault_manager.get_store(app_id)

    eff_source = source_path if source_path is not None else manifest.get("source_path")
    eff_docs = docs_path if docs_path is not None else manifest.get("docs_path")

    if not eff_source and not eff_docs:
        raise ValueError("Provide at least one of source_path or docs_path to index.")

    if force_reindex:
        store.clear_code_index()

    candidates: List[Tuple[Path, str, str]] = []
    errors: List[str] = []

    if eff_source:
        try:
            candidates.extend(_walk_supported_files(Path(eff_source).expanduser().resolve(), "src"))
        except Exception as exc:
            errors.append(f"source_path error: {exc}")

    if eff_docs:
        try:
            candidates.extend(_walk_supported_files(Path(eff_docs).expanduser().resolve(), "docs"))
        except Exception as exc:
            errors.append(f"docs_path error: {exc}")

    files_scanned = len(candidates)
    files_indexed = 0
    files_skipped = 0
    chunks_created = 0
    languages: Dict[str, int] = {}
    active_paths: Set[str] = set()

    for abs_path, logical_path, lang in candidates:
        active_paths.add(logical_path)
        languages[lang] = languages.get(lang, 0) + 1
        try:
            raw_bytes = abs_path.read_bytes()
            digest = _sha256_bytes(raw_bytes)
            existing_hash = store.get_file_hash(logical_path)
            if not force_reindex and existing_hash == digest:
                files_skipped += 1
                continue

            if lang == "pdf":
                text = _read_pdf_text(abs_path)
                chunks = parse_markdown_or_doc(text, logical_path, symbol_type="pdf_doc")
            else:
                text = raw_bytes.decode("utf-8", errors="replace")
                chunks = parse_file_to_chunks(text, logical_path, abs_path.suffix)

            if not chunks:
                files_skipped += 1
                continue

            created = store.replace_file_chunks(
                file_path=logical_path,
                sha256=digest,
                language=lang,
                size_bytes=len(raw_bytes),
                chunks=chunks,
            )
            files_indexed += 1
            chunks_created += created
        except Exception as exc:
            errors.append(f"{logical_path}: {exc}")

    if active_paths and not errors:
        store.remove_missing_files(active_paths)

    now = datetime.now(timezone.utc).isoformat()
    vault_manager.update_manifest(
        app_id,
        {
            "source_path": eff_source,
            "docs_path": eff_docs,
            "last_indexed_at": now,
        },
    )
    store.append_audit(
        "ingestion_completed",
        {
            "files_scanned": files_scanned,
            "files_indexed": files_indexed,
            "files_skipped_unchanged": files_skipped,
            "chunks_created": chunks_created,
            "errors_count": len(errors),
        },
    )

    return IngestResult(
        app_id=app_id,
        files_scanned=files_scanned,
        files_indexed=files_indexed,
        files_skipped_unchanged=files_skipped,
        chunks_created=chunks_created,
        languages=languages,
        errors=errors,
    )
