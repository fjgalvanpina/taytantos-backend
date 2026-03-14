"""Tests for POST /api/validate-qr endpoint"""
import pytest
import requests
import os
from base64 import b64encode

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

ADMIN_USER = os.environ.get('ADMIN_USERNAME', 'admin')
ADMIN_PASS = os.environ.get('ADMIN_PASSWORD', 'taytantos2025')
ADMIN_AUTH = b64encode(f"{ADMIN_USER}:{ADMIN_PASS}".encode()).decode()


@pytest.fixture
def api():
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    return session


@pytest.fixture
def admin_headers():
    return {"Authorization": f"Basic {ADMIN_AUTH}"}


@pytest.fixture
def test_event(api, admin_headers):
    """Create a test event for QR testing"""
    import uuid
    uid = uuid.uuid4().hex[:8]
    payload = {
        "nombre": f"TEST_QR_Event_{uid}",
        "sala": "Sala Test",
        "fecha": "01/12/2025",
        "hora": "22:00",
        "aforo": 50,
        "direccion": "Calle Test 123, Madrid"
    }
    r = api.post(f"{BASE_URL}/api/events", json=payload, headers=admin_headers)
    assert r.status_code == 200, f"Failed to create test event: {r.text}"
    event = r.json()
    yield event
    # Cleanup
    api.delete(f"{BASE_URL}/api/events/{event['id']}", headers=admin_headers)


@pytest.fixture
def test_reservation(api, test_event):
    """Create a test reservation and return it"""
    import uuid
    uid = uuid.uuid4().hex[:8]
    payload = {
        "event_id": test_event["id"],
        "nombre": f"TEST_USER_{uid}",
        "fecha_nacimiento": "1990-01-15", "telefono": "+34611000001",
        "email": f"test_{uid}@example.com",
        "newsletter_accepted": True
    }
    r = api.post(f"{BASE_URL}/api/reservations", json=payload)
    assert r.status_code == 200, f"Failed to create test reservation: {r.text}"
    data = r.json()
    assert data["success"] is True
    return data["reservation"]


def test_validate_qr_requires_auth(api):
    """POST /api/validate-qr should return 401 without auth"""
    r = api.post(f"{BASE_URL}/api/validate-qr?qr_code=TAYTANTOS-test123")
    assert r.status_code == 401


def test_validate_qr_invalid_format(api, admin_headers):
    """QR code without TAYTANTOS- prefix should return valid=False"""
    r = api.post(
        f"{BASE_URL}/api/validate-qr?qr_code=INVALID-CODE-123",
        headers=admin_headers
    )
    assert r.status_code == 200
    data = r.json()
    assert data["valid"] is False
    assert "inválido" in data["message"].lower() or "invalido" in data["message"].lower()


def test_validate_qr_nonexistent_reservation(api, admin_headers):
    """QR code for non-existent reservation should return valid=False"""
    r = api.post(
        f"{BASE_URL}/api/validate-qr?qr_code=TAYTANTOS-nonexistent-id-12345",
        headers=admin_headers
    )
    assert r.status_code == 200
    data = r.json()
    assert data["valid"] is False
    assert "no encontrada" in data["message"].lower()


def test_validate_qr_valid_reservation(api, admin_headers, test_reservation):
    """Valid QR code should mark reservation as checked_in and return success"""
    reservation_id = test_reservation["id"]
    qr_code = f"TAYTANTOS-{reservation_id}"

    r = api.post(
        f"{BASE_URL}/api/validate-qr?qr_code={qr_code}",
        headers=admin_headers
    )
    assert r.status_code == 200
    data = r.json()
    assert data["valid"] is True
    assert data["already_checked_in"] is False
    assert data["reservation"] is not None
    assert data["reservation"]["checked_in"] is True
    assert data["event"] is not None


def test_validate_qr_already_checked_in(api, admin_headers, test_reservation):
    """Second validation should return already_checked_in=True with valid=True"""
    reservation_id = test_reservation["id"]
    qr_code = f"TAYTANTOS-{reservation_id}"

    # First validation
    r1 = api.post(
        f"{BASE_URL}/api/validate-qr?qr_code={qr_code}",
        headers=admin_headers
    )
    assert r1.status_code == 200
    assert r1.json()["valid"] is True
    assert r1.json()["already_checked_in"] is False

    # Second validation
    r2 = api.post(
        f"{BASE_URL}/api/validate-qr?qr_code={qr_code}",
        headers=admin_headers
    )
    assert r2.status_code == 200
    data = r2.json()
    assert data["valid"] is True
    assert data["already_checked_in"] is True
    assert data["reservation"] is not None


def test_validate_qr_response_structure(api, admin_headers, test_reservation):
    """Validate full response structure of a valid QR"""
    qr_code = f"TAYTANTOS-{test_reservation['id']}"
    r = api.post(
        f"{BASE_URL}/api/validate-qr?qr_code={qr_code}",
        headers=admin_headers
    )
    assert r.status_code == 200
    data = r.json()
    assert "valid" in data
    assert "message" in data
    assert "already_checked_in" in data
    assert "reservation" in data
    assert "event" in data
    # Reservation fields
    res = data["reservation"]
    assert "id" in res
    assert "nombre" in res
    assert "email" in res
    assert "checked_in" in res
