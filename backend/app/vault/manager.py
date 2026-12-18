from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from app.config import settings
from app.models import VaultCreateRequest, VaultSummary
from app.vault.store import AppVaultStore


class VaultNotFoundError(KeyError):
    pass


class VaultAlreadyExistsError(ValueError):
    pass


class VaultManager:
    """
    Manages isolated application vaults under `settings.vaults_path`.
    Guarantees strict single-application boundaries: every read/write/search
    must resolve an explicit `app_id` vault directory.
    """

    def __init__(self, vaults_root: Optional[Path] = None) -> None:
        self.vaults_root = (vaults_root or settings.vaults_path).resolve()
        self.vaults_root.mkdir(parents=True, exist_ok=True)
        self._stores: Dict[str, AppVaultStore] = {}

    def _vault_dir(self, app_id: str) -> Path:
        safe_id = app_id.strip()
        if not safe_id or "/" in safe_id or "\\" in safe_id or ".." in safe_id:
            raise ValueError("Invalid app_id")
        return self.vaults_root / safe_id

    def _manifest_path(self, app_id: str) -> Path:
        return self._vault_dir(app_id) / "manifest.json"

    def create_vault(self, req: VaultCreateRequest) -> VaultSummary:
        vdir = self._vault_dir(req.app_id)
        mpath = self._manifest_path(req.app_id)
        if mpath.exists():
            raise VaultAlreadyExistsError(f"Vault '{req.app_id}' already exists")

        now = datetime.now(timezone.utc).isoformat()
        vdir.mkdir(parents=True, exist_ok=True)
        manifest = {
            "app_id": req.app_id,
            "name": req.name,
            "description": req.description,
            "primary_language": req.primary_language,
            "source_path": req.source_path,
            "docs_path": req.docs_path,
            "strict_local_only": req.strict_local_only,
            "created_at": now,
            "last_indexed_at": None,
        }
        mpath.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        store = self.get_store(req.app_id)
        store.append_audit(
            "vault_created",
            {
                "app_id": req.app_id,
                "strict_local_only": req.strict_local_only,
                "primary_language": req.primary_language,
            },
        )
        return self.get_vault(req.app_id)

    def get_manifest(self, app_id: str) -> Dict:
        mpath = self._manifest_path(app_id)
        if not mpath.exists():
            raise VaultNotFoundError(f"Vault '{app_id}' does not exist")
        return json.loads(mpath.read_text(encoding="utf-8"))

    def update_manifest(self, app_id: str, updates: Dict) -> Dict:
        manifest = self.get_manifest(app_id)
        manifest.update(updates)
        self._manifest_path(app_id).write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        if "strict_local_only" in updates and app_id in self._stores:
            self._stores[app_id].strict_local_only = bool(updates["strict_local_only"])
        return manifest

    def get_store(self, app_id: str) -> AppVaultStore:
        manifest = self.get_manifest(app_id)
        if app_id not in self._stores:
            self._stores[app_id] = AppVaultStore(
                self._vault_dir(app_id),
                strict_local_only=bool(manifest.get("strict_local_only", False)),
            )
        return self._stores[app_id]

    def get_vault(self, app_id: str) -> VaultSummary:
        manifest = self.get_manifest(app_id)
        store = self.get_store(app_id)
        stats = store.get_stats()
        return VaultSummary(
            app_id=manifest["app_id"],
            name=manifest["name"],
            description=manifest.get("description", ""),
            primary_language=manifest.get("primary_language", "java"),
            source_path=manifest.get("source_path"),
            docs_path=manifest.get("docs_path"),
            strict_local_only=bool(manifest.get("strict_local_only", False)),
            created_at=manifest["created_at"],
            last_indexed_at=manifest.get("last_indexed_at"),
            chunk_count=stats["chunk_count"],
            file_count=stats["file_count"],
            bug_count=stats["bug_count"],
        )

    def list_vaults(self) -> List[VaultSummary]:
        summaries: List[VaultSummary] = []
        for entry in sorted(self.vaults_root.iterdir()):
            if entry.is_dir() and (entry / "manifest.json").exists():
                summaries.append(self.get_vault(entry.name))
        return summaries

    def delete_vault(self, app_id: str) -> None:
        vdir = self._vault_dir(app_id)
        if not vdir.exists():
            raise VaultNotFoundError(f"Vault '{app_id}' does not exist")
        self._stores.pop(app_id, None)
        shutil.rmtree(vdir)
