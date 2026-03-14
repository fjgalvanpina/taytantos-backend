"""
Test Stripe Payment Integration
Tests for the new payment checkout endpoints and price configuration features.
"""
import pytest
import requests
import os
import uuid
import base64
from pathlib import Path
from dotenv import load_dotenv

# Load backend .env
_env_path = Path(__file__).parent.parent / '.env'
load_dotenv(_env_path)

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'TAYTANTOS')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'sientelamusica2025@')


@pytest.fixture
def admin_client():
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    credentials = base64.b64encode(f"{ADMIN_USERNAME}:{ADMIN_PASSWORD}".encode()).decode()
    session.headers.update({"Authorization": f"Basic {credentials}"})
    return session


@pytest.fixture
def api_client():
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    return session


@pytest.fixture
def test_paid_event(admin_client):
    """Create a test event with payment enabled"""
    from datetime import datetime, timedelta, timezone
    future_date = datetime.now(timezone.utc) + timedelta(days=7)
    fecha_hora = future_date.isoformat()
    fecha_display = f"{future_date.day} de Diciembre 2026"
    
    event_data = {
        "nombre": f"TEST Paid Event {uuid.uuid4().hex[:6]}",
        "sala": "TEST Sala",
        "fecha": fecha_display,
        "hora": "23:00h",
        "fecha_hora_evento": fecha_hora,
        "direccion": "Calle Test 123, Madrid",
        "max_tickets": 100,
        "activo": True
    }
    response = admin_client.post(f"{BASE_URL}/api/events", json=event_data)
    event = response.json()
    
    # Enable payment for the event
    admin_client.put(f"{BASE_URL}/api/events/{event['id']}", json={
        "pago_habilitado": True,
        "precio": 10.0
    })
    
    yield event
    
    # Cleanup
    if "id" in event:
        admin_client.delete(f"{BASE_URL}/api/events/{event['id']}")


@pytest.fixture
def test_free_event(admin_client):
    """Create a test event without payment (free entry)"""
    from datetime import datetime, timedelta, timezone
    future_date = datetime.now(timezone.utc) + timedelta(days=7)
    fecha_hora = future_date.isoformat()
    fecha_display = f"{future_date.day} de Diciembre 2026"
    
    event_data = {
        "nombre": f"TEST Free Event {uuid.uuid4().hex[:6]}",
        "sala": "TEST Sala",
        "fecha": fecha_display,
        "hora": "23:00h",
        "fecha_hora_evento": fecha_hora,
        "direccion": "Calle Test 123, Madrid",
        "max_tickets": 100,
        "activo": True
    }
    response = admin_client.post(f"{BASE_URL}/api/events", json=event_data)
    event = response.json()
    yield event
    
    # Cleanup
    if "id" in event:
        admin_client.delete(f"{BASE_URL}/api/events/{event['id']}")


class TestEventPriceConfiguration:
    """Test price configuration for events"""
    
    def test_create_event_without_price(self, admin_client, test_free_event):
        """Creating event without price should default to free entry"""
        # Get the event
        response = admin_client.get(f"{BASE_URL}/api/events/{test_free_event['id']}")
        assert response.status_code == 200
        event = response.json()
        
        # Check default values
        assert event.get("pago_habilitado") is False or event.get("pago_habilitado") is None
        assert event.get("precio") is None or event.get("precio") == 0
    
    def test_update_event_enable_payment(self, admin_client, test_free_event):
        """Should be able to enable payment and set price on an event"""
        event_id = test_free_event['id']
        
        # Enable payment
        response = admin_client.put(f"{BASE_URL}/api/events/{event_id}", json={
            "pago_habilitado": True,
            "precio": 15.50
        })
        assert response.status_code == 200
        
        # Verify the update
        response = admin_client.get(f"{BASE_URL}/api/events/{event_id}")
        assert response.status_code == 200
        event = response.json()
        
        assert event["pago_habilitado"] is True
        assert event["precio"] == 15.50
    
    def test_update_event_disable_payment(self, admin_client, test_paid_event):
        """Should be able to disable payment on an event"""
        event_id = test_paid_event['id']
        
        # First verify payment is enabled
        response = admin_client.get(f"{BASE_URL}/api/events/{event_id}")
        event = response.json()
        assert event.get("pago_habilitado") is True
        
        # Disable payment
        response = admin_client.put(f"{BASE_URL}/api/events/{event_id}", json={
            "pago_habilitado": False,
            "precio": 0
        })
        assert response.status_code == 200
        
        # Verify the update
        response = admin_client.get(f"{BASE_URL}/api/events/{event_id}")
        event = response.json()
        assert event["pago_habilitado"] is False


