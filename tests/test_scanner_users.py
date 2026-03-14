"""Backend tests for Scanner Users CRUD and authentication"""
import pytest
import requests
import os
import uuid
import base64
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / '.env')

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'TAYTANTOS')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'sientelamusica2025@')


def admin_headers():
    credentials = base64.b64encode(f"{ADMIN_USERNAME}:{ADMIN_PASSWORD}".encode()).decode()
    return {"Authorization": f"Basic {credentials}", "Content-Type": "application/json"}


# ─── Admin Login Tests ─────────────────────────────────────────────────────────

class TestAdminLogin:
    def test_admin_login_new_credentials(self):
        """Admin can login with TAYTANTOS/sientelamusica2025@"""
        response = requests.post(f"{BASE_URL}/api/admin/login", json={
            "username": ADMIN_USERNAME,
            "password": ADMIN_PASSWORD
        })
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["is_admin"] is True

    def test_admin_login_wrong_credentials(self):
        """Wrong credentials return 401"""
        response = requests.post(f"{BASE_URL}/api/admin/login", json={
            "username": "wronguser",
            "password": "wrongpass"
        })
        assert response.status_code == 401

    def test_old_credentials_rejected(self):
        """Old credentials admin/taytantos2025 should fail (new creds required)"""
        response = requests.post(f"{BASE_URL}/api/admin/login", json={
            "username": "admin",
            "password": "taytantos2025"
        })
        assert response.status_code == 401


# ─── Scanner Users CRUD ────────────────────────────────────────────────────────

class TestScannerUsersCRUD:
    def test_get_scanner_users_requires_auth(self):
        """GET /api/admin/scanner-users requires Basic Auth"""
        response = requests.get(f"{BASE_URL}/api/admin/scanner-users")
        assert response.status_code == 401

    def test_get_scanner_users_with_admin_auth(self):
        """GET /api/admin/scanner-users returns list with admin auth"""
        response = requests.get(f"{BASE_URL}/api/admin/scanner-users", headers=admin_headers())
        assert response.status_code == 200
        assert isinstance(response.json(), list)

    def test_create_scanner_user(self):
        """POST /api/admin/scanner-users creates a new user"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        response = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username,
            "password": "puerta123",
            "nombre": f"TEST Portero {username}"
        }, headers=admin_headers())
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["user"]["username"] == username
        user_id = data["user"]["id"]

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())

    def test_create_scanner_user_persists_in_db(self):
        """Created scanner user appears in GET list"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username,
            "password": "puerta123",
            "nombre": "TEST Portero Persist"
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Verify in list
        list_res = requests.get(f"{BASE_URL}/api/admin/scanner-users", headers=admin_headers())
        users = list_res.json()
        usernames = [u["username"] for u in users]
        assert username in usernames

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())

    def test_create_duplicate_username_fails(self):
        """Cannot create two users with same username"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        headers = admin_headers()

        # Create first user
        res1 = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username, "password": "puerta123", "nombre": "TEST Portero 1"
        }, headers=headers)
        user_id = res1.json()["user"]["id"]

        # Try duplicate
        res2 = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username, "password": "puerta456", "nombre": "TEST Portero 2"
        }, headers=headers)
        assert res2.status_code == 400

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=headers)

    def test_update_scanner_user(self):
        """PUT /api/admin/scanner-users/{id} updates user fields"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username, "password": "puerta123", "nombre": "TEST Portero Original"
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Update nombre
        update_res = requests.put(f"{BASE_URL}/api/admin/scanner-users/{user_id}", json={
            "nombre": "TEST Portero Updated"
        }, headers=admin_headers())
        assert update_res.status_code == 200
        assert update_res.json()["user"]["nombre"] == "TEST Portero Updated"

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())

    def test_update_scanner_user_activo(self):
        """Can deactivate a scanner user"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username, "password": "puerta123", "nombre": "TEST Portero Active"
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Deactivate
        update_res = requests.put(f"{BASE_URL}/api/admin/scanner-users/{user_id}", json={
            "activo": False
        }, headers=admin_headers())
        assert update_res.status_code == 200
        assert update_res.json()["user"]["activo"] is False

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())

    def test_delete_scanner_user(self):
        """DELETE /api/admin/scanner-users/{id} removes the user"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username, "password": "puerta123", "nombre": "TEST Portero Delete"
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Delete
        del_res = requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())
        assert del_res.status_code == 200
        assert del_res.json()["success"] is True

        # Verify gone from list
        list_res = requests.get(f"{BASE_URL}/api/admin/scanner-users", headers=admin_headers())
        users = list_res.json()
        ids = [u["id"] for u in users]
        assert user_id not in ids

    def test_delete_nonexistent_user_returns_404(self):
        """DELETE on non-existent user returns 404"""
        response = requests.delete(
            f"{BASE_URL}/api/admin/scanner-users/{uuid.uuid4()}",
            headers=admin_headers()
        )
        assert response.status_code == 404


# ─── Scanner User Login ────────────────────────────────────────────────────────

class TestScannerUserLogin:
    def test_scanner_user_can_login(self):
        """Active scanner user can login via /api/admin/login with is_admin=False"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username, "password": "puerta123", "nombre": "TEST Portero Login"
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Login as scanner user
        login_res = requests.post(f"{BASE_URL}/api/admin/login", json={
            "username": username,
            "password": "puerta123"
        })
        assert login_res.status_code == 200
        data = login_res.json()
        assert data["success"] is True
        assert data["is_admin"] is False

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())

    def test_inactive_scanner_user_cannot_login(self):
        """Inactive scanner user login fails"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username, "password": "puerta123", "nombre": "TEST Portero Inactive"
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Deactivate
        requests.put(f"{BASE_URL}/api/admin/scanner-users/{user_id}", json={"activo": False}, headers=admin_headers())

        # Try login
        login_res = requests.post(f"{BASE_URL}/api/admin/login", json={
            "username": username, "password": "puerta123"
        })
        assert login_res.status_code == 401

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())

    def test_scanner_users_not_exposed_without_password_hash(self):
        """GET scanner users list does not return password_hash"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username, "password": "puerta123", "nombre": "TEST Portero Security"
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Get list
        list_res = requests.get(f"{BASE_URL}/api/admin/scanner-users", headers=admin_headers())
        users = list_res.json()
        user = next((u for u in users if u["id"] == user_id), None)
        assert user is not None
        assert "password_hash" not in user
        assert "password" not in user

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())
