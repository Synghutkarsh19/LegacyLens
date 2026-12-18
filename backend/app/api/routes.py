from __future__ import annotations

import base64
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile

from app.auth.security import (
    ensure_vault_access,
    get_auth_store,
    get_current_principal,
    require_role,
)
from app.config import PROJECT_ROOT, settings
from app.diagnosis.engine import run_triage
from app.ingestion.indexer import index_application_vault
from app.memory.bug_memory import save_bug_fix
from app.models import (
    AuthLoginRequest,
    AuthTokenResponse,
    AuthUserCreateRequest,
    AuthUserView,
    BugMemoryCreate,
    BugMemoryItem,
    CodeCitation,
    IngestRequest,
    IngestResult,
    PrivacySettingsUpdate,
    RuntimeSettingsView,
    TriageRequest,
    TriageResponse,
    VaultCreateRequest,
    VaultSummary,
)
from app.vault.manager import VaultAlreadyExistsError, VaultManager, VaultNotFoundError

router = APIRouter(prefix="/api")
vault_manager = VaultManager()


def _check_ollama_reachable() -> bool:
    try:
        resp = httpx.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=0.6)
        return resp.status_code == 200
    except Exception:
        return False


def _runtime_settings_view() -> RuntimeSettingsView:
    return RuntimeSettingsView(
        redaction_enabled=settings.redaction_enabled,
        strict_local_only=settings.strict_local_only,
        auth_enabled=settings.auth_enabled,
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model,
        vision_model=settings.vision_model,
        ollama_base_url=settings.ollama_base_url,
        embedding_provider=settings.embedding_provider,
        has_gemini_key=bool(settings.gemini_api_key),
        has_openai_key=bool(settings.openai_api_key),
        has_anthropic_key=bool(settings.anthropic_api_key),
        ollama_reachable=_check_ollama_reachable(),
    )


@router.get("/health")
def health_check() -> Dict[str, Any]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "strict_local_only": settings.strict_local_only,
        "auth_enabled": settings.auth_enabled,
    }


# ---- Authentication & RBAC ----

@router.get("/auth/status")
def auth_status(request: Request) -> Dict[str, Any]:
    store = get_auth_store()
    current_user = None
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        try:
            claims = store.verify_token(auth_header[7:].strip())
            current_user = {
                "username": claims.get("sub"),
                "role": claims.get("role"),
                "allowed_apps": claims.get("allowed_apps", ["*"]),
            }
        except HTTPException:
            current_user = None
    return {
        "auth_enabled": settings.auth_enabled,
        "has_users": store.has_users(),
        "current_user": current_user,
    }


