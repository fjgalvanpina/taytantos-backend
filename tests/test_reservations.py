import pytest
import requests
import os
import base64
import uuid

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'TAYTANTOS')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'sientelamusica2025@')


def get_admin_headers():
    credentials = base64.b64encode(f"{ADMIN_USERNAME}:{ADMIN_PASSWORD}".encode()).decode()
    return {"Authorization": f"Basic {credentials}", "Content-Type": "application/json"}


def get_or_create_event():
    """Get first active event id, or create one for testing."""
    resp = requests.get(f"{BASE_URL}/api/events")
    events = resp.json()
    active = [e for e in events if e.get("activo", True)]
    if active:
        return active[0]["id"]
    # Create a test event
    create = requests.post(
        f"{BASE_URL}/api/events",
        json={
            "nombre": "TEST Event for Reservations",
            "sala": "Test Sala",
            "fecha": "1 de Junio 2026",
            "hora": "22:00h",
            "direccion": "Test Ave 100",
            "max_tickets": 2000,
            "activo": True
        },
        headers=get_admin_headers()
    )
    return create.json()["id"]


@pytest.fixture(scope="module")
def event_id():
    return get_or_create_event()


class TestEventsAPI:
    def test_get_events_returns_200(self, api_client):
        """GET /api/events returns 200"""
        response = api_client.get(f"{BASE_URL}/api/events")
        assert response.status_code == 200

    def test_get_events_returns_list(self, api_client):
        """GET /api/events returns a list"""
        response = api_client.get(f"{BASE_URL}/api/events")
        data = response.json()
        assert isinstance(data, list)

    def test_get_events_has_reservations_count(self, api_client):
        """GET /api/events includes reservations_count and checked_in_count fields"""
        response = api_client.get(f"{BASE_URL}/api/events")
        data = response.json()
        if data:
            assert "reservations_count" in data[0]
            assert "checked_in_count" in data[0]

    def test_get_event_by_id_returns_200(self, api_client, event_id):
        """GET /api/events/{id} returns 200"""
        response = api_client.get(f"{BASE_URL}/api/events/{event_id}")
        assert response.status_code == 200

    def test_get_event_by_id_has_required_fields(self, api_client, event_id):
        """GET /api/events/{id} returns all required event fields"""
        response = api_client.get(f"{BASE_URL}/api/events/{event_id}")
        data = response.json()
        assert "id" in data
        assert "nombre" in data
        assert "sala" in data
        assert "fecha" in data
        assert "hora" in data
        assert "direccion" in data
        assert "reservations_count" in data
        assert "checked_in_count" in data

    def test_get_event_invalid_id_returns_404(self, api_client):
        """GET /api/events/invalid-id returns 404"""
        response = api_client.get(f"{BASE_URL}/api/events/nonexistent-id-xyz")
        assert response.status_code == 404


class TestReservationsCount:
    def test_get_count_returns_200(self, api_client, event_id):
        """GET /api/events/{id}/reservations/count returns 200"""
        response = api_client.get(f"{BASE_URL}/api/events/{event_id}/reservations/count")
        assert response.status_code == 200

    def test_get_count_has_required_fields(self, api_client, event_id):
        """Count response has total, remaining, max_tickets fields"""
        response = api_client.get(f"{BASE_URL}/api/events/{event_id}/reservations/count")
        data = response.json()
        assert "total" in data
        assert "remaining" in data
        assert "max_tickets" in data

    def test_get_count_remaining_not_negative(self, api_client, event_id):
        """Remaining tickets is not negative"""
        response = api_client.get(f"{BASE_URL}/api/events/{event_id}/reservations/count")
        data = response.json()
        assert data["remaining"] >= 0

    def test_count_total_plus_remaining_equals_max(self, api_client, event_id):
        """total + remaining = max_tickets"""
        response = api_client.get(f"{BASE_URL}/api/events/{event_id}/reservations/count")
        data = response.json()
        assert data["total"] + data["remaining"] == data["max_tickets"]


