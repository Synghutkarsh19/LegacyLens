from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


InputMode = Literal["text", "log_file", "screenshot", "prompt"]
LLMProviderName = Literal["ollama", "gemini", "openai", "anthropic", "mock"]
EmbeddingProviderName = Literal["local_hash", "ollama", "openai", "gemini"]


class VaultCreateRequest(BaseModel):
    app_id: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    name: str = Field(..., min_length=2, max_length=120)
    description: str = ""
    primary_language: str = "java"
    source_path: Optional[str] = None
    docs_path: Optional[str] = None
    strict_local_only: bool = False


class VaultSummary(BaseModel):
    app_id: str
    name: str
    description: str
    primary_language: str
    source_path: Optional[str] = None
    docs_path: Optional[str] = None
    strict_local_only: bool = False
    created_at: str
    last_indexed_at: Optional[str] = None
    chunk_count: int = 0
    file_count: int = 0
    bug_count: int = 0


class IngestRequest(BaseModel):
    source_path: Optional[str] = None
    docs_path: Optional[str] = None
    force_reindex: bool = False


class IngestResult(BaseModel):
    app_id: str
    files_scanned: int
    files_indexed: int
    files_skipped_unchanged: int
    chunks_created: int
    languages: Dict[str, int]
    errors: List[str] = []


class BugMemoryCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    error_signature: str = Field(..., min_length=2)
    stack_trace: str = ""
    root_cause: str = Field(..., min_length=3)
    fix_summary: str = Field(..., min_length=3)
    fix_diff: str = ""
    affected_files: List[str] = []
    tags: List[str] = []
    verified: bool = True
    ticket_ref: str = ""


class BugMemoryItem(BugMemoryCreate):
    id: int
    normalized_signature: str
    hit_count: int = 0
    created_at: str
    updated_at: str


class RedactionFinding(BaseModel):
    category: str
    count: int


class RedactionReport(BaseModel):
    redacted_text: str
    total_redactions: int
    findings: List[RedactionFinding] = []


class CodeCitation(BaseModel):
    file_path: str
    symbol_name: str
    symbol_type: str
    start_line: int
    end_line: int
    score: float
    snippet: str


class BugMatchResult(BaseModel):
    matched: bool
    match_type: Literal["none", "exact_signature", "normalized_trace", "semantic"] = "none"
    confidence: float = 0.0
    bug: Optional[BugMemoryItem] = None


class DiagnosisProposal(BaseModel):
    root_cause: str
    explanation: str
    suggested_fix: str
    proposed_diff: str = ""
    verification_steps: List[str] = []
    confidence: float = 0.5
    uncertainty_notes: str = ""
    provider_used: str = ""
    model_used: str = ""


class TriageRequest(BaseModel):
    input_mode: InputMode = "text"
    content: str = Field(..., min_length=1)
    filename: Optional[str] = None
    extra_context: str = ""
    llm_provider: Optional[LLMProviderName] = None
    llm_model: Optional[str] = None
    redact_pii: bool = True


class TriageResponse(BaseModel):
    app_id: str
    input_mode: InputMode
    extracted_error_text: str
    redacted_error_text: str
    redaction_report: RedactionReport
    detected_exceptions: List[str] = []
    detected_frames: List[str] = []
    bug_match: BugMatchResult
    citations: List[CodeCitation] = []
    diagnosis: Optional[DiagnosisProposal] = None
    resolution_source: Literal["bug_memory", "ai_diagnosis"]


class PrivacySettingsUpdate(BaseModel):
    redaction_enabled: Optional[bool] = None
    strict_local_only: Optional[bool] = None
    auth_enabled: Optional[bool] = None
    llm_provider: Optional[LLMProviderName] = None
    llm_model: Optional[str] = None
    vision_model: Optional[str] = None
    ollama_base_url: Optional[str] = None
    embedding_provider: Optional[EmbeddingProviderName] = None


class RuntimeSettingsView(BaseModel):
    redaction_enabled: bool
    strict_local_only: bool
    auth_enabled: bool = False
    llm_provider: str
    llm_model: str
    vision_model: str
    ollama_base_url: str
    embedding_provider: str
    has_gemini_key: bool
    has_openai_key: bool
    has_anthropic_key: bool
    ollama_reachable: bool = False
    extra: Dict[str, Any] = {}


class AuthLoginRequest(BaseModel):
    username: str = Field(..., min_length=2)
    password: str = Field(..., min_length=6)


class AuthUserCreateRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    role: Literal["admin", "engineer", "viewer"] = "engineer"
    allowed_apps: List[str] = ["*"]


class AuthUserView(BaseModel):
    id: int
    username: str
    role: Literal["admin", "engineer", "viewer"]
    allowed_apps: List[str]
    active: bool
    created_at: str


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: AuthUserView
