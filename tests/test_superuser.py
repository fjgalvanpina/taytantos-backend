"""
Tests for Superuser Management API endpoints
"""
import pytest
import requests
import os
import hashlib
import time

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
ADMIN_USER = "TAYTANTOS"
ADMIN_PASS = "sientelamusica2025@"


class TestSuperuserGet:
    """Tests for GET /api/admin/superuser endpoint"""
    
    def test_get_superuser_with_auth(self):
        """GET /api/admin/superuser with valid admin credentials returns superuser data"""
        response = requests.get(
            f"{BASE_URL}/api/admin/superuser",
            auth=(ADMIN_USER, ADMIN_PASS)
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        data = response.json()
        assert "username" in data, "Response should contain username"
        assert "nombre" in data, "Response should contain nombre"
        assert "email" in data, "Response should contain email"
        # Password hash should NOT be exposed
        assert "password_hash" not in data, "password_hash should not be exposed"
    
    def test_get_superuser_without_auth(self):
        """GET /api/admin/superuser without credentials returns 401"""
        response = requests.get(f"{BASE_URL}/api/admin/superuser")
        assert response.status_code == 401, f"Expected 401, got {response.status_code}"
    
    def test_get_superuser_with_wrong_credentials(self):
        """GET /api/admin/superuser with wrong credentials returns 401"""
        response = requests.get(
            f"{BASE_URL}/api/admin/superuser",
            auth=("wrong_user", "wrong_pass")
        )
        assert response.status_code == 401, f"Expected 401, got {response.status_code}"


class TestSuperuserUpdate:
    """Tests for PUT /api/admin/superuser endpoint"""
    
    def test_update_superuser_nombre(self):
        """PUT /api/admin/superuser can update nombre"""
        test_nombre = f"Test Admin {int(time.time())}"
        
        # Update nombre
        response = requests.put(
            f"{BASE_URL}/api/admin/superuser",
            params={"nombre": test_nombre},
            auth=(ADMIN_USER, ADMIN_PASS)
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        data = response.json()
        assert data.get("success") == True, "Update should succeed"
        
        # Verify update
        verify_response = requests.get(
            f"{BASE_URL}/api/admin/superuser",
            auth=(ADMIN_USER, ADMIN_PASS)
        )
        assert verify_response.status_code == 200
        verify_data = verify_response.json()
        assert verify_data.get("nombre") == test_nombre, f"Nombre should be updated to {test_nombre}"
        
        # Reset to original
        requests.put(
            f"{BASE_URL}/api/admin/superuser",
            params={"nombre": "Administrador Principal"},
            auth=(ADMIN_USER, ADMIN_PASS)
        )
    
    def test_update_superuser_email(self):
        """PUT /api/admin/superuser can update email"""
        test_email = f"test_{int(time.time())}@example.com"
        
        # Update email
        response = requests.put(
            f"{BASE_URL}/api/admin/superuser",
            params={"email": test_email},
            auth=(ADMIN_USER, ADMIN_PASS)
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        # Verify update
        verify_response = requests.get(
            f"{BASE_URL}/api/admin/superuser",
            auth=(ADMIN_USER, ADMIN_PASS)
        )
        assert verify_response.status_code == 200
        verify_data = verify_response.json()
        assert verify_data.get("email") == test_email, f"Email should be updated to {test_email}"
        
        # Reset to original
        requests.put(
            f"{BASE_URL}/api/admin/superuser",
            params={"email": ""},
            auth=(ADMIN_USER, ADMIN_PASS)
        )
    
    def test_update_superuser_multiple_fields(self):
        """PUT /api/admin/superuser can update multiple fields at once"""
        test_nombre = f"Multi Test {int(time.time())}"
        test_email = f"multi_{int(time.time())}@example.com"
        
        response = requests.put(
            f"{BASE_URL}/api/admin/superuser",
            params={"nombre": test_nombre, "email": test_email},
            auth=(ADMIN_USER, ADMIN_PASS)
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        # Verify
        verify_response = requests.get(
            f"{BASE_URL}/api/admin/superuser",
            auth=(ADMIN_USER, ADMIN_PASS)
        )
        verify_data = verify_response.json()
        assert verify_data.get("nombre") == test_nombre
        assert verify_data.get("email") == test_email
        
        # Reset
        requests.put(
            f"{BASE_URL}/api/admin/superuser",
            params={"nombre": "Administrador Principal", "email": ""},
            auth=(ADMIN_USER, ADMIN_PASS)
        )
    
    def test_update_superuser_no_data_returns_400(self):
        """PUT /api/admin/superuser with no data returns 400"""
        response = requests.put(
            f"{BASE_URL}/api/admin/superuser",
            auth=(ADMIN_USER, ADMIN_PASS)
        )
        assert response.status_code == 400, f"Expected 400, got {response.status_code}: {response.text}"
        assert "No hay datos para actualizar" in response.json().get("detail", "")
    
    def test_update_superuser_without_auth(self):
        """PUT /api/admin/superuser without credentials returns 401"""
        response = requests.put(
            f"{BASE_URL}/api/admin/superuser",
            params={"nombre": "Hacker"}
        )
        assert response.status_code == 401, f"Expected 401, got {response.status_code}"
    
    def test_update_superuser_username(self):
        """PUT /api/admin/superuser can update username"""
        # Get original username
        orig_response = requests.get(
            f"{BASE_URL}/api/admin/superuser",
            auth=(ADMIN_USER, ADMIN_PASS)
        )
        original_username = orig_response.json().get("username")
        
        # Update username temporarily
        new_username = f"TESTUSER_{int(time.time())}"
        response = requests.put(
            f"{BASE_URL}/api/admin/superuser",
            params={"username": new_username},
            auth=(ADMIN_USER, ADMIN_PASS)
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        # Verify with NEW credentials (old ones should still work until password is changed)
        # But username has changed so use original password
        verify_response = requests.get(
            f"{BASE_URL}/api/admin/superuser",
            auth=(new_username, ADMIN_PASS)
        )
        assert verify_response.status_code == 200, f"Should be able to login with new username"
        
        # Reset username back to original
        requests.put(
            f"{BASE_URL}/api/admin/superuser",
            params={"username": original_username},
            auth=(new_username, ADMIN_PASS)
        )


class TestSuperuserAuthentication:
    """Tests for superuser authentication after credential changes"""
    
    def test_authentication_with_original_credentials(self):
        """Admin login endpoint works with original superuser credentials"""
        response = requests.post(
            f"{BASE_URL}/api/admin/login",
            json={"username": ADMIN_USER, "password": ADMIN_PASS}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        data = response.json()
        assert data.get("success") == True, "Login should succeed"
        assert data.get("is_admin") == True, "Should be identified as admin"
