import pytest
import requests
import os
import uuid
import base64

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'TAYTANTOS')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'sientelamusica2025@')


class TestAdminLogin:
    def test_admin_login_success(self, api_client):
        """POST /api/admin/login with valid credentials returns success"""
        response = api_client.post(f"{BASE_URL}/api/admin/login", json={
            "username": ADMIN_USERNAME,
            "password": ADMIN_PASSWORD
        })
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "message" in data

    def test_admin_login_wrong_password(self, api_client):
        """POST /api/admin/login with wrong password returns 401"""
        response = api_client.post(f"{BASE_URL}/api/admin/login", json={
            "username": ADMIN_USERNAME,
            "password": "wrongpassword"
        })
        assert response.status_code == 401

    def test_admin_login_wrong_username(self, api_client):
        """POST /api/admin/login with wrong username returns 401"""
        response = api_client.post(f"{BASE_URL}/api/admin/login", json={
            "username": "wronguser",
            "password": ADMIN_PASSWORD
        })
        assert response.status_code == 401


class TestGetEvents:
    def test_get_events_returns_200(self, api_client):
        """GET /api/events returns 200"""
        response = api_client.get(f"{BASE_URL}/api/events")
        assert response.status_code == 200

    def test_get_events_returns_list(self, api_client):
        """GET /api/events returns a list"""
        response = api_client.get(f"{BASE_URL}/api/events")
        data = response.json()
        assert isinstance(data, list)

    def test_get_events_has_required_fields(self, api_client, test_event):
        """GET /api/events events have required fields"""
        response = api_client.get(f"{BASE_URL}/api/events")
        data = response.json()
        assert len(data) > 0
        event = data[0]
        for field in ["id", "nombre", "sala", "fecha", "hora", "direccion", "reservations_count", "remaining_tickets"]:
            assert field in event, f"Missing field: {field}"

    def test_get_events_includes_reservation_counts(self, api_client, test_event):
        """GET /api/events includes reservations_count and remaining_tickets per event"""
        response = api_client.get(f"{BASE_URL}/api/events")
        data = response.json()
        for event in data:
            assert "reservations_count" in event
            assert "remaining_tickets" in event
            assert event["reservations_count"] >= 0
            assert event["remaining_tickets"] >= 0

    def test_get_events_only_active_by_default(self, api_client, admin_client):
        """GET /api/events without include_inactive only returns active events"""
        response = api_client.get(f"{BASE_URL}/api/events")
        data = response.json()
        for event in data:
            assert event["activo"] is True


class TestGetSingleEvent:
    def test_get_event_by_id_returns_200(self, api_client, test_event):
        """GET /api/events/{id} returns 200 for existing event"""
        response = api_client.get(f"{BASE_URL}/api/events/{test_event['id']}")
        assert response.status_code == 200

    def test_get_event_by_id_returns_correct_data(self, api_client, test_event):
        """GET /api/events/{id} returns correct event data"""
        response = api_client.get(f"{BASE_URL}/api/events/{test_event['id']}")
        data = response.json()
        assert data["id"] == test_event["id"]
        assert data["nombre"] == test_event["nombre"]
        assert data["sala"] == test_event["sala"]

    def test_get_event_invalid_id_returns_404(self, api_client):
        """GET /api/events/{id} with non-existent ID returns 404"""
        response = api_client.get(f"{BASE_URL}/api/events/nonexistent-id-12345")
        assert response.status_code == 404


class TestCreateEvent:
    def test_create_event_with_admin_auth(self, admin_client):
        """POST /api/events with admin auth creates event"""
        event_data = {
            "nombre": f"TEST Create {uuid.uuid4().hex[:6]}",
            "sala": "TEST Sala",
            "fecha": "20 de Marzo 2026",
            "hora": "22:00h",
            "direccion": "Test Street 456, Barcelona",
            "max_tickets": 500
        }
        response = admin_client.post(f"{BASE_URL}/api/events", json=event_data)
        assert response.status_code == 200
        data = response.json()
        assert data["id"]
        assert data["nombre"] == event_data["nombre"]
        # Cleanup
        admin_client.delete(f"{BASE_URL}/api/events/{data['id']}")

    def test_create_event_without_auth_returns_401(self, api_client):
        """POST /api/events without auth returns 401"""
        response = api_client.post(f"{BASE_URL}/api/events", json={
            "nombre": "Unauthorized Event",
            "sala": "Test",
            "fecha": "20 de Marzo 2026",
            "hora": "22:00h",
            "direccion": "Test 123"
        })
        assert response.status_code == 401

    def test_created_event_is_retrievable(self, admin_client, api_client):
        """After POST /api/events, can GET the event by id"""
        event_data = {
            "nombre": f"TEST Persist {uuid.uuid4().hex[:6]}",
            "sala": "Sala Persist",
            "fecha": "25 de Abril 2026",
            "hora": "21:00h",
            "direccion": "Persist Av 789"
        }
        create_resp = admin_client.post(f"{BASE_URL}/api/events", json=event_data)
        event_id = create_resp.json()["id"]

        get_resp = api_client.get(f"{BASE_URL}/api/events/{event_id}")
        assert get_resp.status_code == 200
        assert get_resp.json()["nombre"] == event_data["nombre"]
        # Cleanup
        admin_client.delete(f"{BASE_URL}/api/events/{event_id}")


