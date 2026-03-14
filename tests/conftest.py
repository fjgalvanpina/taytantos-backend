import pytest
import requests
import os
import uuid
import base64
from pathlib import Path
from dotenv import load_dotenv

# Load backend .env so ADMIN_USERNAME/ADMIN_PASSWORD are available
_env_path = Path(__file__).parent.parent / '.env'
load_dotenv(_env_path)

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'TAYTANTOS')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'sientelamusica2025@')


@pytest.fixture
def api_client():
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    return session


@pytest.fixture
def admin_client():
    """Session with Basic Auth for admin endpoints"""
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    credentials = base64.b64encode(f"{ADMIN_USERNAME}:{ADMIN_PASSWORD}".encode()).decode()
    session.headers.update({"Authorization": f"Basic {credentials}"})
    return session


@pytest.fixture
def unique_email():
    """Generate a unique email for test isolation"""
    return f"test_{uuid.uuid4().hex[:10]}@testmail.com"


@pytest.fixture
def test_event(admin_client):
    """Create a test event and clean up after test"""
    from datetime import datetime, timedelta, timezone
    # Set event date 7 days in the future to avoid 1-minute restriction
    future_date = datetime.now(timezone.utc) + timedelta(days=7)
    fecha_hora = future_date.isoformat()
    fecha_display = f"{future_date.day} de Diciembre 2026"
    
    event_data = {
        "nombre": f"TEST Event {uuid.uuid4().hex[:6]}",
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


@pytest.fixture
def created_reservation(api_client, unique_email, test_event):
    """Create a reservation for a test event and yield its data"""
    yield_data = {}
    response = api_client.post(f"{BASE_URL}/api/reservations", json={
        "event_id": test_event["id"],
        "nombre": "TEST User",
        "fecha_nacimiento": "15-01-1990",
        "telefono": "+34611000001",
        "email": unique_email,
        "newsletter_accepted": True
    })
    if response.status_code == 200:
        yield_data = response.json()
    yield yield_data


@pytest.fixture
def test_scanner_user(admin_client):
    """Create a test scanner user and clean up after test"""
    username = f"portero_{uuid.uuid4().hex[:6]}"
    user_data = {
        "username": username,
        "password": "puerta123",
        "nombre": f"TEST Portero {username}"
    }
    response = admin_client.post(f"{BASE_URL}/api/admin/scanner-users", json=user_data)
    data = response.json()
    user = data.get("user", {})
    yield user

    # Cleanup
    if user.get("id"):
        admin_client.delete(f"{BASE_URL}/api/admin/scanner-users/{user['id']}")