@router.post("/auth/setup", response_model=AuthTokenResponse, status_code=201)
def auth_initial_admin_setup(payload: AuthUserCreateRequest) -> AuthTokenResponse:
    """Create the initial admin account (only permitted when no users exist yet)."""
    store = get_auth_store()
    if store.has_users():
        raise HTTPException(status_code=409, detail="Initial admin already configured; use /api/auth/login")
    try:
        user = store.create_user(
            username=payload.username,
            password=payload.password,
            role="admin",
            allowed_apps=["*"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    token = store.issue_token(user)
    return AuthTokenResponse(access_token=token, user=AuthUserView(**user))


@router.post("/auth/login", response_model=AuthTokenResponse)
def auth_login(payload: AuthLoginRequest) -> AuthTokenResponse:
    store = get_auth_store()
    user = store.authenticate(payload.username, payload.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = store.issue_token(user)
    return AuthTokenResponse(access_token=token, user=AuthUserView(**user))


@router.get("/auth/users", response_model=List[AuthUserView])
def auth_list_users(_: Dict[str, Any] = Depends(require_role("admin"))) -> List[AuthUserView]:
    return [AuthUserView(**u) for u in get_auth_store().list_users()]


@router.post("/auth/users", response_model=AuthUserView, status_code=201)
def auth_create_user(
    payload: AuthUserCreateRequest,
    _: Dict[str, Any] = Depends(require_role("admin")),
) -> AuthUserView:
    try:
        user = get_auth_store().create_user(
            username=payload.username,
            password=payload.password,
            role=payload.role,
            allowed_apps=payload.allowed_apps,
        )
        return AuthUserView(**user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/auth/users/{username}")
def auth_delete_user(
    username: str,
    principal: Dict[str, Any] = Depends(require_role("admin")),
) -> Dict[str, Any]:
    if principal.get("sub") == username.strip().lower():
        raise HTTPException(status_code=400, detail="Cannot delete your own active admin account")
    deleted = get_auth_store().delete_user(username)
    if not deleted:
        raise HTTPException(status_code=404, detail="User not found")
    return {"deleted": username}


@router.post("/demo/bootstrap", response_model=VaultSummary)
def bootstrap_demo_vault(
    _: Dict[str, Any] = Depends(require_role("admin")),
) -> VaultSummary:
    """
    Create and index the built-in sample legacy Java/Spring banking application
    (`sample_legacy_app/`) into an isolated `demo-bank-settlement` vault so users
    can evaluate LegacyLens AI without needing their own legacy codebase.
    """
    demo_id = "demo-bank-settlement"
    sample_root = PROJECT_ROOT / "sample_legacy_app"
    src_dir = sample_root / "src"
    docs_dir = sample_root / "docs"
    if not src_dir.exists():
        raise HTTPException(status_code=404, detail="sample_legacy_app/src not found in workspace")

    try:
        vault = vault_manager.get_vault(demo_id)
    except VaultNotFoundError:
        vault = vault_manager.create_vault(
            VaultCreateRequest(
                app_id=demo_id,
                name="Demo Core Settlement (Java/Spring)",
                description="Built-in legacy banking settlement service for testing LegacyLens AI.",
                primary_language="java",
                source_path=str(src_dir),
                docs_path=str(docs_dir) if docs_dir.exists() else None,
                strict_local_only=True,
            )
        )

    index_application_vault(
        vault_manager=vault_manager,
        app_id=demo_id,
        source_path=str(src_dir),
        docs_path=str(docs_dir) if docs_dir.exists() else None,
        force_reindex=False,
    )

    store = vault_manager.get_store(demo_id)
    if not store.list_bug_memory():
        save_bug_fix(
            store,
            BugMemoryCreate(
                title="NullPointerException when ISO-8583 bridge omits currencyCode",
                error_signature='java.lang.NullPointerException: Cannot invoke "String.trim()" because "currencyCode" is null',
                stack_trace=(
                    'java.lang.NullPointerException: Cannot invoke "String.trim()" because "currencyCode" is null\n'
                    "\tat com.bank.payments.service.SettlementBatchService.processSettlement(SettlementBatchService.java:18)\n"
                    "\tat com.bank.payments.controller.SettlementController.submitWire(SettlementController.java:30)"
                ),
                root_cause="Upstream ISO-8583 bridge omits field 49 (currencyCode) on domestic USD batch legs.",
                fix_summary=(
                    "Default currencyCode to 'USD' when currencyCode == null || currencyCode.isBlank() "
                    "before calling .trim().toUpperCase()."
                ),
                fix_diff=(
                    "- String normalizedCurrency = currencyCode.trim().toUpperCase();\n"
                    "+ String normalizedCurrency = (currencyCode == null || currencyCode.isBlank())\n"
                    "+     ? \"USD\" : currencyCode.trim().toUpperCase();"
                ),
                affected_files=["src/com/bank/payments/service/SettlementBatchService.java"],
                tags=["java", "null-pointer", "iso-8583"],
                verified=True,
                ticket_ref="BANK-1042",
            ),
        )

    return vault_manager.get_vault(demo_id)


@router.get("/settings", response_model=RuntimeSettingsView)
def get_settings(_: Dict[str, Any] = Depends(get_current_principal)) -> RuntimeSettingsView:
    return _runtime_settings_view()


@router.patch("/settings", response_model=RuntimeSettingsView)
def update_settings(
    payload: PrivacySettingsUpdate,
    _: Dict[str, Any] = Depends(require_role("admin")),
) -> RuntimeSettingsView:
    if payload.redaction_enabled is not None:
        settings.redaction_enabled = payload.redaction_enabled
    if payload.strict_local_only is not None:
        settings.strict_local_only = payload.strict_local_only
    if payload.auth_enabled is not None:
        if payload.auth_enabled and not get_auth_store().has_users():
            raise HTTPException(
                status_code=400,
                detail="Create an initial admin user via /api/auth/setup before enabling RBAC authentication.",
            )
        settings.auth_enabled = payload.auth_enabled
    if payload.llm_provider is not None:
        settings.llm_provider = payload.llm_provider
    if payload.llm_model is not None:
        settings.llm_model = payload.llm_model
    if payload.vision_model is not None:
        settings.vision_model = payload.vision_model
    if payload.ollama_base_url is not None:
        settings.ollama_base_url = payload.ollama_base_url
    if payload.embedding_provider is not None:
        settings.embedding_provider = payload.embedding_provider
    return _runtime_settings_view()


# ---- Application Vaults (strict per-app isolation) ----

@router.get("/vaults", response_model=List[VaultSummary])
def list_vaults(principal: Dict[str, Any] = Depends(get_current_principal)) -> List[VaultSummary]:
    all_vaults = vault_manager.list_vaults()
    if principal.get("role") == "admin" or "*" in (principal.get("allowed_apps") or []):
        return all_vaults
    allowed = set(principal.get("allowed_apps") or [])
    return [v for v in all_vaults if v.app_id in allowed]


@router.post("/vaults", response_model=VaultSummary, status_code=201)
def create_vault(
    payload: VaultCreateRequest,
    _: Dict[str, Any] = Depends(require_role("admin")),
) -> VaultSummary:
    try:
        return vault_manager.create_vault(payload)
    except VaultAlreadyExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/vaults/{app_id}", response_model=VaultSummary)
def get_vault(
    app_id: str,
    principal: Dict[str, Any] = Depends(get_current_principal),
) -> VaultSummary:
    ensure_vault_access(principal, app_id)
    try:
        return vault_manager.get_vault(app_id)
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/vaults/{app_id}")
def delete_vault(
    app_id: str,
    _: Dict[str, Any] = Depends(require_role("admin")),
) -> Dict[str, str]:
    try:
        vault_manager.delete_vault(app_id)
        return {"deleted": app_id}
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---- Code & Documentation Ingestion ----

@router.post("/vaults/{app_id}/ingest", response_model=IngestResult)
def ingest_vault(
    app_id: str,
    payload: IngestRequest,
    principal: Dict[str, Any] = Depends(require_role("admin", "engineer")),
) -> IngestResult:
    ensure_vault_access(principal, app_id)
    try:
        return index_application_vault(
            vault_manager=vault_manager,
            app_id=app_id,
            source_path=payload.source_path,
            docs_path=payload.docs_path,
            force_reindex=payload.force_reindex,
        )
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/vaults/{app_id}/files")
def list_vault_files(
    app_id: str,
    limit: int = Query(500, ge=1, le=2000),
    principal: Dict[str, Any] = Depends(get_current_principal),
) -> List[Dict[str, Any]]:
    ensure_vault_access(principal, app_id)
    try:
        store = vault_manager.get_store(app_id)
        return store.list_files(limit=limit)
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/vaults/{app_id}/search", response_model=List[CodeCitation])
def search_vault(
    app_id: str,
    q: str = Query(..., min_length=1),
    top_k: int = Query(8, ge=1, le=25),
    principal: Dict[str, Any] = Depends(get_current_principal),
) -> List[CodeCitation]:
    ensure_vault_access(principal, app_id)
    try:
        store = vault_manager.get_store(app_id)
        return store.hybrid_search_chunks(q, top_k=top_k)
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---- Bug Fix Memory ----

@router.get("/vaults/{app_id}/bugs", response_model=List[BugMemoryItem])
def list_bugs(
    app_id: str,
    q: str = "",
    principal: Dict[str, Any] = Depends(get_current_principal),
) -> List[BugMemoryItem]:
    ensure_vault_access(principal, app_id)
    try:
        store = vault_manager.get_store(app_id)
        return store.list_bug_memory(query=q)
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/vaults/{app_id}/bugs", response_model=BugMemoryItem, status_code=201)
def create_bug(
    app_id: str,
    payload: BugMemoryCreate,
    principal: Dict[str, Any] = Depends(require_role("admin", "engineer")),
) -> BugMemoryItem:
    ensure_vault_access(principal, app_id)
    try:
        store = vault_manager.get_store(app_id)
        return save_bug_fix(store, payload)
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/vaults/{app_id}/bugs/{bug_id}")
def delete_bug(
    app_id: str,
    bug_id: int,
    principal: Dict[str, Any] = Depends(require_role("admin", "engineer")),
) -> Dict[str, Any]:
    ensure_vault_access(principal, app_id)
    try:
        store = vault_manager.get_store(app_id)
        deleted = store.delete_bug_memory(bug_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Bug memory entry not found")
        return {"deleted": bug_id}
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---- Multimodal Triage (JSON + Multipart File Upload) ----

@router.post("/vaults/{app_id}/triage", response_model=TriageResponse)
def triage_json(
    app_id: str,
    payload: TriageRequest,
    principal: Dict[str, Any] = Depends(require_role("admin", "engineer")),
) -> TriageResponse:
    ensure_vault_access(principal, app_id)
    try:
        return run_triage(vault_manager, app_id, payload)
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/vaults/{app_id}/triage/upload", response_model=TriageResponse)
async def triage_upload(
    app_id: str,
    file: UploadFile = File(...),
    input_mode: str = Form("log_file"),
    extra_context: str = Form(""),
    llm_provider: Optional[str] = Form(None),
    llm_model: Optional[str] = Form(None),
    redact_pii: bool = Form(True),
    principal: Dict[str, Any] = Depends(require_role("admin", "engineer")),
) -> TriageResponse:
    ensure_vault_access(principal, app_id)
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    if input_mode == "screenshot":
        mime = file.content_type or "image/png"
        b64 = base64.b64encode(raw).decode("ascii")
        content = f"data:{mime};base64,{b64}"
    else:
        content = raw.decode("utf-8", errors="replace")

    req = TriageRequest(
        input_mode=input_mode,  # type: ignore[arg-type]
        content=content,
        filename=file.filename,
        extra_context=extra_context,
        llm_provider=llm_provider,  # type: ignore[arg-type]
        llm_model=llm_model,
        redact_pii=redact_pii,
    )
    try:
        return run_triage(vault_manager, app_id, req)
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/vaults/{app_id}/audit")
def get_audit_log(
    app_id: str,
    limit: int = Query(100, ge=1, le=500),
    principal: Dict[str, Any] = Depends(get_current_principal),
) -> List[Dict[str, Any]]:
    ensure_vault_access(principal, app_id)
    try:
        store = vault_manager.get_store(app_id)
        return store.read_audit(limit=limit)
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
