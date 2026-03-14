"""Backend tests for Multiple Tickets (cantidad) feature"""
import pytest
import requests
import os
import uuid
import base64
from datetime import datetime, timedelta, timezone

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'TAYTANTOS')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'sientelamusica2025@')


def admin_headers():
    credentials = base64.b64encode(f"{ADMIN_USERNAME}:{ADMIN_PASSWORD}".encode()).decode()
    return {"Authorization": f"Basic {credentials}", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def test_event():
    """Create a test event for multiple ticket tests"""
    future_date = datetime.now(timezone.utc) + timedelta(days=7)
    event_data = {
        "nombre": f"TEST MultiTicket Event {uuid.uuid4().hex[:6]}",
        "sala": "TEST Sala",
        "fecha": "20 de Diciembre 2026",
        "hora": "23:00h",
        "fecha_hora_evento": future_date.isoformat(),
        "direccion": "Calle Test 123, Madrid",
        "max_tickets": 100,
        "activo": True
    }
    response = requests.post(f"{BASE_URL}/api/events", json=event_data, headers=admin_headers())
    event = response.json()
    yield event
    
    # Cleanup
    if "id" in event:
        requests.delete(f"{BASE_URL}/api/events/{event['id']}", headers=admin_headers())


class TestMultipleTicketsReservation:
    def test_reservation_with_cantidad_1(self, test_event):
        """POST /api/reservations with cantidad=1 creates 1 reservation"""
        response = requests.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Single Ticket",
            "fecha_nacimiento": "15-06-1990",
            "telefono": "+34600000001",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "cantidad": 1
        })
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["cantidad"] == 1
        assert len(data["reservations"]) == 1

    def test_reservation_with_cantidad_3(self, test_event):
        """POST /api/reservations with cantidad=3 creates 3 reservations"""
        response = requests.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Three Tickets",
            "fecha_nacimiento": "20-03-1988",
            "telefono": "+34600000002",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "cantidad": 3
        })
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["cantidad"] == 3
        assert len(data["reservations"]) == 3

    def test_reservation_with_cantidad_5(self, test_event):
        """POST /api/reservations with cantidad=5 creates 5 reservations (max)"""
        response = requests.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Five Tickets",
            "fecha_nacimiento": "10-11-1985",
            "telefono": "+34600000003",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "cantidad": 5
        })
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["cantidad"] == 5
        assert len(data["reservations"]) == 5

    def test_reservation_cantidad_capped_at_5(self, test_event):
        """POST /api/reservations with cantidad>5 returns 422 (validation error)"""
        response = requests.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Over Five Tickets",
            "fecha_nacimiento": "25-04-1992",
            "telefono": "+34600000004",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "cantidad": 10  # More than allowed - validation rejects
        })
        # Pydantic validates cantidad max=5, so 10 returns 422
        assert response.status_code == 422

    def test_reservation_without_cantidad_defaults_to_1(self, test_event):
        """POST /api/reservations without cantidad field creates 1 reservation"""
        response = requests.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Default Ticket",
            "fecha_nacimiento": "01-01-1995",
            "telefono": "+34600000005",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True
            # No cantidad field
        })
        assert response.status_code == 200
        data = response.json()
        assert data["cantidad"] == 1

    def test_multiple_reservations_all_have_unique_ids(self, test_event):
        """All reservations from a bulk create have unique IDs"""
        response = requests.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Unique IDs",
            "fecha_nacimiento": "05-07-1991",
            "telefono": "+34600000006",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "cantidad": 4
        })
        data = response.json()
        ids = [r["id"] for r in data["reservations"]]
        assert len(ids) == len(set(ids))  # All unique

    def test_multiple_reservations_all_same_event_id(self, test_event):
        """All reservations from a bulk create have the same event_id"""
        response = requests.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Same Event",
            "fecha_nacimiento": "12-09-1993",
            "telefono": "+34600000007",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "cantidad": 3
        })
        data = response.json()
        for res in data["reservations"]:
            assert res["event_id"] == test_event["id"]

    def test_reservation_message_reflects_quantity(self, test_event):
        """Response message mentions multiple tickets when cantidad > 1"""
        response = requests.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Message",
            "fecha_nacimiento": "18-02-1989",
            "telefono": "+34600000008",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "cantidad": 3
        })
        data = response.json()
        # Message should mention multiple QRs for multiple tickets
        assert "reservas" in data["message"].lower() or "qrs" in data["message"].lower() or "3" in data["message"]


class TestMultipleTicketsCountLimit:
    def test_reservation_limited_by_available_tickets(self):
        """Cannot reserve more tickets than available"""
        # Create event with very limited capacity
        future_date = datetime.now(timezone.utc) + timedelta(days=7)
        event_data = {
            "nombre": f"TEST Limited Event {uuid.uuid4().hex[:6]}",
            "sala": "TEST Sala",
            "fecha": "25 de Diciembre 2026",
            "hora": "22:00h",
            "fecha_hora_evento": future_date.isoformat(),
            "direccion": "Calle Test 456",
            "max_tickets": 3,  # Very limited
            "activo": True
        }
        create_resp = requests.post(f"{BASE_URL}/api/events", json=event_data, headers=admin_headers())
        event = create_resp.json()
        event_id = event["id"]

        try:
            # Try to reserve 5 tickets when only 3 available
            response = requests.post(f"{BASE_URL}/api/reservations", json={
                "event_id": event_id,
                "nombre": "TEST Overflow",
                "fecha_nacimiento": "20-06-1990",
                "telefono": "+34600000009",
                "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
                "newsletter_accepted": True,
                "cantidad": 5
            })
            # Should either cap at 3 or return error
            if response.status_code == 200:
                data = response.json()
                assert data["cantidad"] <= 3
            else:
                assert response.status_code == 400
        finally:
            requests.delete(f"{BASE_URL}/api/events/{event_id}", headers=admin_headers())