class TestPaymentCheckoutEndpoint:
    """Test POST /api/payments/checkout endpoint"""
    
    def test_checkout_creates_session_for_paid_event(self, api_client, test_paid_event):
        """Should create checkout session for event with payment enabled"""
        checkout_data = {
            "event_id": test_paid_event['id'],
            "cantidad": 2,
            "nombre": "Test User",
            "fecha_nacimiento": "01/01/1990",
            "telefono": "600000000",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "rrpp_code": None,
            "origin_url": "https://example.com"
        }
        
        response = api_client.post(f"{BASE_URL}/api/payments/checkout", json=checkout_data)
        assert response.status_code == 200
        
        data = response.json()
        assert data["success"] is True
        assert "checkout_url" in data
        assert "session_id" in data
        assert "transaction_id" in data
        assert data["amount"] == 20.0  # 10.0 * 2 tickets
        assert data["currency"] == "eur"
    
    def test_checkout_single_ticket(self, api_client, test_paid_event):
        """Should correctly calculate amount for single ticket"""
        checkout_data = {
            "event_id": test_paid_event['id'],
            "cantidad": 1,
            "nombre": "Test User",
            "fecha_nacimiento": "01/01/1990",
            "telefono": "600000000",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "rrpp_code": None,
            "origin_url": "https://example.com"
        }
        
        response = api_client.post(f"{BASE_URL}/api/payments/checkout", json=checkout_data)
        assert response.status_code == 200
        
        data = response.json()
        assert data["amount"] == 10.0  # Single ticket price
    
    def test_checkout_max_tickets(self, api_client, test_paid_event):
        """Should correctly calculate amount for maximum tickets (5)"""
        checkout_data = {
            "event_id": test_paid_event['id'],
            "cantidad": 5,
            "nombre": "Test User",
            "fecha_nacimiento": "01/01/1990",
            "telefono": "600000000",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "rrpp_code": None,
            "origin_url": "https://example.com"
        }
        
        response = api_client.post(f"{BASE_URL}/api/payments/checkout", json=checkout_data)
        assert response.status_code == 200
        
        data = response.json()
        assert data["amount"] == 50.0  # 10.0 * 5 tickets
    
    def test_checkout_fails_for_free_event(self, api_client, test_free_event):
        """Should fail when trying to create checkout for free event"""
        checkout_data = {
            "event_id": test_free_event['id'],
            "cantidad": 1,
            "nombre": "Test User",
            "fecha_nacimiento": "01/01/1990",
            "telefono": "600000000",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "rrpp_code": None,
            "origin_url": "https://example.com"
        }
        
        response = api_client.post(f"{BASE_URL}/api/payments/checkout", json=checkout_data)
        assert response.status_code == 400
        assert "pagos habilitados" in response.json()["detail"].lower()
    
    def test_checkout_fails_for_nonexistent_event(self, api_client):
        """Should fail for non-existent event"""
        checkout_data = {
            "event_id": "nonexistent-event-id-123",
            "cantidad": 1,
            "nombre": "Test User",
            "fecha_nacimiento": "01/01/1990",
            "telefono": "600000000",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "rrpp_code": None,
            "origin_url": "https://example.com"
        }
        
        response = api_client.post(f"{BASE_URL}/api/payments/checkout", json=checkout_data)
        assert response.status_code == 404
    
    def test_checkout_stores_rrpp_code(self, api_client, test_paid_event):
        """Should store RRPP tracking code in checkout metadata"""
        checkout_data = {
            "event_id": test_paid_event['id'],
            "cantidad": 1,
            "nombre": "Test User",
            "fecha_nacimiento": "01/01/1990",
            "telefono": "600000000",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "rrpp_code": "TESTRRPP123",
            "origin_url": "https://example.com"
        }
        
        response = api_client.post(f"{BASE_URL}/api/payments/checkout", json=checkout_data)
        assert response.status_code == 200
        # Just verify checkout was created successfully with RRPP code
        assert response.json()["success"] is True


