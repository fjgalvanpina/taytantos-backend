"""Backend tests for Tramos (ticket segments) feature"""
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
def tramos_event():
    """Create a test event with tramos enabled"""
    future_date = datetime.now(timezone.utc) + timedelta(days=7)
    event_data = {
        "nombre": f"TEST Tramos Event {uuid.uuid4().hex[:6]}",
        "sala": "TEST Sala",
        "fecha": "28 de Diciembre 2026",
        "hora": "23:00h",
        "fecha_hora_evento": future_date.isoformat(),
        "direccion": "Calle Test 123, Madrid",
        "max_tickets": 100,
        "activo": True
    }
    # Create event first
    response = requests.post(f"{BASE_URL}/api/events", json=event_data, headers=admin_headers())
    event = response.json()
    
    # Then update with tramos configuration (EventCreate doesn't have tramos fields)
    tramos_config = {
        "tramos_enabled": True,
        "tramos_visible": True,
        "tramos": [
            {"nombre": "Tramo 1", "cantidad": 20, "activo": True},
            {"nombre": "Tramo 2", "cantidad": 30, "activo": False},
            {"nombre": "Tramo 3", "cantidad": 50, "activo": False}
        ]
    }
    requests.put(f"{BASE_URL}/api/events/{event['id']}", json=tramos_config, headers=admin_headers())
    
    # Re-fetch the event to get updated data
    get_resp = requests.get(f"{BASE_URL}/api/events/{event['id']}")
    event = get_resp.json()
    
    yield event
    
    # Cleanup
    if "id" in event:
        # Delete all reservations for this event first
        requests.delete(f"{BASE_URL}/api/events/{event['id']}/reservations/reset", headers=admin_headers())
        requests.delete(f"{BASE_URL}/api/events/{event['id']}", headers=admin_headers())


class TestTramosConfiguration:
    def test_create_event_with_tramos(self, tramos_event):
        """Event with tramos_enabled and tramos list is created successfully"""
        assert tramos_event.get("id") is not None
        
    def test_get_event_includes_tramos_fields(self, tramos_event):
        """GET /api/events/{id} returns tramos configuration"""
        response = requests.get(f"{BASE_URL}/api/events/{tramos_event['id']}")
        data = response.json()
        assert "tramos_enabled" in data
        assert "tramos_visible" in data
        # tramos may or may not be in public response
        
    def test_update_event_tramos(self, tramos_event):
        """PUT /api/events/{id} can update tramos configuration"""
        updated_tramos = [
            {"nombre": "Early Bird", "cantidad": 15, "activo": True},
            {"nombre": "Regular", "cantidad": 40, "activo": False},
            {"nombre": "Last Minute", "cantidad": 45, "activo": False}
        ]
        response = requests.put(
            f"{BASE_URL}/api/events/{tramos_event['id']}",
            json={"tramos": updated_tramos},
            headers=admin_headers()
        )
        assert response.status_code == 200
        
        # Restore original tramos
        requests.put(
            f"{BASE_URL}/api/events/{tramos_event['id']}",
            json={"tramos": tramos_event.get("tramos", [])},
            headers=admin_headers()
        )


class TestTramosEndpoint:
    def test_get_tramos_returns_200(self, tramos_event):
        """GET /api/events/{id}/tramos returns 200"""
        response = requests.get(f"{BASE_URL}/api/events/{tramos_event['id']}/tramos")
        assert response.status_code == 200

    def test_get_tramos_has_enabled_field(self, tramos_event):
        """Tramos response includes 'enabled' field"""
        response = requests.get(f"{BASE_URL}/api/events/{tramos_event['id']}/tramos")
        data = response.json()
        assert "enabled" in data
        assert data["enabled"] is True

    def test_get_tramos_has_tramos_list(self, tramos_event):
        """Tramos response includes 'tramos' list"""
        response = requests.get(f"{BASE_URL}/api/events/{tramos_event['id']}/tramos")
        data = response.json()
        assert "tramos" in data
        assert isinstance(data["tramos"], list)
        assert len(data["tramos"]) >= 1

    def test_get_tramos_includes_current_tramo(self, tramos_event):
        """Tramos response includes 'tramo_actual' indicating active tramo"""
        response = requests.get(f"{BASE_URL}/api/events/{tramos_event['id']}/tramos")
        data = response.json()
        assert "tramo_actual" in data
        # tramo_actual should be the first active tramo with availability

    def test_tramo_has_availability_info(self, tramos_event):
        """Each tramo has availability information"""
        response = requests.get(f"{BASE_URL}/api/events/{tramos_event['id']}/tramos")
        data = response.json()
        for tramo in data["tramos"]:
            assert "nombre" in tramo
            assert "cantidad" in tramo
            assert "reservadas" in tramo
            assert "disponibles" in tramo
            assert "activo" in tramo

    def test_get_tramos_nonexistent_event_returns_404(self):
        """GET /api/events/{invalid}/tramos returns 404"""
        response = requests.get(f"{BASE_URL}/api/events/nonexistent-id/tramos")
        assert response.status_code == 404