class TestUpdateEvent:
    def test_update_event_with_admin_auth(self, admin_client, test_event):
        """PUT /api/events/{id} with admin auth updates event"""
        new_name = f"TEST Updated {uuid.uuid4().hex[:6]}"
        response = admin_client.put(f"{BASE_URL}/api/events/{test_event['id']}", json={
            "nombre": new_name
        })
        assert response.status_code == 200
        assert response.json()["nombre"] == new_name

    def test_update_event_persists_changes(self, admin_client, api_client, test_event):
        """After PUT /api/events/{id}, GET returns updated data"""
        new_sala = f"TEST Sala Updated {uuid.uuid4().hex[:4]}"
        admin_client.put(f"{BASE_URL}/api/events/{test_event['id']}", json={"sala": new_sala})

        get_resp = api_client.get(f"{BASE_URL}/api/events/{test_event['id']}")
        assert get_resp.json()["sala"] == new_sala

    def test_update_event_without_auth_returns_401(self, api_client, test_event):
        """PUT /api/events/{id} without auth returns 401"""
        response = api_client.put(f"{BASE_URL}/api/events/{test_event['id']}", json={
            "nombre": "Should Not Update"
        })
        assert response.status_code == 401

    def test_update_nonexistent_event_returns_404(self, admin_client):
        """PUT /api/events/{id} with non-existent ID returns 404"""
        response = admin_client.put(f"{BASE_URL}/api/events/nonexistent-id", json={
            "nombre": "Ghost Event"
        })
        assert response.status_code == 404


class TestDeleteEvent:
    def test_delete_event_with_admin_auth(self, admin_client):
        """DELETE /api/events/{id} with admin auth deletes event"""
        # Create a temporary event to delete
        create_resp = admin_client.post(f"{BASE_URL}/api/events", json={
            "nombre": f"TEST Delete Me {uuid.uuid4().hex[:6]}",
            "sala": "Test",
            "fecha": "1 de Mayo 2026",
            "hora": "20:00h",
            "direccion": "Delete St 1"
        })
        event_id = create_resp.json()["id"]

        delete_resp = admin_client.delete(f"{BASE_URL}/api/events/{event_id}")
        assert delete_resp.status_code == 200
        assert delete_resp.json()["success"] is True

    def test_deleted_event_returns_404(self, admin_client, api_client):
        """After DELETE /api/events/{id}, GET returns 404"""
        # Create then delete
        create_resp = admin_client.post(f"{BASE_URL}/api/events", json={
            "nombre": f"TEST Gone {uuid.uuid4().hex[:6]}",
            "sala": "Test",
            "fecha": "2 de Mayo 2026",
            "hora": "20:00h",
            "direccion": "Gone St 2"
        })
        event_id = create_resp.json()["id"]
        admin_client.delete(f"{BASE_URL}/api/events/{event_id}")

        get_resp = api_client.get(f"{BASE_URL}/api/events/{event_id}")
        assert get_resp.status_code == 404

    def test_delete_event_without_auth_returns_401(self, api_client, test_event):
        """DELETE /api/events/{id} without auth returns 401"""
        response = api_client.delete(f"{BASE_URL}/api/events/{test_event['id']}")
        assert response.status_code == 401


class TestEventReservationCount:
    def test_get_count_returns_200(self, api_client, test_event):
        """GET /api/events/{id}/reservations/count returns 200"""
        response = api_client.get(f"{BASE_URL}/api/events/{test_event['id']}/reservations/count")
        assert response.status_code == 200

    def test_get_count_has_required_fields(self, api_client, test_event):
        """Count response has total, remaining, max_tickets"""
        response = api_client.get(f"{BASE_URL}/api/events/{test_event['id']}/reservations/count")
        data = response.json()
        assert "total" in data
        assert "remaining" in data
        assert "max_tickets" in data

    def test_count_total_plus_remaining_equals_max(self, api_client, test_event):
        """total + remaining == max_tickets"""
        response = api_client.get(f"{BASE_URL}/api/events/{test_event['id']}/reservations/count")
        data = response.json()
        assert data["total"] + data["remaining"] == data["max_tickets"]


