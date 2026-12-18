from __future__ import annotations

import ast
import re
from typing import Any, Dict, List


def _sliding_fallback(
    lines: List[str],
    symbol_name: str,
    symbol_type: str,
    max_lines: int = 80,
    overlap: int = 15,
) -> List[Dict[str, Any]]:
    if not lines:
        return []
    chunks: List[Dict[str, Any]] = []
    step = max(1, max_lines - overlap)
    for start in range(0, len(lines), step):
        end = min(len(lines), start + max_lines)
        snippet = "\n".join(lines[start:end]).strip()
        if snippet:
            chunks.append(
                {
                    "symbol_name": symbol_name,
                    "symbol_type": symbol_type,
                    "start_line": start + 1,
                    "end_line": end,
                    "content": snippet,
                    "metadata": {},
                }
            )
        if end >= len(lines):
            break
    return chunks


def parse_python_source(source: str, file_path: str) -> List[Dict[str, Any]]:
    """Extract classes and functions/methods from Python files using built-in `ast`."""
    lines = source.splitlines()
    if not lines:
        return []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return _sliding_fallback(lines, file_path.split("/")[-1], "python_file")

    chunks: List[Dict[str, Any]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = node.lineno
            end = getattr(node, "end_lineno", start) or start
            body = "\n".join(lines[start - 1 : end]).strip()
            if body:
                chunks.append(
                    {
                        "symbol_name": node.name,
                        "symbol_type": "python_function",
                        "start_line": start,
                        "end_line": end,
                        "content": body,
                        "metadata": {},
                    }
                )
        elif isinstance(node, ast.ClassDef):
            c_start = node.lineno
            c_end = getattr(node, "end_lineno", c_start) or c_start
            # Class header + methods
            header_end = min(c_end, c_start + 12)
            chunks.append(
                {
                    "symbol_name": node.name,
                    "symbol_type": "python_class",
                    "start_line": c_start,
                    "end_line": header_end,
                    "content": "\n".join(lines[c_start - 1 : header_end]).strip(),
                    "metadata": {},
                }
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    m_start = item.lineno
                    m_end = getattr(item, "end_lineno", m_start) or m_start
                    body = "\n".join(lines[m_start - 1 : m_end]).strip()
                    if body:
                        chunks.append(
                            {
                                "symbol_name": f"{node.name}.{item.name}",
                                "symbol_type": "python_method",
                                "start_line": m_start,
                                "end_line": m_end,
                                "content": f"# Class: {node.name}\n{body}",
                                "metadata": {"class": node.name},
                            }
                        )

    return chunks or _sliding_fallback(lines, file_path.split("/")[-1], "python_file")


_COBOL_PROG_RE = re.compile(r"PROGRAM-ID\.\s*([A-Z0-9-]+)", re.IGNORECASE)
_COBOL_PARA_RE = re.compile(r"^(?:[\d ]{6}\s)?([A-Z][A-Z0-9-]{1,30})(?:\s+SECTION)?\.\s*$", re.IGNORECASE)
_JCL_STEP_RE = re.compile(r"^//([A-Z0-9@#$]{1,8})\s+EXEC\b", re.IGNORECASE)


def parse_cobol_or_jcl(source: str, file_path: str, ext: str) -> List[Dict[str, Any]]:
    """Extract COBOL divisions/paragraphs and JCL EXEC job steps."""
    lines = source.splitlines()
    if not lines:
        return []

    if ext == ".jcl":
        chunks: List[Dict[str, Any]] = []
        cur_name = file_path.split("/")[-1]
        cur_start = 1
        cur_lines: List[str] = []
        for idx, line in enumerate(lines, start=1):
            m = _JCL_STEP_RE.match(line)
            if m and cur_lines:
                chunks.append(
                    {
                        "symbol_name": cur_name,
                        "symbol_type": "jcl_step",
                        "start_line": cur_start,
                        "end_line": idx - 1,
                        "content": "\n".join(cur_lines).strip(),
                        "metadata": {},
                    }
                )
                cur_name = f"STEP {m.group(1)}"
                cur_start = idx
                cur_lines = [line]
            else:
                if m:
                    cur_name = f"STEP {m.group(1)}"
                cur_lines.append(line)
        if cur_lines:
            chunks.append(
                {
                    "symbol_name": cur_name,
                    "symbol_type": "jcl_step",
                    "start_line": cur_start,
                    "end_line": len(lines),
                    "content": "\n".join(cur_lines).strip(),
                    "metadata": {},
                }
            )
        return chunks

    prog_match = _COBOL_PROG_RE.search(source)
    prog_id = prog_match.group(1) if prog_match else file_path.split("/")[-1]

    chunks = []
    cur_para = f"{prog_id} (HEADER)"
    cur_start = 1
    cur_lines = []
    for idx, line in enumerate(lines, start=1):
        # Ignore fixed-format COBOL comment lines (col 7 == '*')
        stripped = line.rstrip()
        is_comment = len(line) >= 7 and line[6] in ("*", "/")
        m = None if is_comment else _COBOL_PARA_RE.match(stripped)
        if m and cur_lines:
            para = m.group(1).upper()
            if para not in ("END-IF", "END-PERFORM", "END-EVALUATE"):
                chunks.append(
                    {
                        "symbol_name": cur_para,
                        "symbol_type": "cobol_paragraph",
                        "start_line": cur_start,
                        "end_line": idx - 1,
                        "content": "\n".join(cur_lines).strip(),
                        "metadata": {"program_id": prog_id},
                    }
                )
                cur_para = f"{prog_id}.{para}"
                cur_start = idx
                cur_lines = [line]
                continue
        cur_lines.append(line)

    if cur_lines:
        chunks.append(
            {
                "symbol_name": cur_para,
                "symbol_type": "cobol_paragraph",
                "start_line": cur_start,
                "end_line": len(lines),
                "content": "\n".join(cur_lines).strip(),
                "metadata": {"program_id": prog_id},
            }
        )
    return chunks or _sliding_fallback(lines, prog_id, "cobol_program")


_CLike_SIG_RE = re.compile(
    r"^\s*(?:public|private|protected|internal|static|virtual|override|async|inline|extern|const|[\w:*&<>]+\s+)+\s*"
    r"([A-Za-z_~][\w:~]*)\s*\([^;]*\)\s*(?:const|override|final)?\s*\{?\s*$"
)


def parse_c_cpp_csharp(
    source: str, file_path: str, ext: str, find_block_end_fn: Any
) -> List[Dict[str, Any]]:
    """Structure-aware function/method extractor for C, C++, and C# (.NET)."""
    lines = source.splitlines()
    if not lines:
        return []
    sym_type = "csharp_method" if ext == ".cs" else "c_cpp_function"
    chunks: List[Dict[str, Any]] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        m = _CLike_SIG_RE.match(line)
        if m and "{" in (line + (lines[i + 1] if i + 1 < n else "")):
            name = m.group(1)
            if name not in ("if", "for", "while", "switch", "catch", "lock", "using"):
                start = i + 1
                end = find_block_end_fn(lines, start)
                if end > start:
                    snippet = "\n".join(lines[start - 1 : end]).strip()
                    if snippet:
                        chunks.append(
                            {
                                "symbol_name": name,
                                "symbol_type": sym_type,
                                "start_line": start,
                                "end_line": end,
                                "content": snippet,
                                "metadata": {},
                            }
                        )
                    i = end
                    continue
        i += 1
    return chunks or _sliding_fallback(lines, file_path.split("/")[-1], sym_type)