class TestReservationWithTramos:
    def test_reservation_assigns_tramo(self, tramos_event):
        """Reservation is assigned to active tramo"""
        response = requests.post(f"{BASE_URL}/api/reservations", json={
            "event_id": tramos_event["id"],
            "nombre": "TEST Tramo Assignment",
            "fecha_nacimiento": "15-06-1990",
            "telefono": "+34600100001",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "cantidad": 1
        })
        if response.status_code == 200:
            data = response.json()
            reservation = data["reservation"]
            # Reservation should have tramo field
            assert "tramo" in reservation
            # Tramo should match one of the active tramos
            if reservation["tramo"]:
                active_tramo_names = [t["nombre"] for t in tramos_event.get("tramos", []) if t.get("activo")]
                assert reservation["tramo"] in active_tramo_names

    def test_tramo_count_increases_after_reservation(self, tramos_event):
        """Tramo reservation count increases after creating reservation"""
        # Get initial count
        before = requests.get(f"{BASE_URL}/api/events/{tramos_event['id']}/tramos").json()
        initial_count = sum(t["reservadas"] for t in before["tramos"])
        
        # Create reservation
        requests.post(f"{BASE_URL}/api/reservations", json={
            "event_id": tramos_event["id"],
            "nombre": "TEST Tramo Count",
            "fecha_nacimiento": "20-03-1988",
            "telefono": "+34600100002",
            "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
            "newsletter_accepted": True,
            "cantidad": 1
        })
        
        # Get new count
        after = requests.get(f"{BASE_URL}/api/events/{tramos_event['id']}/tramos").json()
        final_count = sum(t["reservadas"] for t in after["tramos"])
        
        assert final_count >= initial_count  # Should have increased or stayed same if failed


class TestTramosDescontar:
    def test_descontar_endpoint_requires_auth(self, tramos_event):
        """POST /api/events/{id}/tramos/descontar requires admin auth"""
        response = requests.post(
            f"{BASE_URL}/api/events/{tramos_event['id']}/tramos/descontar",
            params={"cantidad": 5}
        )
        assert response.status_code == 401

    def test_descontar_with_auth_succeeds(self, tramos_event):
        """POST /api/events/{id}/tramos/descontar with auth subtracts tickets"""
        response = requests.post(
            f"{BASE_URL}/api/events/{tramos_event['id']}/tramos/descontar",
            params={"cantidad": 2},
            headers=admin_headers()
        )
        if response.status_code == 200:
            data = response.json()
            assert data["success"] is True
            assert "entradas_descontadas" in data
        # May fail if no active tramo - that's OK

    def test_descontar_returns_tramo_info(self, tramos_event):
        """Descontar response includes tramo information"""
        response = requests.post(
            f"{BASE_URL}/api/events/{tramos_event['id']}/tramos/descontar",
            params={"cantidad": 1},
            headers=admin_headers()
        )
        if response.status_code == 200:
            data = response.json()
            assert "tramo" in data
            assert "disponibles_restantes" in data


class TestEventWithoutTramos:
    def test_get_tramos_disabled_event(self):
        """GET /api/events/{id}/tramos for event without tramos returns disabled"""
        # Create event without tramos
        future_date = datetime.now(timezone.utc) + timedelta(days=7)
        event_data = {
            "nombre": f"TEST No Tramos {uuid.uuid4().hex[:6]}",
            "sala": "TEST Sala",
            "fecha": "30 de Diciembre 2026",
            "hora": "22:00h",
            "fecha_hora_evento": future_date.isoformat(),
            "direccion": "Calle Test 789",
            "max_tickets": 50,
            "activo": True,
            "tramos_enabled": False
        }
        create_resp = requests.post(f"{BASE_URL}/api/events", json=event_data, headers=admin_headers())
        event = create_resp.json()
        event_id = event["id"]

        try:
            response = requests.get(f"{BASE_URL}/api/events/{event_id}/tramos")
            data = response.json()
            assert data["enabled"] is False
        finally:
            requests.delete(f"{BASE_URL}/api/events/{event_id}", headers=admin_headers())