class TestCreateReservation:
    def test_create_reservation_with_event_id(self, api_client, test_event, unique_email):
        """POST /api/reservations with event_id creates reservation"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Reservista",
            "fecha_nacimiento": "15-01-1990", "telefono": "+34611000001",
            "email": unique_email,
            "newsletter_accepted": True
        })
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["reservation"]["event_id"] == test_event["id"]

    def test_create_reservation_without_event_id_returns_422(self, api_client, unique_email):
        """POST /api/reservations without event_id returns 422"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "nombre": "TEST No Event",
            "fecha_nacimiento": "15-01-1990", "telefono": "+34611000001",
            "email": unique_email,
            "newsletter_accepted": True
        })
        assert response.status_code == 422

    def test_create_reservation_returns_correct_data(self, api_client, test_event, unique_email):
        """POST /api/reservations returns reservation with id, nombre, email, event_id"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST María López",
            "fecha_nacimiento": "15-01-1990", "telefono": "+34611000001",
            "email": unique_email,
            "newsletter_accepted": True
        })
        reservation = response.json()["reservation"]
        assert reservation["id"]
        assert reservation["event_id"] == test_event["id"]
        assert reservation["nombre"] == "TEST María López"
        assert reservation["email"] == unique_email.lower()

    def test_create_reservation_persists_in_db(self, api_client, test_event, unique_email):
        """After creating, can retrieve reservation by id"""
        create_response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Carlos",
            "fecha_nacimiento": "15-01-1990", "telefono": "+34611000001",
            "email": unique_email,
            "newsletter_accepted": True
        })
        reservation_id = create_response.json()["reservation"]["id"]

        get_response = api_client.get(f"{BASE_URL}/api/reservations/{reservation_id}")
        assert get_response.status_code == 200
        assert get_response.json()["id"] == reservation_id

    def test_same_email_can_create_multiple_reservations(self, api_client, test_event, unique_email):
        """Same email can create multiple reservations (up to 5 tickets per reservation)"""
        # First reservation
        response1 = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST First",
            "fecha_nacimiento": "15-01-1990", "telefono": "+34611000001",
            "email": unique_email,
            "newsletter_accepted": True,
            "cantidad": 1
        })
        assert response1.status_code == 200
        
        # Second reservation with same email - should succeed
        unique_email2 = unique_email.replace("@", "_2@")
        response2 = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Second",
            "fecha_nacimiento": "15-01-1990", "telefono": "+34611000001",
            "email": unique_email2,
            "newsletter_accepted": True,
            "cantidad": 2
        })
        assert response2.status_code == 200
        assert response2.json()["cantidad"] == 2

    def test_count_increases_after_reservation(self, api_client, test_event, unique_email):
        """After creating a reservation, event count increases"""
        before = api_client.get(f"{BASE_URL}/api/events/{test_event['id']}/reservations/count").json()
        api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Counter",
            "fecha_nacimiento": "15-01-1990", "telefono": "+34611000001",
            "email": unique_email,
            "newsletter_accepted": True
        })
        after = api_client.get(f"{BASE_URL}/api/events/{test_event['id']}/reservations/count").json()
        assert after["total"] == before["total"] + 1

    def test_create_reservation_invalid_event_returns_404(self, api_client, unique_email):
        """POST with non-existent event_id returns 404"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": "nonexistent-event-id",
            "nombre": "TEST Ghost",
            "fecha_nacimiento": "15-01-1990", "telefono": "+34611000001",
            "email": unique_email,
            "newsletter_accepted": True
        })
        assert response.status_code == 404

    def test_create_reservation_message_references_email(self, api_client, test_event, unique_email):
        """POST /api/reservations response message mentions email"""
        response = api_client.post(f"{BASE_URL}/api/reservations", json={
            "event_id": test_event["id"],
            "nombre": "TEST Email Msg",
            "fecha_nacimiento": "15-01-1990", "telefono": "+34611000001",
            "email": unique_email,
            "newsletter_accepted": True
        })
        data = response.json()
        assert data["success"] is True
        assert "email" in data["message"].lower()
