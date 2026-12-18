from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

import javalang

from app.ingestion.polyglot_parsers import (
    parse_c_cpp_csharp,
    parse_cobol_or_jcl,
    parse_python_source,
)


def _find_block_end_line(lines: List[str], start_line_1idx: int) -> int:
    """
    Given a 1-indexed start line where a Java type/method signature begins,
    walk forward tracking braces (skipping string/char literals and comments)
    to find the closing brace line.
    """
    n = len(lines)
    depth = 0
    seen_open = False
    in_block_comment = False

    for idx in range(max(0, start_line_1idx - 1), n):
        line = lines[idx]
        i = 0
        m = len(line)
        in_string = False
        in_char = False
        while i < m:
            ch = line[i]
            nxt = line[i + 1] if i + 1 < m else ""

            if in_block_comment:
                if ch == "*" and nxt == "/":
                    in_block_comment = False
                    i += 2
                    continue
                i += 1
                continue

            if not in_string and not in_char:
                if ch == "/" and nxt == "/":
                    break
                if ch == "/" and nxt == "*":
                    in_block_comment = True
                    i += 2
                    continue
                if ch == '"':
                    in_string = True
                    i += 1
                    continue
                if ch == "'":
                    in_char = True
                    i += 1
                    continue
                if ch == "{":
                    depth += 1
                    seen_open = True
                elif ch == "}":
                    depth -= 1
                    if seen_open and depth <= 0:
                        return idx + 1
                elif ch == ";" and not seen_open:
                    # Abstract or interface method declaration without body
                    return idx + 1
            else:
                if ch == "\\":
                    i += 2
                    continue
                if in_string and ch == '"':
                    in_string = False
                elif in_char and ch == "'":
                    in_char = False
            i += 1

    return min(n, start_line_1idx + 60)


def _format_annotations(annotations: Optional[List[Any]]) -> List[str]:
    if not annotations:
        return []
    out: List[str] = []
    for ann in annotations:
        name = getattr(ann, "name", None)
        if name:
            out.append(f"@{name}")
    return out


def _sliding_window_chunks(
    text: str,
    symbol_name: str,
    symbol_type: str,
    max_lines: int = 80,
    overlap: int = 15,
) -> List[Dict[str, Any]]:
    lines = text.splitlines()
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


def parse_java_source(source: str, file_path: str) -> List[Dict[str, Any]]:
    """
    Parse Java / Spring source code into symbol-level chunks (class header + methods/constructors)
    using `javalang` AST, with graceful fallback to sliding-window chunking on syntax errors.
    """
    lines = source.splitlines()
    if not lines:
        return []

    try:
        tree = javalang.parse.parse(source)
    except Exception:
        return _sliding_window_chunks(source, symbol_name=file_path.split("/")[-1], symbol_type="java_file")

    package_name = tree.package.name if tree.package else ""
    imports = [imp.path for imp in (tree.imports or [])][:25]
    chunks: List[Dict[str, Any]] = []

    for type_decl in tree.types or []:
        t_name = getattr(type_decl, "name", "UnknownType")
        fqn = f"{package_name}.{t_name}" if package_name else t_name
        t_anns = _format_annotations(getattr(type_decl, "annotations", None))
        t_start = getattr(getattr(type_decl, "position", None), "line", 1) or 1
        t_end = _find_block_end_line(lines, t_start)

        # Class/Interface header chunk (package, imports, annotations, fields)
        header_end = min(t_end, t_start + 35)
        header_lines = lines[max(0, t_start - 1) : header_end]
        header_prefix = []
        if package_name:
            header_prefix.append(f"// Package: {package_name}")
        if t_anns:
            header_prefix.append(f"// Annotations: {' '.join(t_anns)}")
        if imports:
            header_prefix.append(f"// Key imports: {', '.join(imports[:10])}")
        header_text = "\n".join(header_prefix + header_lines).strip()
        if header_text:
            chunks.append(
                {
                    "symbol_name": fqn,
                    "symbol_type": "java_class",
                    "start_line": t_start,
                    "end_line": header_end,
                    "content": header_text,
                    "metadata": {"annotations": t_anns, "package": package_name},
                }
            )

        # Methods & Constructors
        members = list(getattr(type_decl, "constructors", []) or []) + list(
            getattr(type_decl, "methods", []) or []
        )
        for member in members:
            m_name = getattr(member, "name", "method")
            is_ctor = isinstance(member, javalang.tree.ConstructorDeclaration)
            m_anns = _format_annotations(getattr(member, "annotations", None))
            pos = getattr(member, "position", None)
            m_start = pos.line if pos else t_start
            # Include preceding annotation lines (up to 4 lines above signature)
            ann_start = max(1, m_start - 4)
            while ann_start < m_start and not lines[ann_start - 1].strip().startswith("@"):
                ann_start += 1
            eff_start = min(m_start, ann_start)
            m_end = _find_block_end_line(lines, m_start)
            body = "\n".join(lines[eff_start - 1 : m_end]).strip()
            if not body:
                continue

            ctx_header = f"// Class: {fqn} {' '.join(t_anns)}".strip()
            chunk_text = f"{ctx_header}\n{body}"
            # Split very large legacy methods into overlapping sub-chunks
            if len(body.splitlines()) > 140:
                sub = _sliding_window_chunks(
                    chunk_text,
                    symbol_name=f"{fqn}.{m_name}",
                    symbol_type="java_constructor" if is_ctor else "java_method",
                    max_lines=100,
                    overlap=20,
                )
                chunks.extend(sub)
            else:
                chunks.append(
                    {
                        "symbol_name": f"{fqn}.{m_name}",
                        "symbol_type": "java_constructor" if is_ctor else "java_method",
                        "start_line": eff_start,
                        "end_line": m_end,
                        "content": chunk_text,
                        "metadata": {"annotations": m_anns, "class": fqn},
                    }
                )

    if not chunks:
        return _sliding_window_chunks(source, symbol_name=file_path.split("/")[-1], symbol_type="java_file")
    return chunks


