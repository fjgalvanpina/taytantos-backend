"""
Tests for Mesa/Reservado reservation functionality
"""
import pytest
import requests
import uuid
from datetime import datetime

# Get base URL from environment
import os
BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

@pytest.fixture
def auth_headers():
    """Authentication headers for admin endpoints"""
    import base64
    credentials = base64.b64encode(b"TAYTANTOS:sientelamusica2025@").decode('utf-8')
    return {"Authorization": f"Basic {credentials}"}

@pytest.fixture
def event_with_mesas():
    """Get or create an event with mesas/reservados enabled"""
    response = requests.get(f"{BASE_URL}/api/events")
    assert response.status_code == 200
    events = response.json()
    
    # Find event with mesas enabled
    for event in events:
        if event.get("mesas_enabled") and event.get("reservados_enabled"):
            return event
    
    pytest.skip("No event with mesas/reservados enabled found")


class TestMesasDisponibles:
    """Tests for GET /api/events/{event_id}/mesas/disponibles"""
    
    def test_get_mesas_disponibles_success(self, event_with_mesas):
        """Should return list of mesas with availability status"""
        event_id = event_with_mesas["id"]
        response = requests.get(f"{BASE_URL}/api/events/{event_id}/mesas/disponibles")
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["enabled"] == True
        assert "mesas" in data
        assert "consumicion_minima" in data
        assert "total" in data
        assert "disponibles" in data
        assert data["total"] == event_with_mesas.get("mesas_cantidad", 0)
        assert data["consumicion_minima"] == event_with_mesas.get("mesas_consumicion_minima", 0)
        
        # Verify mesas structure
        if data["mesas"]:
            mesa = data["mesas"][0]
            assert "numero" in mesa
            assert "disponible" in mesa
    
    def test_get_mesas_disponibles_invalid_event(self):
        """Should return 404 for non-existent event"""
        fake_id = str(uuid.uuid4())
        response = requests.get(f"{BASE_URL}/api/events/{fake_id}/mesas/disponibles")
        
        assert response.status_code == 404
    
    def test_mesas_disabled_event(self, auth_headers):
        """Should return enabled: false for event without mesas"""
        # Find an event without mesas enabled
        response = requests.get(f"{BASE_URL}/api/events")
        events = response.json()
        
        event_without_mesas = None
        for event in events:
            if not event.get("mesas_enabled"):
                event_without_mesas = event
                break
        
        if not event_without_mesas:
            pytest.skip("All events have mesas enabled")
        
        response = requests.get(f"{BASE_URL}/api/events/{event_without_mesas['id']}/mesas/disponibles")
        assert response.status_code == 200
        data = response.json()
        assert data["enabled"] == False


class TestReservadosDisponibles:
    """Tests for GET /api/events/{event_id}/reservados/disponibles"""
    
    def test_get_reservados_disponibles_success(self, event_with_mesas):
        """Should return list of reservados with availability status"""
        event_id = event_with_mesas["id"]
        response = requests.get(f"{BASE_URL}/api/events/{event_id}/reservados/disponibles")
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["enabled"] == True
        assert "reservados" in data
        assert "consumicion_minima" in data
        assert "total" in data
        assert "disponibles" in data
        assert data["total"] == event_with_mesas.get("reservados_cantidad", 0)
        assert data["consumicion_minima"] == event_with_mesas.get("reservados_consumicion_minima", 0)
        
        # Verify reservados structure
        if data["reservados"]:
            reservado = data["reservados"][0]
            assert "numero" in reservado
            assert "disponible" in reservado
    
    def test_get_reservados_disponibles_invalid_event(self):
        """Should return 404 for non-existent event"""
        fake_id = str(uuid.uuid4())
        response = requests.get(f"{BASE_URL}/api/events/{fake_id}/reservados/disponibles")
        
        assert response.status_code == 404


