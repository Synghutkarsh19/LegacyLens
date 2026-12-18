from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api import routes
from app.auth import security
from app.config import settings
from app.main import app
from app.vault.manager import VaultManager


def test_rbac_auth_and_per_vault_isolation(tmp_path: Path, monkeypatch) -> None:
    vaults_root = tmp_path / "vaults"
    test_mgr = VaultManager(vaults_root=vaults_root)
    monkeypatch.setattr(routes, "vault_manager", test_mgr)
    monkeypatch.setattr(settings, "vaults_dir", str(vaults_root))
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(security, "_auth_store", None)

    client = TestClient(app)

    # 1. Unauthenticated request blocked
    assert client.get("/api/vaults").status_code == 401

    # 2. Initial admin setup succeeds once
    r = client.post("/api/auth/setup", json={"username": "admin", "password": "AdminPassword123"})
    assert r.status_code == 201
    admin_token = r.json()["access_token"]
    admin_hdr = {"Authorization": f"Bearer {admin_token}"}

    # Second setup must fail
    assert (
        client.post("/api/auth/setup", json={"username": "admin2", "password": "Password123"}).status_code
        == 409
    )

    # 3. Admin creates two isolated vaults
    assert (
        client.post("/api/vaults", json={"app_id": "bank-wire", "name": "Bank Wire"}, headers=admin_hdr).status_code
        == 201
    )
    assert (
        client.post("/api/vaults", json={"app_id": "retail-app", "name": "Retail App"}, headers=admin_hdr).status_code
        == 201
    )

    # 4. Admin creates engineer scoped ONLY to bank-wire, and a global viewer
    assert (
        client.post(
            "/api/auth/users",
            json={
                "username": "alice",
                "password": "Password123",
                "role": "engineer",
                "allowed_apps": ["bank-wire"],
            },
            headers=admin_hdr,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/auth/users",
            json={
                "username": "bob",
                "password": "Password123",
                "role": "viewer",
                "allowed_apps": ["*"],
            },
            headers=admin_hdr,
        ).status_code
        == 201
    )

    # 5. Engineer Alice sees only bank-wire, can triage bank-wire, blocked from retail-app and vault creation
    alice_token = client.post("/api/auth/login", json={"username": "alice", "password": "Password123"}).json()[
        "access_token"
    ]
    alice_hdr = {"Authorization": f"Bearer {alice_token}"}
    visible_ids = [v["app_id"] for v in client.get("/api/vaults", headers=alice_hdr).json()]
    assert visible_ids == ["bank-wire"]
    assert client.get("/api/vaults/retail-app", headers=alice_hdr).status_code == 403
    assert (
        client.post(
            "/api/vaults/bank-wire/triage",
            json={"input_mode": "text", "content": "NullPointerException", "llm_provider": "mock"},
            headers=alice_hdr,
        ).status_code
        == 200
    )
    assert client.post("/api/vaults", json={"app_id": "new-app", "name": "New"}, headers=alice_hdr).status_code == 403

    # 6. Viewer Bob can read vaults, blocked from mutating or triaging
    bob_token = client.post("/api/auth/login", json={"username": "bob", "password": "Password123"}).json()[
        "access_token"
    ]
    bob_hdr = {"Authorization": f"Bearer {bob_token}"}
    assert len(client.get("/api/vaults", headers=bob_hdr).json()) == 2
    assert (
        client.post(
            "/api/vaults/bank-wire/triage",
            json={"input_mode": "text", "content": "NullPointerException", "llm_provider": "mock"},
            headers=bob_hdr,
        ).status_code
        == 403
    )
