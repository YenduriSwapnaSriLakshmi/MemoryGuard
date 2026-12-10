"""Stage 1 verification tests: foundation, auth, RBAC, profile, and refresh/logout."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_endpoint(client: TestClient):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"


def test_patient_registration_login_profile_refresh_logout(client: TestClient):
    reg_resp = client.post(
        "/api/auth/register",
        json={
            "email": "new.patient@example.com",
            "password": "StrongPassword!123",
            "full_name": "Rohan Verma",
            "phone": "+1-555-010-2000",
        },
    )
    assert reg_resp.status_code == 201
    reg_data = reg_resp.json()
    assert reg_data["user"]["role"] == "patient"
    assert reg_data["access_token"]
    assert reg_data["refresh_token"]

    headers = {"Authorization": f"Bearer {reg_data['access_token']}"}
    me_resp = client.get("/api/auth/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "new.patient@example.com"

    prof_resp = client.put(
        "/api/auth/profile",
        headers=headers,
        json={"city": "Hyderabad", "preferred_communication": "Detailed explanations"},
    )
    assert prof_resp.status_code == 200
    assert prof_resp.json()["profile"]["city"] == "Hyderabad"

    # Refresh rotation
    ref_resp = client.post("/api/auth/refresh", json={"refresh_token": reg_data["refresh_token"]})
    assert ref_resp.status_code == 200
    new_refresh = ref_resp.json()["refresh_token"]
    assert new_refresh != reg_data["refresh_token"]

    # Old refresh token is revoked
    old_reuse = client.post("/api/auth/refresh", json={"refresh_token": reg_data["refresh_token"]})
    assert old_reuse.status_code == 401

    # Logout revokes active refresh token
    logout_resp = client.post(
        "/api/auth/logout",
        headers={"Authorization": f"Bearer {ref_resp.json()['access_token']}"},
        json={"refresh_token": new_refresh},
    )
    assert logout_resp.status_code == 200
    post_logout = client.post("/api/auth/refresh", json={"refresh_token": new_refresh})
    assert post_logout.status_code == 401


def test_rbac_blocks_patient_from_admin_endpoints(client: TestClient):
    login_resp = client.post(
        "/api/auth/login",
        json={"email": "patient.demo@memoryguard-synthetic.example", "password": "Patient@12345"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    admin_resp = client.post(
        "/api/admin/maintenance/cleanup-expired",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert admin_resp.status_code == 403