def parse_jsp_or_xml(source: str, file_path: str, ext: str) -> List[Dict[str, Any]]:
    """Chunk legacy JSPs and Spring XML configurations cleanly."""
    if ext == ".xml":
        try:
            root = ET.fromstring(source)
            root_tag = root.tag.split("}")[-1]
        except ET.ParseError:
            root_tag = "xml"
        return _sliding_window_chunks(
            source,
            symbol_name=f"{file_path.split('/')[-1]} ({root_tag})",
            symbol_type="spring_xml",
            max_lines=90,
            overlap=15,
        )
    return _sliding_window_chunks(
        source,
        symbol_name=file_path.split("/")[-1],
        symbol_type="jsp_view",
        max_lines=80,
        overlap=15,
    )


def parse_sql(source: str, file_path: str) -> List[Dict[str, Any]]:
    lines = source.splitlines()
    if len(lines) <= 90:
        return [
            {
                "symbol_name": file_path.split("/")[-1],
                "symbol_type": "sql_script",
                "start_line": 1,
                "end_line": max(1, len(lines)),
                "content": source.strip(),
                "metadata": {},
            }
        ]
    return _sliding_window_chunks(
        source,
        symbol_name=file_path.split("/")[-1],
        symbol_type="sql_script",
        max_lines=70,
        overlap=12,
    )


def parse_markdown_or_doc(source: str, file_path: str, symbol_type: str = "documentation") -> List[Dict[str, Any]]:
    lines = source.splitlines()
    if not lines:
        return []
    heading_re = re.compile(r"^(#{1,4})\s+(.+)$")
    sections: List[Dict[str, Any]] = []
    cur_title = file_path.split("/")[-1]
    cur_start = 1
    cur_lines: List[str] = []

    for idx, line in enumerate(lines, start=1):
        m = heading_re.match(line.strip())
        if m and cur_lines:
            text = "\n".join(cur_lines).strip()
            if text:
                sections.append(
                    {
                        "symbol_name": cur_title,
                        "symbol_type": symbol_type,
                        "start_line": cur_start,
                        "end_line": idx - 1,
                        "content": text,
                        "metadata": {},
                    }
                )
            cur_title = m.group(2).strip()
            cur_start = idx
            cur_lines = [line]
        else:
            cur_lines.append(line)

    if cur_lines:
        text = "\n".join(cur_lines).strip()
        if text:
            sections.append(
                {
                    "symbol_name": cur_title,
                    "symbol_type": symbol_type,
                    "start_line": cur_start,
                    "end_line": len(lines),
                    "content": text,
                    "metadata": {},
                }
            )

    # Split overly long doc sections
    final_chunks: List[Dict[str, Any]] = []
    for sec in sections:
        if len(sec["content"].splitlines()) > 100:
            final_chunks.extend(
                _sliding_window_chunks(
                    sec["content"],
                    symbol_name=sec["symbol_name"],
                    symbol_type=symbol_type,
                    max_lines=80,
                    overlap=15,
                )
            )
        else:
            final_chunks.append(sec)
    return final_chunks


def parse_file_to_chunks(content: str, file_path: str, ext: str) -> List[Dict[str, Any]]:
    low = ext.lower()
    if low == ".java":
        return parse_java_source(content, file_path)
    if low == ".py":
        return parse_python_source(content, file_path)
    if low in (".cbl", ".cob", ".cpy", ".jcl"):
        return parse_cobol_or_jcl(content, file_path, low)
    if low in (".c", ".cpp", ".cc", ".h", ".hpp", ".cs"):
        return parse_c_cpp_csharp(content, file_path, low, _find_block_end_line)
    if low in (".jsp", ".jspx", ".tag", ".xml", ".tld"):
        return parse_jsp_or_xml(content, file_path, low)
    if low == ".sql":
        return parse_sql(content, file_path)
    if low in (".md", ".markdown", ".rst", ".txt", ".adoc"):
        return parse_markdown_or_doc(content, file_path, symbol_type="documentation")
    if low in (".properties", ".yml", ".yaml", ".conf", ".ini", ".json"):
        return _sliding_window_chunks(
            content,
            symbol_name=file_path.split("/")[-1],
            symbol_type="config",
            max_lines=80,
            overlap=10,
        )
    return _sliding_window_chunks(
        content,
        symbol_name=file_path.split("/")[-1],
        symbol_type="source_file",
        max_lines=80,
        overlap=15,
    )
