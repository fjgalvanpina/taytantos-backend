"""Backend tests for Admin Users CRUD including PUT endpoint for editing"""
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


# ─── Admin Users CRUD Tests ─────────────────────────────────────────────────────

class TestAdminUsersCRUD:
    def test_get_admin_users_requires_auth(self):
        """GET /api/admin/admin-users requires Basic Auth"""
        response = requests.get(f"{BASE_URL}/api/admin/admin-users")
        assert response.status_code == 401

    def test_get_admin_users_with_admin_auth(self):
        """GET /api/admin/admin-users returns list with admin auth"""
        response = requests.get(f"{BASE_URL}/api/admin/admin-users", headers=admin_headers())
        assert response.status_code == 200
        assert isinstance(response.json(), list)

    def test_create_admin_user(self):
        """POST /api/admin/admin-users creates a new admin user"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        response = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username,
            "password": "admin123test",
            "nombre": f"TEST Admin {username}",
            "email": f"{username}@test.com"
        }, headers=admin_headers())
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["user"]["username"] == username
        assert data["user"]["email"] == f"{username}@test.com"
        user_id = data["user"]["id"]

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=admin_headers())

    def test_create_admin_user_persists_in_db(self):
        """Created admin user appears in GET list"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username,
            "password": "admin123test",
            "nombre": "TEST Admin Persist",
            "email": ""
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Verify in list via GET
        list_res = requests.get(f"{BASE_URL}/api/admin/admin-users", headers=admin_headers())
        users = list_res.json()
        usernames = [u["username"] for u in users]
        assert username in usernames

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=admin_headers())

    def test_create_duplicate_admin_username_fails(self):
        """Cannot create two admin users with same username"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        headers = admin_headers()

        # Create first user
        res1 = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username, "password": "admin123", "nombre": "TEST Admin 1", "email": ""
        }, headers=headers)
        user_id = res1.json()["user"]["id"]

        # Try duplicate
        res2 = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username, "password": "admin456", "nombre": "TEST Admin 2", "email": ""
        }, headers=headers)
        assert res2.status_code == 400
        assert "ya existe" in res2.json().get("detail", "")

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=headers)


# ─── Admin Users PUT/Update Tests (New Feature) ─────────────────────────────────

class TestAdminUsersPUT:
    def test_update_admin_user_nombre(self):
        """PUT /api/admin/admin-users/{id} updates nombre field"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username, "password": "admin123", "nombre": "TEST Admin Original", "email": ""
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Update nombre
        update_res = requests.put(f"{BASE_URL}/api/admin/admin-users/{user_id}", json={
            "nombre": "TEST Admin Updated"
        }, headers=admin_headers())
        assert update_res.status_code == 200
        assert update_res.json()["user"]["nombre"] == "TEST Admin Updated"

        # Verify via GET
        list_res = requests.get(f"{BASE_URL}/api/admin/admin-users", headers=admin_headers())
        user = next((u for u in list_res.json() if u["id"] == user_id), None)
        assert user["nombre"] == "TEST Admin Updated"

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=admin_headers())

    def test_update_admin_user_username(self):
        """PUT /api/admin/admin-users/{id} can update username"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        new_username = f"admin_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username, "password": "admin123", "nombre": "TEST Admin", "email": ""
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Update username
        update_res = requests.put(f"{BASE_URL}/api/admin/admin-users/{user_id}", json={
            "username": new_username
        }, headers=admin_headers())
        assert update_res.status_code == 200
        assert update_res.json()["user"]["username"] == new_username

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=admin_headers())

    def test_update_admin_user_email(self):
        """PUT /api/admin/admin-users/{id} can update email field"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username, "password": "admin123", "nombre": "TEST Admin", "email": ""
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Update email
        update_res = requests.put(f"{BASE_URL}/api/admin/admin-users/{user_id}", json={
            "email": "newemail@test.com"
        }, headers=admin_headers())
        assert update_res.status_code == 200
        assert update_res.json()["user"]["email"] == "newemail@test.com"

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=admin_headers())

    def test_update_admin_user_password(self):
        """PUT /api/admin/admin-users/{id} can update password"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username, "password": "admin123", "nombre": "TEST Admin", "email": ""
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Update password
        update_res = requests.put(f"{BASE_URL}/api/admin/admin-users/{user_id}", json={
            "password": "newpassword456"
        }, headers=admin_headers())
        assert update_res.status_code == 200

        # Login with new password should work
        login_res = requests.post(f"{BASE_URL}/api/admin/login", json={
            "username": username,
            "password": "newpassword456"
        })
        assert login_res.status_code == 200
        assert login_res.json()["success"] is True

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=admin_headers())

    def test_update_admin_user_activo(self):
        """PUT /api/admin/admin-users/{id} can toggle activo status"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username, "password": "admin123", "nombre": "TEST Admin", "email": ""
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Deactivate
        update_res = requests.put(f"{BASE_URL}/api/admin/admin-users/{user_id}", json={
            "activo": False
        }, headers=admin_headers())
        assert update_res.status_code == 200
        assert update_res.json()["user"]["activo"] is False

        # Inactive admin should not be able to login
        login_res = requests.post(f"{BASE_URL}/api/admin/login", json={
            "username": username,
            "password": "admin123"
        })
        assert login_res.status_code == 401

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=admin_headers())

    def test_update_admin_user_multiple_fields(self):
        """PUT /api/admin/admin-users/{id} can update multiple fields at once"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username, "password": "admin123", "nombre": "TEST Admin", "email": ""
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        new_username = f"admin_{uuid.uuid4().hex[:6]}"
        # Update multiple fields
        update_res = requests.put(f"{BASE_URL}/api/admin/admin-users/{user_id}", json={
            "username": new_username,
            "nombre": "Updated Admin Name",
            "email": "multi@test.com",
            "activo": True
        }, headers=admin_headers())
        assert update_res.status_code == 200
        user = update_res.json()["user"]
        assert user["username"] == new_username
        assert user["nombre"] == "Updated Admin Name"
        assert user["email"] == "multi@test.com"
        assert user["activo"] is True

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=admin_headers())

    def test_update_admin_user_duplicate_username_fails(self):
        """PUT cannot update username to an existing username"""
        headers = admin_headers()
        
        # Create two admins
        username1 = f"admin_{uuid.uuid4().hex[:6]}"
        username2 = f"admin_{uuid.uuid4().hex[:6]}"
        
        res1 = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username1, "password": "admin123", "nombre": "Admin 1", "email": ""
        }, headers=headers)
        user_id1 = res1.json()["user"]["id"]
        
        res2 = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username2, "password": "admin456", "nombre": "Admin 2", "email": ""
        }, headers=headers)
        user_id2 = res2.json()["user"]["id"]

        # Try to change username2 to username1
        update_res = requests.put(f"{BASE_URL}/api/admin/admin-users/{user_id2}", json={
            "username": username1
        }, headers=headers)
        assert update_res.status_code == 400
        assert "ya existe" in update_res.json().get("detail", "")

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id1}", headers=headers)
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id2}", headers=headers)

    def test_update_nonexistent_admin_user_returns_404(self):
        """PUT on non-existent admin user returns 404"""
        response = requests.put(
            f"{BASE_URL}/api/admin/admin-users/{uuid.uuid4()}",
            json={"nombre": "Test"},
            headers=admin_headers()
        )
        assert response.status_code == 404


# ─── Admin Users DELETE Tests ───────────────────────────────────────────────────

class TestAdminUsersDelete:
    def test_delete_admin_user(self):
        """DELETE /api/admin/admin-users/{id} removes the user"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username, "password": "admin123", "nombre": "TEST Admin Delete", "email": ""
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Delete
        del_res = requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=admin_headers())
        assert del_res.status_code == 200
        assert del_res.json()["success"] is True

        # Verify gone from list
        list_res = requests.get(f"{BASE_URL}/api/admin/admin-users", headers=admin_headers())
        users = list_res.json()
        ids = [u["id"] for u in users]
        assert user_id not in ids

    def test_delete_nonexistent_admin_user_returns_404(self):
        """DELETE on non-existent admin user returns 404"""
        response = requests.delete(
            f"{BASE_URL}/api/admin/admin-users/{uuid.uuid4()}",
            headers=admin_headers()
        )
        assert response.status_code == 404


# ─── Admin User Login Tests ─────────────────────────────────────────────────────

class TestAdminUserLogin:
    def test_admin_user_can_login(self):
        """Active admin user can login via /api/admin/login with is_admin=True"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username, "password": "admin123test", "nombre": "TEST Admin Login", "email": ""
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Login as admin user
        login_res = requests.post(f"{BASE_URL}/api/admin/login", json={
            "username": username,
            "password": "admin123test"
        })
        assert login_res.status_code == 200
        data = login_res.json()
        assert data["success"] is True
        assert data["is_admin"] is True

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=admin_headers())

    def test_admin_users_not_exposed_without_password_hash(self):
        """GET admin users list does not return password_hash"""
        username = f"admin_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/admin-users", json={
            "username": username, "password": "admin123test", "nombre": "TEST Admin Security", "email": ""
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Get list
        list_res = requests.get(f"{BASE_URL}/api/admin/admin-users", headers=admin_headers())
        users = list_res.json()
        user = next((u for u in users if u["id"] == user_id), None)
        assert user is not None
        assert "password_hash" not in user
        assert "password" not in user

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/admin-users/{user_id}", headers=admin_headers())
