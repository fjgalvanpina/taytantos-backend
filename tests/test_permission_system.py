"""
Tests for the Permission System - GET /api/admin/me endpoint
Tests is_superuser field for superuser vs additional admin users
"""
import pytest
import requests
import uuid
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

# Superuser credentials
SUPERUSER_USERNAME = "TAYTANTOS"
SUPERUSER_PASSWORD = "sientelamusica2025@"

@pytest.fixture
def superuser_auth():
    """Auth for superuser"""
    return (SUPERUSER_USERNAME, SUPERUSER_PASSWORD)

@pytest.fixture
def test_admin_user(superuser_auth):
    """Create a test admin user and clean up after"""
    unique_id = str(uuid.uuid4())[:8]
    admin_data = {
        "username": f"test_admin_me_{unique_id}",
        "password": "testpassword123",
        "nombre": f"Test Admin {unique_id}",
        "email": f"testadmin_{unique_id}@example.com"
    }
    
    # Create the admin user
    response = requests.post(
        f"{BASE_URL}/api/admin/admin-users",
        json=admin_data,
        auth=superuser_auth
    )
    assert response.status_code == 200, f"Failed to create admin user: {response.text}"
    
    user_data = response.json()
    admin_id = user_data["user"]["id"]
    
    yield {
        "id": admin_id,
        "username": admin_data["username"],
        "password": admin_data["password"],
        "nombre": admin_data["nombre"],
        "email": admin_data["email"]
    }
    
    # Cleanup
    requests.delete(
        f"{BASE_URL}/api/admin/admin-users/{admin_id}",
        auth=superuser_auth
    )


class TestGetAdminMe:
    """Tests for GET /api/admin/me endpoint"""
    
    def test_superuser_returns_is_superuser_true(self, superuser_auth):
        """GET /api/admin/me with superuser credentials returns is_superuser:true"""
        response = requests.get(
            f"{BASE_URL}/api/admin/me",
            auth=superuser_auth
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["username"] == SUPERUSER_USERNAME
        assert data["role"] == "superuser"
        assert data["is_superuser"] == True
    
    def test_additional_admin_returns_is_superuser_false(self, test_admin_user):
        """GET /api/admin/me with additional admin credentials returns is_superuser:false"""
        response = requests.get(
            f"{BASE_URL}/api/admin/me",
            auth=(test_admin_user["username"], test_admin_user["password"])
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["username"] == test_admin_user["username"]
        assert data["role"] == "admin"
        assert data["is_superuser"] == False
    
    def test_superuser_me_returns_nombre_and_email(self, superuser_auth):
        """GET /api/admin/me returns nombre and email fields"""
        response = requests.get(
            f"{BASE_URL}/api/admin/me",
            auth=superuser_auth
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert "nombre" in data
        assert "email" in data
        assert isinstance(data["nombre"], str)
        assert isinstance(data["email"], str)
    
    def test_additional_admin_me_returns_nombre_and_email(self, test_admin_user):
        """GET /api/admin/me for admin returns correct nombre and email"""
        response = requests.get(
            f"{BASE_URL}/api/admin/me",
            auth=(test_admin_user["username"], test_admin_user["password"])
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["nombre"] == test_admin_user["nombre"]
        assert data["email"] == test_admin_user["email"]
    
    def test_invalid_credentials_returns_401(self):
        """GET /api/admin/me with invalid credentials returns 401"""
        response = requests.get(
            f"{BASE_URL}/api/admin/me",
            auth=("invalid_user", "invalid_pass")
        )
        
        assert response.status_code == 401
    
    def test_no_credentials_returns_401(self):
        """GET /api/admin/me without credentials returns 401"""
        response = requests.get(f"{BASE_URL}/api/admin/me")
        
        assert response.status_code == 401


class TestAdminLoginEndpoint:
    """Tests for POST /api/admin/login verifying is_admin field"""
    
    def test_superuser_login_returns_is_admin_true(self, superuser_auth):
        """POST /api/admin/login with superuser returns is_admin:true"""
        response = requests.post(
            f"{BASE_URL}/api/admin/login",
            json={
                "username": SUPERUSER_USERNAME,
                "password": SUPERUSER_PASSWORD
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["success"] == True
        assert data["is_admin"] == True
    
    def test_additional_admin_login_returns_is_admin_true(self, test_admin_user):
        """POST /api/admin/login with additional admin returns is_admin:true"""
        response = requests.post(
            f"{BASE_URL}/api/admin/login",
            json={
                "username": test_admin_user["username"],
                "password": test_admin_user["password"]
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["success"] == True
        assert data["is_admin"] == True
    
    def test_invalid_login_returns_401(self):
        """POST /api/admin/login with invalid credentials returns 401"""
        response = requests.post(
            f"{BASE_URL}/api/admin/login",
            json={
                "username": "nonexistent",
                "password": "wrongpass"
            }
        )
        
        assert response.status_code == 401


class TestInactiveAdminPermissions:
    """Tests that inactive admin users cannot access /api/admin/me"""
    
    def test_inactive_admin_cannot_access_me(self, superuser_auth):
        """An inactive admin user should return 401 on /api/admin/me"""
        unique_id = str(uuid.uuid4())[:8]
        admin_data = {
            "username": f"inactive_admin_{unique_id}",
            "password": "testpassword123",
            "nombre": f"Inactive Admin {unique_id}",
            "email": f"inactive_{unique_id}@example.com"
        }
        
        # Create admin user
        create_response = requests.post(
            f"{BASE_URL}/api/admin/admin-users",
            json=admin_data,
            auth=superuser_auth
        )
        assert create_response.status_code == 200
        admin_id = create_response.json()["user"]["id"]
        
        try:
            # Deactivate the admin user
            update_response = requests.put(
                f"{BASE_URL}/api/admin/admin-users/{admin_id}",
                json={"activo": False},
                auth=superuser_auth
            )
            assert update_response.status_code == 200
            
            # Try to access /api/admin/me with inactive admin
            me_response = requests.get(
                f"{BASE_URL}/api/admin/me",
                auth=(admin_data["username"], admin_data["password"])
            )
            
            # Inactive admin should be rejected
            assert me_response.status_code == 401
        finally:
            # Cleanup
            requests.delete(
                f"{BASE_URL}/api/admin/admin-users/{admin_id}",
                auth=superuser_auth
            )