class TestMesaReservation:
    """Tests for POST /api/mesas/reservar"""
    
    def test_reserve_mesa_local_payment(self, event_with_mesas, auth_headers):
        """Should create mesa reservation with local payment"""
        event_id = event_with_mesas["id"]
        
        # Get available mesa number
        response = requests.get(f"{BASE_URL}/api/events/{event_id}/mesas/disponibles")
        mesas_data = response.json()
        available_mesa = None
        for mesa in mesas_data.get("mesas", []):
            if mesa.get("disponible"):
                available_mesa = mesa["numero"]
                break
        
        if not available_mesa:
            pytest.skip("No available mesas")
        
        unique_email = f"test_mesa_{uuid.uuid4().hex[:8]}@example.com"
        payload = {
            "event_id": event_id,
            "tipo": "mesa",
            "numero_mesa": available_mesa,
            "nombre": "TEST_Mesa User",
            "email": unique_email,
            "telefono": "600111222",
            "num_personas": 4,
            "metodo_pago": "local"
        }
        
        response = requests.post(f"{BASE_URL}/api/mesas/reservar", json=payload)
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True
        assert data["requires_payment"] == False
        assert data["reservation"]["numero_mesa"] == available_mesa
        assert data["reservation"]["metodo_pago"] == "local"
        
        # Cleanup
        reservation_id = data["reservation"]["id"]
        requests.delete(f"{BASE_URL}/api/admin/mesas/{reservation_id}", headers=auth_headers)
    
    def test_reserve_reservado_local_payment(self, event_with_mesas, auth_headers):
        """Should create reservado reservation with local payment"""
        event_id = event_with_mesas["id"]
        
        # Get available reservado number
        response = requests.get(f"{BASE_URL}/api/events/{event_id}/reservados/disponibles")
        reservados_data = response.json()
        available_reservado = None
        for reservado in reservados_data.get("reservados", []):
            if reservado.get("disponible"):
                available_reservado = reservado["numero"]
                break
        
        if not available_reservado:
            pytest.skip("No available reservados")
        
        unique_email = f"test_reservado_{uuid.uuid4().hex[:8]}@example.com"
        payload = {
            "event_id": event_id,
            "tipo": "reservado",
            "numero_mesa": available_reservado,
            "nombre": "TEST_Reservado User",
            "email": unique_email,
            "telefono": "600333444",
            "num_personas": 5,
            "metodo_pago": "local"
        }
        
        response = requests.post(f"{BASE_URL}/api/mesas/reservar", json=payload)
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True
        assert data["reservation"]["tipo"] == "reservado"
        
        # Cleanup
        reservation_id = data["reservation"]["id"]
        requests.delete(f"{BASE_URL}/api/admin/mesas/{reservation_id}", headers=auth_headers)
    
    def test_reserve_mesa_online_payment(self, event_with_mesas, auth_headers):
        """Should create checkout session for online payment"""
        event_id = event_with_mesas["id"]
        
        # Get available mesa number
        response = requests.get(f"{BASE_URL}/api/events/{event_id}/mesas/disponibles")
        mesas_data = response.json()
        available_mesa = None
        for mesa in mesas_data.get("mesas", []):
            if mesa.get("disponible"):
                available_mesa = mesa["numero"]
                break
        
        if not available_mesa:
            pytest.skip("No available mesas")
        
        unique_email = f"test_mesa_online_{uuid.uuid4().hex[:8]}@example.com"
        payload = {
            "event_id": event_id,
            "tipo": "mesa",
            "numero_mesa": available_mesa,
            "nombre": "TEST_Online Mesa User",
            "email": unique_email,
            "telefono": "600555666",
            "num_personas": 3,
            "metodo_pago": "online"
        }
        
        response = requests.post(
            f"{BASE_URL}/api/mesas/reservar", 
            json=payload,
            headers={"Origin": "https://ty-bookings.preview.emergentagent.com"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True
        assert data["requires_payment"] == True
        assert "checkout_url" in data
        assert data["reservation"]["payment_session_id"] is not None
        
        # Cleanup
        reservation_id = data["reservation"]["id"]
        requests.delete(f"{BASE_URL}/api/admin/mesas/{reservation_id}", headers=auth_headers)
    
    def test_reserve_already_taken_mesa(self, event_with_mesas, auth_headers):
        """Should fail to reserve already taken mesa"""
        event_id = event_with_mesas["id"]
        
        # Get admin mesas to find a reserved one
        response = requests.get(
            f"{BASE_URL}/api/admin/events/{event_id}/mesas", 
            headers=auth_headers
        )
        admin_data = response.json()
        
        reserved_mesa = None
        if admin_data.get("mesas"):
            reserved_mesa = admin_data["mesas"][0]["numero_mesa"]
        
        if not reserved_mesa:
            pytest.skip("No reserved mesas to test")
        
        unique_email = f"test_duplicate_{uuid.uuid4().hex[:8]}@example.com"
        payload = {
            "event_id": event_id,
            "tipo": "mesa",
            "numero_mesa": reserved_mesa,
            "nombre": "TEST_Duplicate User",
            "email": unique_email,
            "telefono": "600777888",
            "num_personas": 2,
            "metodo_pago": "local"
        }
        
        response = requests.post(f"{BASE_URL}/api/mesas/reservar", json=payload)
        
        assert response.status_code == 400
        assert "ya está reservada" in response.json().get("detail", "")
    
    def test_reserve_invalid_mesa_number(self, event_with_mesas):
        """Should fail with invalid mesa number"""
        event_id = event_with_mesas["id"]
        
        payload = {
            "event_id": event_id,
            "tipo": "mesa",
            "numero_mesa": 999,  # Invalid number
            "nombre": "TEST_Invalid Mesa",
            "email": "test@example.com",
            "telefono": "600999000",
            "num_personas": 2,
            "metodo_pago": "local"
        }
        
        response = requests.post(f"{BASE_URL}/api/mesas/reservar", json=payload)
        
        assert response.status_code == 400
        assert "inválido" in response.json().get("detail", "").lower()
    
    def test_reserve_mesa_max_personas(self, event_with_mesas):
        """Should fail when num_personas exceeds 6"""
        event_id = event_with_mesas["id"]
        
        # Get available mesa
        response = requests.get(f"{BASE_URL}/api/events/{event_id}/mesas/disponibles")
        mesas_data = response.json()
        available_mesa = None
        for mesa in mesas_data.get("mesas", []):
            if mesa.get("disponible"):
                available_mesa = mesa["numero"]
                break
        
        if not available_mesa:
            pytest.skip("No available mesas")
        
        payload = {
            "event_id": event_id,
            "tipo": "mesa",
            "numero_mesa": available_mesa,
            "nombre": "TEST_Max Personas",
            "email": "test@example.com",
            "telefono": "600111000",
            "num_personas": 7,  # Exceeds max of 6
            "metodo_pago": "local"
        }
        
        response = requests.post(f"{BASE_URL}/api/mesas/reservar", json=payload)
        
        # Pydantic validation returns 422, server-side check returns 400
        assert response.status_code in [400, 422]
    
    def test_reserve_mesa_event_not_found(self):
        """Should return 404 for non-existent event"""
        fake_id = str(uuid.uuid4())
        
        payload = {
            "event_id": fake_id,
            "tipo": "mesa",
            "numero_mesa": 1,
            "nombre": "TEST_Nonexistent Event",
            "email": "test@example.com",
            "telefono": "600222000",
            "num_personas": 2,
            "metodo_pago": "local"
        }
        
        response = requests.post(f"{BASE_URL}/api/mesas/reservar", json=payload)
        
        assert response.status_code == 404


class TestAdminMesasEndpoints:
    """Tests for admin mesa management endpoints"""
    
    def test_get_admin_mesas_authenticated(self, event_with_mesas, auth_headers):
        """Should return mesas and reservados with stats when authenticated"""
        event_id = event_with_mesas["id"]
        response = requests.get(
            f"{BASE_URL}/api/admin/events/{event_id}/mesas",
            headers=auth_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert "mesas" in data
        assert "reservados" in data
        assert "stats" in data
        
        stats = data["stats"]
        assert "total_mesas" in stats
        assert "total_reservados" in stats
        assert "mesas_pagadas" in stats
        assert "reservados_pagados" in stats
        assert "total_personas_mesas" in stats
        assert "total_personas_reservados" in stats
    
    def test_get_admin_mesas_unauthenticated(self, event_with_mesas):
        """Should return 401 when not authenticated"""
        event_id = event_with_mesas["id"]
        response = requests.get(f"{BASE_URL}/api/admin/events/{event_id}/mesas")
        
        assert response.status_code == 401
    
    def test_delete_mesa_reservation(self, event_with_mesas, auth_headers):
        """Should delete a mesa reservation"""
        event_id = event_with_mesas["id"]
        
        # First create a reservation to delete
        response = requests.get(f"{BASE_URL}/api/events/{event_id}/mesas/disponibles")
        mesas_data = response.json()
        available_mesa = None
        for mesa in mesas_data.get("mesas", []):
            if mesa.get("disponible"):
                available_mesa = mesa["numero"]
                break
        
        if not available_mesa:
            pytest.skip("No available mesas")
        
        unique_email = f"test_delete_{uuid.uuid4().hex[:8]}@example.com"
        payload = {
            "event_id": event_id,
            "tipo": "mesa",
            "numero_mesa": available_mesa,
            "nombre": "TEST_Delete Mesa",
            "email": unique_email,
            "telefono": "600333000",
            "num_personas": 2,
            "metodo_pago": "local"
        }
        
        response = requests.post(f"{BASE_URL}/api/mesas/reservar", json=payload)
        assert response.status_code == 200
        reservation_id = response.json()["reservation"]["id"]
        
        # Delete the reservation
        response = requests.delete(
            f"{BASE_URL}/api/admin/mesas/{reservation_id}",
            headers=auth_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True
        
        # Verify mesa is now available again
        response = requests.get(f"{BASE_URL}/api/events/{event_id}/mesas/disponibles")
        mesas_data = response.json()
        for mesa in mesas_data.get("mesas", []):
            if mesa["numero"] == available_mesa:
                assert mesa["disponible"] == True
                break
    
    def test_delete_nonexistent_reservation(self, auth_headers):
        """Should return 404 when deleting non-existent reservation"""
        fake_id = str(uuid.uuid4())
        response = requests.delete(
            f"{BASE_URL}/api/admin/mesas/{fake_id}",
            headers=auth_headers
        )
        
        assert response.status_code == 404


class TestMesaPaymentStatus:
    """Tests for GET /api/mesas/payment-status/{session_id}"""
    
    def test_payment_status_invalid_session(self):
        """Should return error for invalid session ID"""
        response = requests.get(f"{BASE_URL}/api/mesas/payment-status/invalid_session_id")
        
        # Should return 404 or 500 depending on Stripe response
        assert response.status_code in [404, 500]


class TestEventConfiguration:
    """Tests for event mesa/reservado configuration"""
    
    def test_event_has_mesa_config_fields(self, event_with_mesas):
        """Event should have mesa configuration fields"""
        assert "mesas_enabled" in event_with_mesas
        assert "mesas_cantidad" in event_with_mesas
        assert "mesas_consumicion_minima" in event_with_mesas
        assert "reservados_enabled" in event_with_mesas
        assert "reservados_cantidad" in event_with_mesas
        assert "reservados_consumicion_minima" in event_with_mesas
        
        assert event_with_mesas["mesas_enabled"] == True
        assert event_with_mesas["mesas_cantidad"] > 0
        assert event_with_mesas["mesas_consumicion_minima"] > 0
        assert event_with_mesas["reservados_enabled"] == True
        assert event_with_mesas["reservados_cantidad"] > 0
        assert event_with_mesas["reservados_consumicion_minima"] > 0
    
    def test_update_event_mesa_config(self, event_with_mesas, auth_headers):
        """Should be able to update mesa configuration via PUT"""
        event_id = event_with_mesas["id"]
        
        # Get current values
        original_cantidad = event_with_mesas["mesas_cantidad"]
        
        # Update mesa cantidad
        new_cantidad = original_cantidad + 1
        payload = {
            "mesas_cantidad": new_cantidad
        }
        
        response = requests.put(
            f"{BASE_URL}/api/events/{event_id}",
            json=payload,
            headers=auth_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["mesas_cantidad"] == new_cantidad
        
        # Restore original value
        payload = {"mesas_cantidad": original_cantidad}
        requests.put(
            f"{BASE_URL}/api/events/{event_id}",
            json=payload,
            headers=auth_headers
        )
