"""Backend tests for Scanner Users email field and extended update functionality"""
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


class TestScannerUsersEmailField:
    """Tests for the email field in scanner users"""

    def test_create_scanner_user_with_email(self):
        """POST /api/admin/scanner-users can include email field"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        email = f"{username}@test.com"
        response = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username,
            "password": "puerta123",
            "nombre": f"TEST Portero Email",
            "email": email
        }, headers=admin_headers())
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["user"]["email"] == email
        user_id = data["user"]["id"]

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())

    def test_create_scanner_user_without_email(self):
        """Scanner user can be created without email (defaults to empty)"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        response = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username,
            "password": "puerta123",
            "nombre": "TEST Portero No Email"
        }, headers=admin_headers())
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        # email should be empty string or not present
        user_id = data["user"]["id"]

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())

    def test_update_scanner_user_email(self):
        """PUT /api/admin/scanner-users/{id} can update email field"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username,
            "password": "puerta123",
            "nombre": "TEST Portero Email Update",
            "email": ""
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Update email
        update_res = requests.put(f"{BASE_URL}/api/admin/scanner-users/{user_id}", json={
            "email": "updated@test.com"
        }, headers=admin_headers())
        assert update_res.status_code == 200
        assert update_res.json()["user"]["email"] == "updated@test.com"

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())

    def test_update_scanner_user_clear_email(self):
        """Can clear scanner user email by setting to empty string"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username,
            "password": "puerta123",
            "nombre": "TEST Portero Clear Email",
            "email": "initial@test.com"
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Clear email
        update_res = requests.put(f"{BASE_URL}/api/admin/scanner-users/{user_id}", json={
            "email": ""
        }, headers=admin_headers())
        assert update_res.status_code == 200
        assert update_res.json()["user"]["email"] == ""

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())


class TestScannerUsersUsernameUpdate:
    """Tests for username update functionality in scanner users"""

    def test_update_scanner_user_username(self):
        """PUT /api/admin/scanner-users/{id} can update username"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        new_username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username,
            "password": "puerta123",
            "nombre": "TEST Portero Username Update"
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Update username
        update_res = requests.put(f"{BASE_URL}/api/admin/scanner-users/{user_id}", json={
            "username": new_username
        }, headers=admin_headers())
        assert update_res.status_code == 200
        assert update_res.json()["user"]["username"] == new_username

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())

    def test_update_scanner_user_duplicate_username_fails(self):
        """PUT cannot update username to an existing username"""
        headers = admin_headers()
        
        # Create two users
        username1 = f"portero_{uuid.uuid4().hex[:6]}"
        username2 = f"portero_{uuid.uuid4().hex[:6]}"
        
        res1 = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username1, "password": "puerta123", "nombre": "Portero 1"
        }, headers=headers)
        user_id1 = res1.json()["user"]["id"]
        
        res2 = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username2, "password": "puerta456", "nombre": "Portero 2"
        }, headers=headers)
        user_id2 = res2.json()["user"]["id"]

        # Try to change username2 to username1
        update_res = requests.put(f"{BASE_URL}/api/admin/scanner-users/{user_id2}", json={
            "username": username1
        }, headers=headers)
        assert update_res.status_code == 400
        assert "ya existe" in update_res.json().get("detail", "")

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id1}", headers=headers)
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id2}", headers=headers)


class TestScannerUsersFullUpdate:
    """Tests for updating all fields of scanner user at once"""

    def test_update_scanner_user_all_fields(self):
        """PUT /api/admin/scanner-users/{id} can update all fields at once"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username,
            "password": "puerta123",
            "nombre": "Original Name",
            "email": "original@test.com"
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        new_username = f"portero_{uuid.uuid4().hex[:6]}"
        # Update all fields
        update_res = requests.put(f"{BASE_URL}/api/admin/scanner-users/{user_id}", json={
            "username": new_username,
            "password": "newpassword456",
            "nombre": "Updated Name",
            "email": "updated@test.com",
            "activo": True
        }, headers=admin_headers())
        assert update_res.status_code == 200
        user = update_res.json()["user"]
        assert user["username"] == new_username
        assert user["nombre"] == "Updated Name"
        assert user["email"] == "updated@test.com"
        assert user["activo"] is True

        # Verify new password works
        login_res = requests.post(f"{BASE_URL}/api/admin/login", json={
            "username": new_username,
            "password": "newpassword456"
        })
        assert login_res.status_code == 200
        assert login_res.json()["success"] is True

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())

    def test_update_scanner_user_password_login_works(self):
        """After updating password, login works with new password"""
        username = f"portero_{uuid.uuid4().hex[:6]}"
        create_res = requests.post(f"{BASE_URL}/api/admin/scanner-users", json={
            "username": username,
            "password": "oldpassword123",
            "nombre": "TEST Password Change"
        }, headers=admin_headers())
        user_id = create_res.json()["user"]["id"]

        # Update password
        update_res = requests.put(f"{BASE_URL}/api/admin/scanner-users/{user_id}", json={
            "password": "newpassword456"
        }, headers=admin_headers())
        assert update_res.status_code == 200

        # Old password should fail
        login_old = requests.post(f"{BASE_URL}/api/admin/login", json={
            "username": username,
            "password": "oldpassword123"
        })
        assert login_old.status_code == 401

        # New password should work
        login_new = requests.post(f"{BASE_URL}/api/admin/login", json={
            "username": username,
            "password": "newpassword456"
        })
        assert login_new.status_code == 200
        assert login_new.json()["success"] is True

        # Cleanup
        requests.delete(f"{BASE_URL}/api/admin/scanner-users/{user_id}", headers=admin_headers())