class TestCreateReservation:
    def test_create_reservation_success(self, api_client, unique_email, event_id):
        """POST /api/reservations creates a reservation with new fields"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": event_id,
            "nombre": "TEST Juan García",
            "fecha_nacimiento": "20-08-1995",
            "telefono": "+34611000010",
            "email": unique_email,
            "newsletter_accepted": True
        })
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

    def test_create_reservation_returns_reservation_data(self, api_client, unique_email, event_id):
        """POST /api/reservations returns reservation with id, nombre, email, fecha_nacimiento, telefono"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": event_id,
            "nombre": "TEST María López",
            "fecha_nacimiento": "15-03-1990",
            "telefono": "+34622000011",
            "email": unique_email,
            "newsletter_accepted": True
        })
        data = response.json()
        reservation = data["reservation"]
        assert reservation["id"]
        assert reservation["nombre"] == "TEST María López"
        assert reservation["email"] == unique_email.lower()
        assert reservation["fecha_nacimiento"] == "15-03-1990"
        assert reservation["telefono"] == "+34622000011"
        assert reservation["newsletter_accepted"] is True

    def test_create_reservation_persists_in_db(self, api_client, unique_email, event_id):
        """After creating, can retrieve reservation by id"""
        create_response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": event_id,
            "nombre": "TEST Carlos",
            "fecha_nacimiento": "01-12-1985",
            "telefono": "+34633000012",
            "email": unique_email,
            "newsletter_accepted": True
        })
        reservation_id = create_response.json()["reservation"]["id"]

        get_response = api_client.get(f"{BASE_URL}/api/reservations/{reservation_id}")
        assert get_response.status_code == 200
        fetched = get_response.json()
        assert fetched["id"] == reservation_id
        assert fetched["nombre"] == "TEST Carlos"

    def test_multiple_reservations_same_email_allowed(self, api_client, unique_email, event_id):
        """Same email can make multiple reservations (multiple ticket feature)"""
        payload = {
            "event_id": event_id,
            "nombre": "TEST User One",
            "fecha_nacimiento": "04-07-1992",
            "telefono": "+34644000013",
            "email": unique_email,
            "newsletter_accepted": True,
            "cantidad": 2
        }
        response = api_client.post(f"{BASE_URL}/api/reservations", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["cantidad"] == 2
        assert len(data["reservations"]) == 2

    def test_create_reservation_missing_nombre_returns_422(self, api_client, unique_email, event_id):
        """POST /api/reservations without nombre returns 422"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": event_id,
            "fecha_nacimiento": "01-01-1990",
            "telefono": "+34655000014",
            "email": unique_email,
            "newsletter_accepted": True
        })
        assert response.status_code == 422

    def test_create_reservation_missing_fecha_nacimiento_returns_422(self, api_client, unique_email, event_id):
        """POST /api/reservations without fecha_nacimiento returns 422"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": event_id,
            "nombre": "TEST User No DOB",
            "telefono": "+34666000015",
            "email": unique_email,
            "newsletter_accepted": True
        })
        assert response.status_code == 422

    def test_create_reservation_missing_telefono_returns_422(self, api_client, unique_email, event_id):
        """POST /api/reservations without telefono returns 422"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": event_id,
            "nombre": "TEST User No Phone",
            "fecha_nacimiento": "01-01-1990",
            "email": unique_email,
            "newsletter_accepted": True
        })
        assert response.status_code == 422

    def test_create_reservation_missing_email_returns_422(self, api_client, event_id):
        """POST /api/reservations without email returns 422"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": event_id,
            "nombre": "TEST User",
            "fecha_nacimiento": "01-01-1990",
            "telefono": "+34677000016",
            "newsletter_accepted": True
        })
        assert response.status_code == 422

    def test_create_reservation_message_includes_email_notification(self, api_client, unique_email, event_id):
        """POST /api/reservations response message mentions email"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": event_id,
            "nombre": "TEST Email Msg",
            "fecha_nacimiento": "01-01-1990",
            "telefono": "+34688000017",
            "email": unique_email,
            "newsletter_accepted": True
        })
        data = response.json()
        assert data["success"] is True
        assert "email" in data["message"].lower(), f"Expected 'email' in message, got: {data['message']}"


class TestCSVDownload:
    def test_download_reservations_csv_returns_200(self, event_id):
        """GET /api/admin/events/{id}/reservations/download returns 200 with CSV"""
        response = requests.get(
            f"{BASE_URL}/api/admin/events/{event_id}/reservations/download",
            headers=get_admin_headers()
        )
        assert response.status_code == 200
        assert "text/csv" in response.headers.get("content-type", "")

    def test_download_reservations_csv_has_headers(self, event_id):
        """CSV has expected column headers"""
        response = requests.get(
            f"{BASE_URL}/api/admin/events/{event_id}/reservations/download",
            headers=get_admin_headers()
        )
        content = response.text
        assert "Nombre" in content
        assert "Email" in content
        assert "Fecha Nacimiento" in content or "Teléfono" in content

    def test_download_checked_in_csv_returns_200(self, event_id):
        """GET /api/admin/events/{id}/checked-in/download returns 200 with CSV"""
        response = requests.get(
            f"{BASE_URL}/api/admin/events/{event_id}/checked-in/download",
            headers=get_admin_headers()
        )
        assert response.status_code == 200
        assert "text/csv" in response.headers.get("content-type", "")

    def test_download_reservations_csv_requires_auth(self, api_client, event_id):
        """CSV download endpoint requires admin authentication"""
        response = api_client.get(f"{BASE_URL}/api/admin/events/{event_id}/reservations/download")
        assert response.status_code == 401

    def test_download_checked_in_csv_requires_auth(self, api_client, event_id):
        """Checked-in CSV download requires admin authentication"""
        response = api_client.get(f"{BASE_URL}/api/admin/events/{event_id}/checked-in/download")
        assert response.status_code == 401

    def test_download_nonexistent_event_returns_404(self):
        """CSV download for nonexistent event returns 404"""
        response = requests.get(
            f"{BASE_URL}/api/admin/events/nonexistent-id-xyz/reservations/download",
            headers=get_admin_headers()
        )
        assert response.status_code == 404


class TestEventClosureValidation:
    def test_create_event_with_fecha_hora_evento(self):
        """POST /api/events accepts fecha_hora_evento field"""
        event_name = f"TEST FechaHora Event {uuid.uuid4().hex[:6]}"
        response = requests.post(
            f"{BASE_URL}/api/events",
            json={
                "nombre": event_name,
                "sala": "Test Sala",
                "fecha": "1 de Julio 2026",
                "hora": "23:00h",
                "fecha_hora_evento": "2026-07-01T23:00:00+00:00",
                "direccion": "Test Ave 100",
                "max_tickets": 100,
                "activo": True
            },
            headers=get_admin_headers()
        )
        assert response.status_code == 200
        data = response.json()
        assert "id" in data
        event_id = data["id"]

        # Cleanup
        requests.delete(f"{BASE_URL}/api/events/{event_id}", headers=get_admin_headers())

    def test_reservation_rejected_when_event_past(self, api_client):
        """POST /api/reservations returns 400 when event started < 1 min ago"""
        # Create event that started in the past
        past_event_name = f"TEST Past Event {uuid.uuid4().hex[:6]}"
        create_resp = requests.post(
            f"{BASE_URL}/api/events",
            json={
                "nombre": past_event_name,
                "sala": "Test Sala",
                "fecha": "1 de Enero 2020",
                "hora": "22:00h",
                "fecha_hora_evento": "2020-01-01T22:00:00+00:00",  # in the past
                "direccion": "Test Ave 100",
                "max_tickets": 100,
                "activo": True
            },
            headers=get_admin_headers()
        )
        past_event = create_resp.json()
        event_id = past_event["id"]

        try:
            response = api_client.post(f"{BASE_URL}/api/reservations", json={
                "event_id": event_id,
                "nombre": "TEST User",
                "fecha_nacimiento": "01-01-1990",
                "telefono": "+34600000099",
                "email": f"test_{uuid.uuid4().hex[:8]}@test.com",
                "newsletter_accepted": True
            })
            assert response.status_code == 400
            assert "reservas" in response.json()["detail"].lower()
        finally:
            # Cleanup
            requests.delete(f"{BASE_URL}/api/events/{event_id}", headers=get_admin_headers())
