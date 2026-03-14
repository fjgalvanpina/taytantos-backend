"""
Tests for offline features:
- GET /api/admin/offline-cache endpoint
"""
import pytest
import requests
import uuid
import os
import base64
from pathlib import Path
from dotenv import load_dotenv

_env_path = Path(__file__).parent.parent / '.env'
load_dotenv(_env_path)

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'TAYTANTOS')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'sientelamusica2025@')
ADMIN_AUTH = f"Basic {base64.b64encode(f'{ADMIN_USERNAME}:{ADMIN_PASSWORD}'.encode()).decode()}"


@pytest.fixture
def admin_session():
    session = requests.Session()
    session.headers.update({
        "Content-Type": "application/json",
        "Authorization": ADMIN_AUTH
    })
    return session


@pytest.fixture
def test_event_with_reservation(admin_session):
    """Create event + reservation for testing offline cache"""
    uid = uuid.uuid4().hex[:8]
    event_res = admin_session.post(f"{BASE_URL}/api/events", json={
        "nombre": f"TEST_OFFLINE_{uid}",
        "sala": "TEST Sala",
        "fecha": "01/12/2025",
        "hora": "22:00",
        "aforo": 50,
        "direccion": "Calle Test 123, Madrid"
    })
    assert event_res.status_code == 200
    event = event_res.json()

    # Create reservation
    res_res = requests.post(f"{BASE_URL}/api/reservations", json={
        "event_id": event["id"],
        "nombre": f"TEST_USER_{uid}",
        "fecha_nacimiento": "1990-01-15", "telefono": "+34611000001",
        "email": f"test_{uid}@example.com",
        "newsletter_accepted": True
    })
    assert res_res.status_code == 200
    reservation = res_res.json()["reservation"]

    yield {"event": event, "reservation": reservation}

    # Cleanup
    admin_session.delete(f"{BASE_URL}/api/events/{event['id']}")


class TestOfflineCache:
    def test_offline_cache_requires_auth(self):
        """Endpoint should return 401/403 without auth"""
        response = requests.get(f"{BASE_URL}/api/admin/offline-cache")
        assert response.status_code in [401, 403, 422]

    def test_offline_cache_returns_200_with_admin_auth(self, admin_session):
        """Endpoint should return 200 with valid admin credentials"""
        response = admin_session.get(f"{BASE_URL}/api/admin/offline-cache")
        assert response.status_code == 200

    def test_offline_cache_response_structure(self, admin_session):
        """Response has 'data' array and 'count' integer"""
        response = admin_session.get(f"{BASE_URL}/api/admin/offline-cache")
        body = response.json()
        assert "data" in body
        assert "count" in body
        assert isinstance(body["data"], list)
        assert isinstance(body["count"], int)
        assert body["count"] == len(body["data"])

    def test_offline_cache_includes_reservation(self, admin_session, test_event_with_reservation):
        """Cache should include the test reservation QR code"""
        reservation = test_event_with_reservation["reservation"]
        expected_qr = f"TAYTANTOS-{reservation['id']}"

        response = admin_session.get(f"{BASE_URL}/api/admin/offline-cache")
        assert response.status_code == 200
        body = response.json()

        qr_codes = [item["qr_code"] for item in body["data"]]
        assert expected_qr in qr_codes, f"Expected QR {expected_qr} not found in cache"

    def test_offline_cache_item_structure(self, admin_session, test_event_with_reservation):
        """Each cache item has qr_code, reservation, event, already_checked_in fields"""
        response = admin_session.get(f"{BASE_URL}/api/admin/offline-cache")
        body = response.json()

        if body["count"] > 0:
            item = body["data"][0]
            assert "qr_code" in item
            assert "reservation" in item
            assert "event" in item
            assert "already_checked_in" in item
            assert item["qr_code"].startswith("TAYTANTOS-")

    def test_offline_cache_qr_format(self, admin_session, test_event_with_reservation):
        """All QR codes follow TAYTANTOS-{id} format"""
        response = admin_session.get(f"{BASE_URL}/api/admin/offline-cache")
        body = response.json()

        for item in body["data"]:
            assert item["qr_code"].startswith("TAYTANTOS-"), \
                f"QR code '{item['qr_code']}' does not follow expected format"

    def test_offline_cache_not_checked_in_initially(self, admin_session, test_event_with_reservation):
        """Freshly created reservation should not be checked in"""
        reservation = test_event_with_reservation["reservation"]
        expected_qr = f"TAYTANTOS-{reservation['id']}"

        response = admin_session.get(f"{BASE_URL}/api/admin/offline-cache")
        body = response.json()

        matching = [item for item in body["data"] if item["qr_code"] == expected_qr]
        assert len(matching) == 1
        assert matching[0]["already_checked_in"] is False

    def test_offline_cache_with_invalid_auth(self):
        """Wrong credentials should fail"""
        bad_auth = f"Basic {base64.b64encode(b'wrong:credentials').decode()}"
        response = requests.get(
            f"{BASE_URL}/api/admin/offline-cache",
            headers={"Authorization": bad_auth}
        )
        assert response.status_code in [401, 403]
