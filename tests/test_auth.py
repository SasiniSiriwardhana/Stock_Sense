"""Integration tests for authentication, JWT validation, profile updates, and RBAC."""

from fastapi.testclient import TestClient


def test_first_user_is_admin_and_second_is_staff(client: TestClient) -> None:
    """Fresh deployments promote only the very first registered user to Admin."""
    first = client.post(
        "/api/v1/auth/register",
        json={"full_name": "First User", "email": "first@example.com", "password": "Password123!"},
    )
    assert first.status_code == 201
    assert first.json()["user"]["role"] == "admin"

    second = client.post(
        "/api/v1/auth/register",
        json={"full_name": "Second User", "email": "second@example.com", "password": "Password123!"},
    )
    assert second.status_code == 201
    assert second.json()["user"]["role"] == "staff"


def test_duplicate_email_registration_rejected(client: TestClient, admin_headers: dict) -> None:
    """Email addresses must remain unique across case variations."""
    _ = admin_headers
    resp = client.post(
        "/api/v1/auth/register",
        json={"full_name": "Duplicate", "email": "ADMIN@stocksense.org", "password": "Password123!"},
    )
    assert resp.status_code == 409


def test_login_and_invalid_password(client: TestClient, admin_headers: dict) -> None:
    """Valid credentials return JWT tokens; wrong passwords fail with 401."""
    _ = admin_headers
    good = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@stocksense.org", "password": "StrongPassword123!"},
    )
    assert good.status_code == 200
    assert "access_token" in good.json()

    bad = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@stocksense.org", "password": "WrongPassword!"},
    )
    assert bad.status_code == 401


def test_protected_routes_reject_unauthenticated_and_enforce_rbac(
    client: TestClient,
    admin_headers: dict,
    staff_headers: dict,
) -> None:
    """Anonymous callers receive 401 and Staff callers cannot access Admin APIs."""
    # Clear HttpOnly cookies left behind by fixture registrations on the shared TestClient
    client.cookies.clear()
    assert client.get("/api/v1/products").status_code == 401
    assert client.get("/api/v1/users").status_code == 401

    assert client.get("/api/v1/users", headers=staff_headers).status_code == 403
    assert client.post("/api/v1/categories", json={"name": "Blocked"}, headers=staff_headers).status_code == 403
    assert client.get("/api/v1/reports/inventory", headers=staff_headers).status_code == 403
    assert client.get("/api/v1/forecasts", headers=staff_headers).status_code == 403

    # Admin succeeds on privileged endpoints
    assert client.get("/api/v1/users", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/reports/inventory", headers=admin_headers).status_code == 200


def test_token_refresh_and_password_change(client: TestClient, admin_headers: dict) -> None:
    """Refresh tokens rotate access credentials and password changes revoke old password."""
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@stocksense.org", "password": "StrongPassword123!"},
    )
    refresh_token = login.json()["refresh_token"]

    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert rotated.status_code == 200
    assert rotated.json()["access_token"]

    # Refresh tokens must not work as bearer access tokens
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {refresh_token}"},
    ).status_code == 401

    change = client.post(
        "/api/v1/users/me/change-password",
        json={"current_password": "StrongPassword123!", "new_password": "NewStrongPassword456!"},
        headers=admin_headers,
    )
    assert change.status_code == 200

    old_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@stocksense.org", "password": "StrongPassword123!"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@stocksense.org", "password": "NewStrongPassword456!"},
    )
    assert new_login.status_code == 200