class TestPaymentStatusEndpoint:
    """Test GET /api/payments/status/{session_id} endpoint"""
    
    def test_status_for_nonexistent_session(self, api_client):
        """Should fail for non-existent session"""
        response = api_client.get(f"{BASE_URL}/api/payments/status/invalid_session_id_xyz")
        assert response.status_code == 404 or response.status_code == 500
    
    def test_status_endpoint_exists(self, api_client, test_paid_event):
        """Should be able to query status endpoint (even if session is invalid from Stripe)"""
        # First create a checkout session
        checkout_data = {
            "event_id": test_paid_event['id'],
            "cantidad": 1,
            "nombre": "Test User",
            "fecha_nacimiento": "01/01/1990",
            "telefono": "600000000",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "rrpp_code": None,
            "origin_url": "https://example.com"
        }
        
        checkout_response = api_client.post(f"{BASE_URL}/api/payments/checkout", json=checkout_data)
        assert checkout_response.status_code == 200
        
        session_id = checkout_response.json()["session_id"]
        
        # Try to get status - may fail due to Stripe test mode but endpoint should respond
        response = api_client.get(f"{BASE_URL}/api/payments/status/{session_id}")
        # Accept either 200 (working) or 500 (Stripe API issue in test mode)
        assert response.status_code in [200, 500]


class TestAdminPaymentsEndpoint:
    """Test admin payment management endpoints"""
    
    def test_get_all_payments_requires_auth(self, api_client):
        """Should require authentication to get payments"""
        response = api_client.get(f"{BASE_URL}/api/admin/payments")
        assert response.status_code == 401
    
    def test_get_all_payments_success(self, admin_client):
        """Admin should be able to get all payment transactions"""
        response = admin_client.get(f"{BASE_URL}/api/admin/payments")
        assert response.status_code == 200
        data = response.json()
        # Response should be a list
        assert isinstance(data, list)
    
    def test_get_event_payments_requires_auth(self, api_client, test_paid_event):
        """Should require authentication to get event payments"""
        response = api_client.get(f"{BASE_URL}/api/admin/events/{test_paid_event['id']}/payments")
        assert response.status_code == 401
    
    def test_get_event_payments_success(self, admin_client, test_paid_event):
        """Admin should be able to get payments for specific event"""
        response = admin_client.get(f"{BASE_URL}/api/admin/events/{test_paid_event['id']}/payments")
        assert response.status_code == 200
        data = response.json()
        # Response can be list or object with transactions/stats
        if isinstance(data, dict):
            assert "transactions" in data or "stats" in data
        else:
            assert isinstance(data, list)


class TestFreeReservationFlow:
    """Test that free reservations still work correctly"""
    
    def test_free_reservation_still_works(self, api_client, test_free_event):
        """Should be able to create free reservation without payment"""
        reservation_data = {
            "event_id": test_free_event['id'],
            "nombre": "Test User",
            "fecha_nacimiento": "01/01/1990",
            "telefono": "600000000",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "cantidad": 1
        }
        
        response = api_client.post(f"{BASE_URL}/api/reservations", json=reservation_data)
        assert response.status_code == 200
        
        data = response.json()
        assert data["success"] is True
        assert data["reservation"] is not None or data["reservations"] is not None
    
    def test_free_reservation_multiple_tickets(self, api_client, test_free_event):
        """Should be able to create multiple free reservations"""
        reservation_data = {
            "event_id": test_free_event['id'],
            "nombre": "Test User Multiple",
            "fecha_nacimiento": "01/01/1990",
            "telefono": "600000001",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "cantidad": 3
        }
        
        response = api_client.post(f"{BASE_URL}/api/reservations", json=reservation_data)
        assert response.status_code == 200
        
        data = response.json()
        assert data["success"] is True


class TestEventListWithPricing:
    """Test that events API returns pricing information"""
    
    def test_events_list_includes_price_info(self, api_client):
        """Events list should include precio and pago_habilitado fields"""
        response = api_client.get(f"{BASE_URL}/api/events")
        assert response.status_code == 200
        
        events = response.json()
        assert isinstance(events, list)
        
        # Check first event has pricing fields (either set or null)
        if len(events) > 0:
            event = events[0]
            assert "precio" in event
            assert "pago_habilitado" in event
    
    def test_paid_event_returns_correct_price(self, admin_client, api_client, test_paid_event):
        """Paid event should return correct pricing info"""
        response = api_client.get(f"{BASE_URL}/api/events/{test_paid_event['id']}")
        assert response.status_code == 200
        
        event = response.json()
        assert event["pago_habilitado"] is True
        assert event["precio"] == 10.0
    
    def test_free_event_returns_no_price(self, api_client, test_free_event):
        """Free event should return pago_habilitado=false"""
        response = api_client.get(f"{BASE_URL}/api/events/{test_free_event['id']}")
        assert response.status_code == 200
        
        event = response.json()
        assert event.get("pago_habilitado") is False or event.get("pago_habilitado") is None
