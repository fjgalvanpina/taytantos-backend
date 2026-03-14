from fastapi import FastAPI, APIRouter, HTTPException, Depends, UploadFile, File, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
import asyncio
import base64
import io
import csv
import secrets
import shutil
from pathlib import Path
from pydantic import BaseModel, Field, EmailStr, ConfigDict
from typing import Optional, List, Any, Dict
import uuid
from datetime import datetime, timezone, timedelta
import qrcode
import resend
from emergentintegrations.payments.stripe.checkout import StripeCheckout, CheckoutSessionResponse, CheckoutStatusResponse, CheckoutSessionRequest
import cloudinary
import cloudinary.uploader

ROOT_DIR = Path(__file__).parent
stripe_checkout = None  # Will be initialized when needed
UPLOADS_DIR = ROOT_DIR / "uploads"
UPLOADS_DIR.mkdir(exist_ok=True)

load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Resend configuration
resend.api_key = os.environ.get('RESEND_API_KEY')
SENDER_EMAIL = os.environ.get('SENDER_EMAIL', 'onboarding@resend.dev')

# Admin credentials
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'taytantos2025')

# Stripe configuration
STRIPE_API_KEY = os.environ.get('STRIPE_API_KEY')

# Cloudinary configuration (for permanent image storage)
cloudinary.config(
    cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
    api_key=os.environ.get("CLOUDINARY_API_KEY"),
    api_secret=os.environ.get("CLOUDINARY_API_SECRET"),
    secure=True
)

# Create the main app
app = FastAPI()

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# Security
security = HTTPBasic()

async def init_superuser():
    """Initialize or update superuser in database"""
    import hashlib
    password_hash = hashlib.sha256(ADMIN_PASSWORD.encode()).hexdigest()
    
    # Always update or create superuser with current env credentials
    await db.superuser.update_one(
        {},  # Match any superuser (there should be only one)
        {
            "$set": {
                "username": ADMIN_USERNAME,
                "password_hash": password_hash,
                "nombre": "Administrador Principal",
                "email": "",
                "updated_at": datetime.now(timezone.utc).isoformat()
            },
            "$setOnInsert": {
                "created_at": datetime.now(timezone.utc).isoformat()
            }
        },
        upsert=True  # Create if not exists
    )
    logger.info(f"Superuser '{ADMIN_USERNAME}' initialized/updated in database")

async def verify_admin(credentials: HTTPBasicCredentials = Depends(security)):
    import hashlib
    password_hash = hashlib.sha256(credentials.password.encode()).hexdigest()
    
    # Check superuser in database
    superuser = await db.superuser.find_one({
        "username": credentials.username,
        "password_hash": password_hash
    }, {"_id": 0})
    
    if superuser:
        return credentials.username
    
    # Check additional admin users in database
    admin_user = await db.admin_users.find_one({
        "username": credentials.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if admin_user:
        return credentials.username
    
    raise HTTPException(
        status_code=401,
        detail="Credenciales incorrectas",
        headers={"WWW-Authenticate": "Basic"},
    )

async def verify_scanner_or_admin(credentials: HTTPBasicCredentials = Depends(security)):
    import hashlib
    password_hash = hashlib.sha256(credentials.password.encode()).hexdigest()
    
    # Check superuser
    superuser = await db.superuser.find_one({
        "username": credentials.username,
        "password_hash": password_hash
    }, {"_id": 0})
    
    if superuser:
        return credentials.username
    
    # Check admin users
    admin_user = await db.admin_users.find_one({
        "username": credentials.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if admin_user:
        return credentials.username
    
    # Check scanner users
    scanner_user = await db.scanner_users.find_one({
        "username": credentials.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if scanner_user:
        return credentials.username
    
    raise HTTPException(
        status_code=401,
        detail="Credenciales incorrectas",
        headers={"WWW-Authenticate": "Basic"},
    )

async def verify_aforo(credentials: HTTPBasicCredentials = Depends(security)):
    """Verify aforo user credentials (read-only access to stats)"""
    import hashlib
    password_hash = hashlib.sha256(credentials.password.encode()).hexdigest()
    
    # Check aforo users in database
    aforo_user = await db.aforo_users.find_one({
        "username": credentials.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if aforo_user:
        return credentials.username
    
    # Admins can also access aforo stats
    correct_username = secrets.compare_digest(credentials.username, ADMIN_USERNAME)
    correct_password = secrets.compare_digest(credentials.password, ADMIN_PASSWORD)
    if correct_username and correct_password:
        return credentials.username
    
    admin_user = await db.admin_users.find_one({
        "username": credentials.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if admin_user:
        return credentials.username
    
    raise HTTPException(
        status_code=401,
        detail="Credenciales incorrectas",
        headers={"WWW-Authenticate": "Basic"},
    )

async def verify_admin_or_gestor(credentials: HTTPBasicCredentials = Depends(security)):
    """Verify admin or gestor user credentials"""
    import hashlib
    password_hash = hashlib.sha256(credentials.password.encode()).hexdigest()
    
    # Check superuser in database
    superuser = await db.superuser.find_one({
        "username": credentials.username,
        "password_hash": password_hash
    }, {"_id": 0})
    
    if superuser:
        return {"username": credentials.username, "role": "superuser", "eventos": None}
    
    # Check admin users
    admin_user = await db.admin_users.find_one({
        "username": credentials.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if admin_user:
        return {"username": credentials.username, "role": "admin", "eventos": None}
    
    # Check gestor users
    gestor_user = await db.gestor_users.find_one({
        "username": credentials.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if gestor_user:
        return {
            "username": credentials.username, 
            "role": "gestor", 
            "eventos": gestor_user.get("eventos_asignados", []),
            "puede_gestionar_eventos": gestor_user.get("puede_gestionar_eventos", False),
            "puede_escanear": gestor_user.get("puede_escanear", False),
            "puede_ver_aforo": gestor_user.get("puede_ver_aforo", False)
        }
    
    raise HTTPException(
        status_code=401,
        detail="Credenciales incorrectas",
        headers={"WWW-Authenticate": "Basic"},
    )

# Define Models
class EventCreate(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=200)
    sala: str = Field(..., min_length=2, max_length=200)
    fecha: str = Field(..., min_length=2, max_length=100)
    hora: str = Field(..., min_length=2, max_length=50)
    fecha_hora_evento: Optional[str] = None  # ISO format for validation
    direccion: str = Field(..., min_length=2, max_length=300)
    flyer_url: Optional[str] = None
    max_tickets: int = Field(default=2000, ge=1, le=100000)
    activo: bool = True

class EventUpdate(BaseModel):
    nombre: Optional[str] = None
    sala: Optional[str] = None
    fecha: Optional[str] = None
    hora: Optional[str] = None
    fecha_hora_evento: Optional[str] = None
    direccion: Optional[str] = None
    flyer_url: Optional[str] = None
    max_tickets: Optional[int] = None
    activo: Optional[bool] = None
    entradas_activas: Optional[bool] = None
    mensaje_desactivacion: Optional[str] = None
    # Tramos configuration
    tramos_enabled: Optional[bool] = None
    tramos_visible: Optional[bool] = None
    tramos: Optional[List[dict]] = None
    # Payment configuration
    precio: Optional[float] = None  # Price in EUR (None = free entry)
    pago_habilitado: Optional[bool] = None
    # Mesas configuration
    mesas_enabled: Optional[bool] = None
    mesas_cantidad: Optional[int] = None
    mesas_consumicion_minima: Optional[float] = None
    mesas_max_personas: Optional[int] = None
    # Reservados configuration
    reservados_enabled: Optional[bool] = None
    reservados_cantidad: Optional[int] = None
    reservados_consumicion_minima: Optional[float] = None
    reservados_max_personas: Optional[int] = None

class Event(BaseModel):
    model_config = ConfigDict(extra="ignore")
    
    id: str
    nombre: str
    sala: str
    fecha: str
    hora: str
    fecha_hora_evento: Optional[str] = None
    direccion: str
    flyer_url: Optional[str] = None
    max_tickets: int = 2000
    activo: bool = True
    entradas_activas: bool = True
    mensaje_desactivacion: Optional[str] = None
    # Tramos configuration
    tramos_enabled: bool = False
    tramos_visible: bool = True
    tramos: Optional[List[dict]] = None
    # Payment configuration
    precio: Optional[float] = None  # Price in EUR (None = free entry)
    pago_habilitado: bool = False
    # Mesas configuration
    mesas_enabled: bool = False
    mesas_cantidad: int = 0
    mesas_consumicion_minima: float = 0.0
    mesas_max_personas: int = 6
    # Reservados configuration
    reservados_enabled: bool = False
    reservados_cantidad: int = 0
    reservados_consumicion_minima: float = 0.0
    reservados_max_personas: int = 6
    created_at: str

class EventWithCount(Event):
    reservations_count: int = 0
    remaining_tickets: int = 0
    checked_in_count: int = 0

class ReservationCreate(BaseModel):
    event_id: str
    nombre: str = Field(..., min_length=2, max_length=100)
    fecha_nacimiento: str = Field(..., min_length=10, max_length=10)  # YYYY-MM-DD
    telefono: str = Field(..., min_length=9, max_length=20)
    email: EmailStr
    newsletter_accepted: bool = True
    cantidad: int = Field(default=1, ge=1, le=5)  # 1 to 5 tickets
    rrpp_code: Optional[str] = None  # Tracking code for RRPP

class Reservation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    
    id: str
    event_id: str
    nombre: str
    fecha_nacimiento: Optional[str] = None
    telefono: Optional[str] = None
    email: EmailStr
    newsletter_accepted: bool = False
    created_at: str
    checked_in: Optional[bool] = False
    checked_in_at: Optional[str] = None
    tramo: Optional[str] = None  # Tramo assigned to this reservation
    rrpp_code: Optional[str] = None  # RRPP tracking code
    # Backward compatibility - edad can be string or int
    edad: Optional[Any] = None

class ReservationResponse(BaseModel):
    success: bool
    reservation: Optional[Reservation] = None
    reservations: Optional[List[Reservation]] = None  # Multiple reservations
    message: str = ""
    cantidad: int = 1

class CountResponse(BaseModel):
    total: int
    remaining: int
    max_tickets: int

# Payment Models
class PaymentCheckoutRequest(BaseModel):
    event_id: str
    cantidad: int = Field(default=1, ge=1, le=5)
    nombre: str
    fecha_nacimiento: str
    telefono: str
    email: EmailStr
    newsletter_accepted: bool = True
    rrpp_code: Optional[str] = None
    origin_url: str  # Frontend origin for redirect URLs

class PaymentTransaction(BaseModel):
    model_config = ConfigDict(extra="ignore")
    
    id: str
    session_id: str
    event_id: str
    event_name: str
    email: str
    nombre: str
    cantidad: int
    amount: float
    currency: str = "eur"
    status: str = "pending"  # pending, completed, cancelled, expired
    payment_status: str = "initiated"  # initiated, paid, unpaid, failed
    metadata: dict = {}
    created_at: str
    updated_at: Optional[str] = None

# Mesa/Reservado Reservation Models
class MesaReservationCreate(BaseModel):
    event_id: str
    tipo: str = "mesa"  # "mesa" or "reservado"
    numero_mesa: int
    nombre: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    telefono: str = Field(..., min_length=9, max_length=20)
    num_personas: int = Field(..., ge=1)  # Max validated against event config
    metodo_pago: str = "local"  # "online" or "local"

class MesaReservation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    
    id: str
    event_id: str
    tipo: str  # "mesa" or "reservado"
    numero_mesa: int
    nombre: str
    email: str
    telefono: str
    num_personas: int
    consumicion_minima: float
    metodo_pago: str  # "online" or "local"
    pagado: bool = False
    payment_session_id: Optional[str] = None
    created_at: str

class MesaReservationResponse(BaseModel):
    success: bool
    reservation: Optional[MesaReservation] = None
    message: str = ""

class AdminLoginRequest(BaseModel):
    username: str
    password: str

class AdminLoginResponse(BaseModel):
    success: bool
    message: str
    is_admin: bool = False
    role: str = ""  # superuser, admin, scanner, aforo, gestor
    redirect_url: str = ""  # URL to redirect after login
    nombre: str = ""

# Admin User Models
class AdminUserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=100)
    nombre: str = Field(..., min_length=2, max_length=100)
    email: str = Field(default="")

class AdminUserUpdate(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    nombre: Optional[str] = None
    email: Optional[str] = None
    activo: Optional[bool] = None

# Scanner User Models
class ScannerUserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=100)
    nombre: str = Field(..., min_length=2, max_length=100)
    email: str = Field(default="")

class ScannerUserUpdate(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    nombre: Optional[str] = None
    email: Optional[str] = None
    activo: Optional[bool] = None

class ScannerUser(BaseModel):
    model_config = ConfigDict(extra="ignore")
    
    id: str
    username: str
    nombre: str
    email: str = ""
    activo: bool = True
    created_at: str

class ScannerUserResponse(BaseModel):
    success: bool
    user: Optional[ScannerUser] = None
    message: str = ""

# Aforo User Models (Control de aforo - solo lectura)
class AforoUserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=100)
    nombre: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=100)
    eventos_asignados: List[str] = Field(default=[])  # List of event IDs

class AforoUserUpdate(BaseModel):
    password: Optional[str] = None
    nombre: Optional[str] = None
    email: Optional[str] = None
    activo: Optional[bool] = None
    eventos_asignados: Optional[List[str]] = None

class AforoUser(BaseModel):
    model_config = ConfigDict(extra="ignore")
    
    id: str
    username: str
    nombre: str
    email: str = ""
    activo: bool = True
    eventos_asignados: List[str] = []
    created_at: str

class AforoStatsResponse(BaseModel):
    event_id: str
    event_name: str
    total_reservas: int
    total_validadas: int
    total_disponibles: int
    max_tickets: int
    porcentaje_ocupacion: float
    tramos: Optional[List[dict]] = None

# Gestor User Models (users with custom privileges)
class GestorUserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=100)
    nombre: str = Field(..., min_length=2, max_length=100)
    email: str = Field(default="")
    puede_gestionar_eventos: bool = Field(default=False)
    puede_ver_aforo: bool = Field(default=False)
    puede_escanear: bool = Field(default=False)
    eventos_asignados: List[str] = Field(default=[])

class GestorUserUpdate(BaseModel):
    password: Optional[str] = None
    nombre: Optional[str] = None
    email: Optional[str] = None
    activo: Optional[bool] = None
    puede_gestionar_eventos: Optional[bool] = None
    puede_ver_aforo: Optional[bool] = None
    puede_escanear: Optional[bool] = None
    eventos_asignados: Optional[List[str]] = None

# RRPP (Relaciones Públicas) Models
class RRPPCreate(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=100)
    telefono: str = Field(default="")
    email: str = Field(default="")
    evento_id: str = Field(...)

class RRPPUpdate(BaseModel):
    nombre: Optional[str] = None
    telefono: Optional[str] = None
    email: Optional[str] = None
    activo: Optional[bool] = None

# Configure logging first
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Helper functions
def generate_qr_base64(data: str) -> str:
    """Generate QR code and return as base64 string"""
    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    
    buffer = io.BytesIO()
    img.save(buffer, format='PNG')
    buffer.seek(0)
    return base64.b64encode(buffer.read()).decode('utf-8')

async def send_ticket_email(reservation: dict, event: dict):
    """Send email with QR code ticket"""
    qr_data = f"TAYTANTOS-{reservation['id']}"
    qr_base64 = generate_qr_base64(qr_data)
    
    # Calculate valid until time (1 minute before event)
    valid_until_time = event.get('hora', 'N/A')
    if event.get('fecha_hora_evento'):
        try:
            event_dt = datetime.fromisoformat(event['fecha_hora_evento'].replace('Z', '+00:00'))
            valid_dt = event_dt - timedelta(minutes=1)
            valid_until_time = valid_dt.strftime('%H:%Mh')
        except:
            pass
    elif event.get('hora'):
        # Parse hora like "23:00h" and subtract 1 minute
        import re
        match = re.match(r'(\d{1,2}):(\d{2})', event['hora'])
        if match:
            hours, minutes = int(match.group(1)), int(match.group(2))
            minutes -= 1
            if minutes < 0:
                minutes = 59
                hours -= 1
                if hours < 0:
                    hours = 23
            valid_until_time = f"{hours:02d}:{minutes:02d}h"
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <link href="https://fonts.cdnfonts.com/css/blanka" rel="stylesheet">
    </head>
    <body style="margin: 0; padding: 0; background-color: #050505; font-family: Arial, sans-serif;">
        <table width="100%" cellpadding="0" cellspacing="0" style="background-color: #050505; padding: 40px 20px;">
            <tr>
                <td align="center">
                    <table width="500" cellpadding="0" cellspacing="0" style="background-color: #121212; border-left: 4px solid #ec00e8;">
                        <tr>
                            <td style="padding: 30px; text-align: center; border-bottom: 1px solid #27272a;">
                                <h1 style="margin: 0; color: #ec00e8; font-size: 32px; letter-spacing: 4px; text-transform: uppercase; font-family: 'Blanka', sans-serif;">
                                    TAYTANTOS
                                </h1>
                                <p style="margin: 10px 0 0; color: #a1a1aa; font-size: 12px; letter-spacing: 2px; text-transform: uppercase;">
                                    ¡¡SIENTE LA MÚSICA!!
                                </p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 30px; text-align: center;">
                                <h2 style="margin: 0 0 10px; color: #00ff9d; font-size: 24px; text-transform: uppercase;">
                                    ¡Reserva Confirmada!
                                </h2>
                                <p style="margin: 0; color: #a1a1aa; font-size: 14px;">
                                    Presenta este código QR en la entrada
                                </p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 0 30px 30px; text-align: center;">
                                <div style="display: inline-block; background: #ffffff; padding: 20px; border: 2px solid #ec00e8;">
                                    <img src="cid:qrcode" alt="QR Code" width="200" height="200" style="display: block;">
                                </div>
                                <p style="margin: 15px 0 0; color: #a1a1aa; font-size: 12px;">
                                    📲 Mantén pulsada la imagen para guardarla en tu dispositivo
                                </p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 0 30px 30px;">
                                <table width="100%" cellpadding="0" cellspacing="0" style="background-color: #1a1a1a; padding: 20px;">
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">EVENTO</span><br>
                                            <span style="color: #ffffff; font-size: 16px; font-weight: bold;">{event['nombre']}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">LUGAR</span><br>
                                            <span style="color: #ffffff; font-size: 14px;">{event['sala']}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">FECHA Y HORA</span><br>
                                            <span style="color: #ffffff; font-size: 14px;">{event['fecha']} - {event['hora']}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">ENTRADA VÁLIDA HASTA</span><br>
                                            <span style="color: #00f3ff; font-size: 14px; font-weight: bold;">{valid_until_time}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">DIRECCIÓN</span><br>
                                            <a href="https://www.google.com/maps/search/?api=1&query={event['direccion'].replace(' ', '+')}" style="color: #00f3ff; font-size: 14px; text-decoration: underline;">{event['direccion']} →</a>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0;">
                                            <span style="color: #a1a1aa; font-size: 12px;">NOMBRE</span><br>
                                            <span style="color: #ffffff; font-size: 14px;">{reservation['nombre']}</span>
                                        </td>
                                    </tr>
                                </table>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 0 30px 20px; text-align: center;">
                                <a href="https://www.google.com/maps/search/?api=1&query={event['direccion'].replace(' ', '+')}" style="display: inline-block; background-color: #00f3ff; color: #000000; font-weight: bold; font-size: 14px; padding: 12px 24px; text-transform: uppercase; letter-spacing: 1px; text-decoration: none;">
                                    📍 Ver Ubicación en Google Maps
                                </a>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 0 30px 30px; text-align: center;">
                                <span style="display: inline-block; background-color: #ec00e8; color: #000000; font-weight: bold; font-size: 14px; padding: 8px 20px; text-transform: uppercase; letter-spacing: 2px;">
                                    Entrada Gratuita
                                </span>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 20px 30px; text-align: center; border-top: 1px solid #27272a;">
                                <p style="margin: 0; color: #71717a; font-size: 12px;">
                                    ID Reserva: {reservation['id'][:8].upper()}
                                </p>
                                <p style="margin: 10px 0 0; color: #71717a; font-size: 11px;">
                                    © 2025 TAYTANTOS - Todos los derechos reservados
                                </p>
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """
    
    try:
        params = {
            "from": SENDER_EMAIL,
            "to": [reservation['email']],
            "subject": f"🎉 Tu entrada para {event['nombre']} - TAYTANTOS",
            "html": html_content,
            "attachments": [
                {
                    "filename": f"entrada-taytantos-{reservation['id'][:8]}.png",
                    "content": qr_base64,
                    "content_type": "image/png",
                    "content_id": "qrcode"
                }
            ]
        }
        
        await asyncio.to_thread(resend.Emails.send, params)
        logger.info(f"Email sent successfully to {reservation['email']}")
        return True
    except Exception as e:
        logger.error(f"Failed to send email to {reservation['email']}: {str(e)}")
        return False

async def send_ticket_email_multiple(reservations: list, event: dict):
    """Send email with multiple QR codes for bulk reservations"""
    if not reservations:
        return False
    
    # Use the first reservation for common info
    first_reservation = reservations[0]
    num_tickets = len(reservations)
    
    # Calculate valid until time (1 minute before event)
    valid_until_time = event.get('hora', 'N/A')
    if event.get('fecha_hora_evento'):
        try:
            event_dt = datetime.fromisoformat(event['fecha_hora_evento'].replace('Z', '+00:00'))
            valid_dt = event_dt - timedelta(minutes=1)
            valid_until_time = valid_dt.strftime('%H:%Mh')
        except:
            pass
    elif event.get('hora'):
        import re
        match = re.match(r'(\d{1,2}):(\d{2})', event['hora'])
        if match:
            hours, minutes = int(match.group(1)), int(match.group(2))
            minutes -= 1
            if minutes < 0:
                minutes = 59
                hours -= 1
                if hours < 0:
                    hours = 23
            valid_until_time = f"{hours:02d}:{minutes:02d}h"
    
    # Generate QR codes for all reservations
    qr_codes_html = ""
    attachments = []
    
    for i, reservation in enumerate(reservations):
        qr_data = f"TAYTANTOS-{reservation['id']}"
        qr_base64 = generate_qr_base64(qr_data)
        
        qr_codes_html += f"""
        <div style="display: inline-block; text-align: center; margin: 10px; padding: 15px; background: #1a1a1a; border: 1px solid #27272a;">
            <p style="margin: 0 0 10px; color: #ec00e8; font-weight: bold;">Entrada {i + 1} de {num_tickets}</p>
            <div style="background: #ffffff; padding: 15px; display: inline-block;">
                <img src="cid:qrcode{i}" alt="QR Code {i + 1}" width="150" height="150" style="display: block;">
            </div>
            <p style="margin: 10px 0 0; color: #71717a; font-size: 10px;">ID: {reservation['id'][:8].upper()}</p>
        </div>
        """
        
        attachments.append({
            "filename": f"entrada-taytantos-{reservation['id'][:8]}.png",
            "content": qr_base64,
            "content_type": "image/png",
            "content_id": f"qrcode{i}"
        })
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <link href="https://fonts.cdnfonts.com/css/blanka" rel="stylesheet">
    </head>
    <body style="margin: 0; padding: 0; background-color: #050505; font-family: Arial, sans-serif;">
        <table width="100%" cellpadding="0" cellspacing="0" style="background-color: #050505; padding: 40px 20px;">
            <tr>
                <td align="center">
                    <table width="600" cellpadding="0" cellspacing="0" style="background-color: #121212; border-left: 4px solid #ec00e8;">
                        <tr>
                            <td style="padding: 30px; text-align: center; border-bottom: 1px solid #27272a;">
                                <h1 style="margin: 0; color: #ec00e8; font-size: 32px; letter-spacing: 4px; text-transform: uppercase; font-family: 'Blanka', sans-serif;">
                                    TAYTANTOS
                                </h1>
                                <p style="margin: 10px 0 0; color: #a1a1aa; font-size: 12px; letter-spacing: 2px; text-transform: uppercase;">
                                    ¡¡SIENTE LA MÚSICA!!
                                </p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 30px; text-align: center;">
                                <h2 style="margin: 0 0 10px; color: #00ff9d; font-size: 24px; text-transform: uppercase;">
                                    ¡{num_tickets} {'Entrada Confirmada' if num_tickets == 1 else 'Entradas Confirmadas'}!
                                </h2>
                                <p style="margin: 0; color: #a1a1aa; font-size: 14px;">
                                    Presenta estos códigos QR en la entrada
                                </p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 0 20px 20px; text-align: center;">
                                {qr_codes_html}
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 0 30px 20px; text-align: center;">
                                <p style="margin: 0; color: #a1a1aa; font-size: 12px;">
                                    📲 Mantén pulsada cada imagen para guardarla en tu dispositivo
                                </p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 0 30px 30px;">
                                <table width="100%" cellpadding="0" cellspacing="0" style="background-color: #1a1a1a; padding: 20px;">
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">EVENTO</span><br>
                                            <span style="color: #ffffff; font-size: 16px; font-weight: bold;">{event['nombre']}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">LUGAR</span><br>
                                            <span style="color: #ffffff; font-size: 14px;">{event['sala']}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">FECHA Y HORA</span><br>
                                            <span style="color: #ffffff; font-size: 14px;">{event['fecha']} - {event['hora']}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">ENTRADA VÁLIDA HASTA</span><br>
                                            <span style="color: #00f3ff; font-size: 14px; font-weight: bold;">{valid_until_time}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">DIRECCIÓN</span><br>
                                            <a href="https://www.google.com/maps/search/?api=1&query={event['direccion'].replace(' ', '+')}" style="color: #00f3ff; font-size: 14px; text-decoration: underline;">{event['direccion']} →</a>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">NOMBRE</span><br>
                                            <span style="color: #ffffff; font-size: 14px;">{first_reservation['nombre']}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0;">
                                            <span style="color: #a1a1aa; font-size: 12px;">NÚMERO DE ENTRADAS</span><br>
                                            <span style="color: #ec00e8; font-size: 18px; font-weight: bold;">{num_tickets}</span>
                                        </td>
                                    </tr>
                                </table>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 0 30px 20px; text-align: center;">
                                <a href="https://www.google.com/maps/search/?api=1&query={event['direccion'].replace(' ', '+')}" style="display: inline-block; background-color: #00f3ff; color: #000000; font-weight: bold; font-size: 14px; padding: 12px 24px; text-transform: uppercase; letter-spacing: 1px; text-decoration: none;">
                                    📍 Ver Ubicación en Google Maps
                                </a>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 0 30px 30px; text-align: center;">
                                <span style="display: inline-block; background-color: #ec00e8; color: #000000; font-weight: bold; font-size: 14px; padding: 8px 20px; text-transform: uppercase; letter-spacing: 2px;">
                                    {num_tickets} {'Entrada Gratuita' if num_tickets == 1 else 'Entradas Gratuitas'}
                                </span>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 20px 30px; text-align: center; border-top: 1px solid #27272a;">
                                <p style="margin: 0; color: #71717a; font-size: 11px;">
                                    © 2025 TAYTANTOS - Todos los derechos reservados
                                </p>
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """
    
    try:
        params = {
            "from": SENDER_EMAIL,
            "to": [first_reservation['email']],
            "subject": f"🎉 {'Tu entrada' if num_tickets == 1 else f'Tus {num_tickets} entradas'} para {event['nombre']} - TAYTANTOS",
            "html": html_content,
            "attachments": attachments
        }
        
        await asyncio.to_thread(resend.Emails.send, params)
        logger.info(f"Email with {num_tickets} QR codes sent successfully to {first_reservation['email']}")
        return True
    except Exception as e:
        logger.error(f"Failed to send email to {first_reservation['email']}: {str(e)}")
        return False

async def send_aforo_alert_email(aforo_user_email: str, event: dict, tramo: dict, disponibles: int, aforo_stats: dict):
    """Send alert email to aforo user when tickets are running low"""
    event_name = event.get('nombre', 'Evento')
    tramo_nombre = tramo.get('nombre', 'Tramo')
    tramo_total = tramo.get('cantidad', 0)
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
    </head>
    <body style="margin: 0; padding: 0; background-color: #050505; font-family: Arial, sans-serif;">
        <table width="100%" cellpadding="0" cellspacing="0" style="background-color: #050505; padding: 40px 20px;">
            <tr>
                <td align="center">
                    <table width="600" cellpadding="0" cellspacing="0" style="background-color: #121212; border-left: 4px solid #f97316;">
                        <tr>
                            <td style="padding: 30px; text-align: center; border-bottom: 1px solid #27272a;">
                                <h1 style="margin: 0; color: #ec00e8; font-size: 28px; letter-spacing: 4px;">
                                    TAYTANTOS
                                </h1>
                                <p style="margin: 10px 0 0; color: #f97316; font-size: 14px; letter-spacing: 2px; text-transform: uppercase; font-weight: bold;">
                                    ⚠️ ALERTA DE AFORO
                                </p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 30px; text-align: center;">
                                <h2 style="margin: 0 0 10px; color: #f97316; font-size: 20px;">
                                    ¡Quedan pocas entradas!
                                </h2>
                                <p style="margin: 0; color: #a1a1aa; font-size: 14px;">
                                    El tramo actual está a punto de agotarse
                                </p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 0 30px 30px;">
                                <table width="100%" cellpadding="0" cellspacing="0" style="background-color: #1a1a1a; padding: 20px;">
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">EVENTO</span><br>
                                            <span style="color: #ffffff; font-size: 16px; font-weight: bold;">{event_name}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">TRAMO ACTUAL</span><br>
                                            <span style="color: #f97316; font-size: 16px; font-weight: bold;">{tramo_nombre}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">ENTRADAS RESTANTES</span><br>
                                            <span style="color: #ef4444; font-size: 24px; font-weight: bold;">{disponibles} de {tramo_total}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">TOTAL RESERVAS</span><br>
                                            <span style="color: #ec00e8; font-size: 18px; font-weight: bold;">{aforo_stats.get('total_reservas', 0)}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0; border-bottom: 1px solid #27272a;">
                                            <span style="color: #a1a1aa; font-size: 12px;">ENTRADAS VALIDADAS</span><br>
                                            <span style="color: #00ff9d; font-size: 18px; font-weight: bold;">{aforo_stats.get('total_validadas', 0)}</span>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td style="padding: 10px 0;">
                                            <span style="color: #a1a1aa; font-size: 12px;">EDAD MEDIA</span><br>
                                            <span style="color: #f97316; font-size: 18px; font-weight: bold;">{aforo_stats.get('media_edad', '-')} años</span>
                                        </td>
                                    </tr>
                                </table>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 0 30px 30px; text-align: center;">
                                <p style="color: #a1a1aa; font-size: 14px; margin: 0 0 20px;">
                                    Accede al panel de control para activar un nuevo tramo si es necesario.
                                </p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding: 20px 30px; text-align: center; border-top: 1px solid #27272a;">
                                <p style="margin: 0; color: #71717a; font-size: 11px;">
                                    © 2025 TAYTANTOS - Sistema de Control de Aforo
                                </p>
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """
    
    try:
        params = {
            "from": SENDER_EMAIL,
            "to": [aforo_user_email],
            "subject": f"⚠️ ALERTA: Quedan {disponibles} entradas en {tramo_nombre} - {event_name}",
            "html": html_content
        }
        
        await asyncio.to_thread(resend.Emails.send, params)
        logger.info(f"Aforo alert email sent to {aforo_user_email} for event {event_name}")
        return True
    except Exception as e:
        logger.error(f"Failed to send aforo alert email: {str(e)}")
        return False

async def check_and_send_aforo_alerts(event_id: str, tramo_nombre: str, disponibles: int):
    """Check if we need to send aforo alerts (at 50 tickets remaining)"""
    if disponibles != 50:  # Only send at exactly 50
        return
    
    # Get event info
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        return
    
    # Get tramo info
    tramo = None
    if event.get("tramos"):
        for t in event["tramos"]:
            if t.get("nombre") == tramo_nombre:
                tramo = t
                break
    
    if not tramo:
        return
    
    # Get aforo stats
    total_reservas = await db.reservations.count_documents({"event_id": event_id})
    total_validadas = await db.reservations.count_documents({"event_id": event_id, "checked_in": True})
    
    # Calculate average age
    media_edad = None
    reservations_with_age = await db.reservations.find(
        {"event_id": event_id, "fecha_nacimiento": {"$exists": True, "$ne": ""}},
        {"_id": 0, "fecha_nacimiento": 1}
    ).to_list(10000)
    
    if reservations_with_age:
        ages = []
        today = datetime.now()
        for res in reservations_with_age:
            try:
                fecha = res.get("fecha_nacimiento", "")
                separator = '/' if '/' in fecha else '-'
                parts = fecha.split(separator)
                if len(parts) == 3:
                    day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
                    birth_date = datetime(year, month, day)
                    age = today.year - birth_date.year
                    if (today.month, today.day) < (birth_date.month, birth_date.day):
                        age -= 1
                    if 18 <= age <= 100:
                        ages.append(age)
            except:
                pass
        if ages:
            media_edad = round(sum(ages) / len(ages), 1)
    
    aforo_stats = {
        "total_reservas": total_reservas,
        "total_validadas": total_validadas,
        "media_edad": media_edad
    }
    
    # Find all aforo users assigned to this event
    aforo_users = await db.aforo_users.find({
        "activo": True,
        "eventos_asignados": event_id,
        "email": {"$exists": True, "$ne": ""}
    }, {"_id": 0, "email": 1}).to_list(100)
    
    # Send email to each aforo user
    for user in aforo_users:
        asyncio.create_task(send_aforo_alert_email(user["email"], event, tramo, disponibles, aforo_stats))

async def send_welcome_email(email: str, nombre: str, username: str, password: str, role: str, access_url: str):
    """Send welcome email with credentials to newly created users"""
    if not email:
        logger.warning(f"No email provided for user {username}, skipping welcome email")
        return False
    
    role_names = {
        "admin": "Administrador",
        "scanner": "Usuario Escáner",
        "aforo": "Control de Aforo",
        "gestor": "Gestor"
    }
    
    role_display = role_names.get(role, role.capitalize())
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{ font-family: 'Helvetica Neue', Arial, sans-serif; background-color: #000; color: #fff; padding: 20px; }}
            .container {{ max-width: 600px; margin: 0 auto; background: linear-gradient(180deg, #1a1a2e 0%, #0d0d15 100%); border: 1px solid #ff00ff; padding: 30px; }}
            .header {{ text-align: center; margin-bottom: 30px; }}
            .logo {{ font-family: 'Impact', sans-serif; font-size: 32px; color: #00ffff; text-shadow: 0 0 10px #00ffff; letter-spacing: 3px; }}
            .role-badge {{ display: inline-block; background: #ff00ff; color: #000; padding: 5px 15px; font-weight: bold; text-transform: uppercase; margin: 10px 0; }}
            .credentials {{ background: rgba(255,0,255,0.1); border: 1px solid #ff00ff; padding: 20px; margin: 20px 0; }}
            .credential-row {{ margin: 10px 0; }}
            .credential-label {{ color: #888; font-size: 12px; text-transform: uppercase; letter-spacing: 1px; }}
            .credential-value {{ color: #00ffff; font-size: 18px; font-weight: bold; margin-top: 5px; }}
            .access-btn {{ display: inline-block; background: #ff00ff; color: #000; padding: 15px 30px; text-decoration: none; font-weight: bold; text-transform: uppercase; letter-spacing: 2px; margin: 20px 0; }}
            .warning {{ background: rgba(255,165,0,0.2); border: 1px solid orange; padding: 15px; margin-top: 20px; font-size: 12px; color: orange; }}
            .footer {{ text-align: center; margin-top: 30px; color: #666; font-size: 12px; }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <div class="logo">TAYTANTOS</div>
                <p style="color: #888; margin-top: 5px;">Sistema de Gestión de Eventos</p>
            </div>
            
            <h2 style="color: #fff; text-align: center;">¡Bienvenido/a, {nombre}!</h2>
            <p style="text-align: center;">
                <span class="role-badge">{role_display}</span>
            </p>
            
            <p style="color: #ccc; text-align: center;">
                Se ha creado tu cuenta de acceso al sistema. A continuación encontrarás tus credenciales:
            </p>
            
            <div class="credentials">
                <div class="credential-row">
                    <div class="credential-label">Usuario</div>
                    <div class="credential-value">{username}</div>
                </div>
                <div class="credential-row">
                    <div class="credential-label">Contraseña</div>
                    <div class="credential-value">{password}</div>
                </div>
            </div>
            
            <div style="text-align: center;">
                <a href="{access_url}" class="access-btn">Acceder al Sistema</a>
            </div>
            
            <div class="warning">
                <strong>⚠️ IMPORTANTE:</strong> Por seguridad, te recomendamos cambiar tu contraseña después del primer acceso. 
                No compartas estas credenciales con nadie.
            </div>
            
            <div class="footer">
                <p>Este es un mensaje automático del sistema TAYTANTOS.</p>
                <p>Si no solicitaste esta cuenta, por favor ignora este mensaje.</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    try:
        params = {
            "from": SENDER_EMAIL,
            "to": [email],
            "subject": f"🎉 Bienvenido a TAYTANTOS - Credenciales de {role_display}",
            "html": html_content
        }
        
        await asyncio.to_thread(resend.Emails.send, params)
        logger.info(f"Welcome email sent successfully to {email} for user {username}")
        return True
    except Exception as e:
        logger.error(f"Failed to send welcome email to {email}: {str(e)}")
        return False

# Routes
@api_router.get("/")
async def root():
    return {"message": "TAYTANTOS Reservation API"}

# Admin authentication
@api_router.post("/admin/login", response_model=AdminLoginResponse)
async def admin_login(request: AdminLoginRequest):
    """Universal login - checks all user types and returns role for redirect"""
    import hashlib
    password_hash = hashlib.sha256(request.password.encode()).hexdigest()
    
    # Check superuser in database
    superuser = await db.superuser.find_one({
        "username": request.username,
        "password_hash": password_hash
    }, {"_id": 0})
    
    if superuser:
        return AdminLoginResponse(
            success=True, 
            message="Login exitoso", 
            is_admin=True,
            role="superuser",
            redirect_url="/admin",
            nombre=superuser.get("nombre", "Administrador")
        )
    
    # Check if it's an additional admin user
    admin_user = await db.admin_users.find_one({
        "username": request.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if admin_user:
        return AdminLoginResponse(
            success=True, 
            message="Login exitoso", 
            is_admin=True,
            role="admin",
            redirect_url="/admin",
            nombre=admin_user.get("nombre", "")
        )
    
    # Check if it's a gestor user (BEFORE scanner to prioritize gestor role)
    gestor_user = await db.gestor_users.find_one({
        "username": request.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if gestor_user:
        return AdminLoginResponse(
            success=True, 
            message="Login exitoso", 
            is_admin=False,
            role="gestor",
            redirect_url="/admin",  # Gestores go to admin with limited access
            nombre=gestor_user.get("nombre", "")
        )
    
    # Check if it's a scanner user
    scanner_user = await db.scanner_users.find_one({
        "username": request.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if scanner_user:
        return AdminLoginResponse(
            success=True, 
            message="Login exitoso", 
            is_admin=False,
            role="scanner",
            redirect_url="/scanner",
            nombre=scanner_user.get("nombre", "")
        )
    
    # Check if it's an aforo user
    aforo_user = await db.aforo_users.find_one({
        "username": request.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if aforo_user:
        return AdminLoginResponse(
            success=True, 
            message="Login exitoso", 
            is_admin=False,
            role="aforo",
            redirect_url="/aforo",
            nombre=aforo_user.get("nombre", "")
        )
    
    raise HTTPException(status_code=401, detail="Credenciales incorrectas")

# Check email for auto-fill
@api_router.get("/check-email/{email}")
async def check_email(email: str):
    """Check if email exists and return user data for auto-fill"""
    # First check in users collection
    user = await db.users.find_one(
        {"email": email.lower()},
        {"_id": 0, "nombre": 1, "fecha_nacimiento": 1, "telefono": 1}
    )
    
    if user:
        return {
            "found": True,
            "user_data": {
                "nombre": user.get("nombre", ""),
                "fecha_nacimiento": user.get("fecha_nacimiento", ""),
                "telefono": user.get("telefono", "")
            }
        }
    
    # Fallback to reservations collection for backward compatibility
    reservation = await db.reservations.find_one(
        {"email": email.lower()},
        {"_id": 0, "nombre": 1, "fecha_nacimiento": 1, "telefono": 1}
    )
    
    if reservation:
        return {
            "found": True,
            "user_data": {
                "nombre": reservation.get("nombre", ""),
                "fecha_nacimiento": reservation.get("fecha_nacimiento", ""),
                "telefono": reservation.get("telefono", "")
            }
        }
    
    return {"found": False, "user_data": None}

# Superuser Management
@api_router.get("/admin/me")
async def get_current_admin(credentials: HTTPBasicCredentials = Depends(security)):
    """Get current logged-in admin info including role type"""
    import hashlib
    password_hash = hashlib.sha256(credentials.password.encode()).hexdigest()
    
    # Check if superuser
    superuser = await db.superuser.find_one({
        "username": credentials.username,
        "password_hash": password_hash
    }, {"_id": 0, "password_hash": 0})
    
    if superuser:
        return {
            "username": credentials.username,
            "nombre": superuser.get("nombre", ""),
            "email": superuser.get("email", ""),
            "role": "superuser",
            "is_superuser": True
        }
    
    # Check additional admin users
    admin_user = await db.admin_users.find_one({
        "username": credentials.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0, "password_hash": 0})
    
    if admin_user:
        return {
            "username": credentials.username,
            "nombre": admin_user.get("nombre", ""),
            "email": admin_user.get("email", ""),
            "role": "admin",
            "is_superuser": False
        }
    
    # Check gestor users
    gestor_user = await db.gestor_users.find_one({
        "username": credentials.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0, "password_hash": 0})
    
    if gestor_user:
        return {
            "username": credentials.username,
            "nombre": gestor_user.get("nombre", ""),
            "email": gestor_user.get("email", ""),
            "role": "gestor",
            "is_superuser": False,
            "privileges": {
                "puede_gestionar_eventos": gestor_user.get("puede_gestionar_eventos", False),
                "puede_ver_aforo": gestor_user.get("puede_ver_aforo", False),
                "puede_escanear": gestor_user.get("puede_escanear", False)
            },
            "eventos_asignados": gestor_user.get("eventos_asignados", [])
        }
    
    raise HTTPException(
        status_code=401,
        detail="Credenciales incorrectas",
        headers={"WWW-Authenticate": "Basic"},
    )

@api_router.get("/admin/superuser")
async def get_superuser(admin: str = Depends(verify_admin)):
    """Get superuser info (admin only)"""
    superuser = await db.superuser.find_one({}, {"_id": 0, "password_hash": 0})
    if not superuser:
        return {"username": "", "nombre": "", "email": ""}
    return superuser

@api_router.put("/admin/superuser")
async def update_superuser(
    username: Optional[str] = None,
    password: Optional[str] = None,
    nombre: Optional[str] = None,
    email: Optional[str] = None,
    admin: str = Depends(verify_admin)
):
    """Update superuser credentials (admin only)"""
    import hashlib
    
    update_data = {}
    if username:
        update_data["username"] = username
    if password:
        update_data["password_hash"] = hashlib.sha256(password.encode()).hexdigest()
    if nombre is not None:
        update_data["nombre"] = nombre
    if email is not None:
        update_data["email"] = email
    
    if not update_data:
        raise HTTPException(status_code=400, detail="No hay datos para actualizar")
    
    result = await db.superuser.update_one({}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Superusuario no encontrado")
    
    return {"success": True, "message": "Superusuario actualizado correctamente"}

# Scanner Users CRUD
@api_router.get("/admin/scanner-users", response_model=List[ScannerUser])
async def get_scanner_users(auth_user: dict = Depends(verify_admin_or_gestor)):
    """Get all scanner users (admin or gestor with puede_escanear)"""
    # If gestor, check permission
    if auth_user.get("role") == "gestor" and not auth_user.get("puede_escanear"):
        raise HTTPException(status_code=403, detail="No tienes permiso para ver usuarios de escáner")
    
    users = await db.scanner_users.find({}, {"_id": 0, "password_hash": 0}).sort("created_at", -1).to_list(100)
    return [ScannerUser(**u) for u in users]

@api_router.post("/admin/scanner-users", response_model=ScannerUserResponse)
async def create_scanner_user(user: ScannerUserCreate, auth_user: dict = Depends(verify_admin_or_gestor)):
    """Create a new scanner user (admin or gestor with puede_escanear permission)"""
    import hashlib
    
    # If gestor, check if they have permission to manage scanners
    if auth_user.get("role") == "gestor":
        if not auth_user.get("puede_escanear"):
            raise HTTPException(status_code=403, detail="No tienes permiso para crear usuarios de escáner")
    
    # Check if username already exists
    existing = await db.scanner_users.find_one({"username": user.username}, {"_id": 0})
    if existing:
        raise HTTPException(status_code=400, detail="Este nombre de usuario ya existe")
    
    # Check if username is the admin username
    if user.username == ADMIN_USERNAME:
        raise HTTPException(status_code=400, detail="Este nombre de usuario está reservado")
    
    user_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    password_hash = hashlib.sha256(user.password.encode()).hexdigest()
    
    user_doc = {
        "id": user_id,
        "username": user.username,
        "password_hash": password_hash,
        "nombre": user.nombre,
        "email": user.email,
        "activo": True,
        "created_at": now
    }
    
    await db.scanner_users.insert_one(user_doc)
    
    # Send welcome email with credentials
    if user.email:
        access_url = f"{os.environ.get('FRONTEND_URL', 'https://ty-bookings.preview.emergentagent.com')}/scanner"
        asyncio.create_task(send_welcome_email(
            email=user.email,
            nombre=user.nombre,
            username=user.username,
            password=user.password,  # Original password before hashing
            role="scanner",
            access_url=access_url
        ))
    
    return ScannerUserResponse(
        success=True,
        user=ScannerUser(**{k: v for k, v in user_doc.items() if k not in ["_id", "password_hash"]}),
        message="Usuario creado exitosamente"
    )

@api_router.put("/admin/scanner-users/{user_id}", response_model=ScannerUserResponse)
async def update_scanner_user(user_id: str, user_update: ScannerUserUpdate, auth_user: dict = Depends(verify_admin_or_gestor)):
    """Update a scanner user (admin or gestor with puede_escanear)"""
    import hashlib
    
    # If gestor, check permission
    if auth_user.get("role") == "gestor" and not auth_user.get("puede_escanear"):
        raise HTTPException(status_code=403, detail="No tienes permiso para editar usuarios de escáner")
    
    existing = await db.scanner_users.find_one({"id": user_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    
    update_data = {}
    if user_update.username is not None:
        # Check if new username already exists
        if user_update.username != existing.get("username"):
            existing_username = await db.scanner_users.find_one({"username": user_update.username}, {"_id": 0})
            if existing_username:
                raise HTTPException(status_code=400, detail="Este nombre de usuario ya existe")
        update_data["username"] = user_update.username
    if user_update.nombre is not None:
        update_data["nombre"] = user_update.nombre
    if user_update.email is not None:
        update_data["email"] = user_update.email
    if user_update.activo is not None:
        update_data["activo"] = user_update.activo
    if user_update.password is not None and user_update.password.strip():
        update_data["password_hash"] = hashlib.sha256(user_update.password.encode()).hexdigest()
    
    if update_data:
        await db.scanner_users.update_one({"id": user_id}, {"$set": update_data})
    
    updated = await db.scanner_users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
    return ScannerUserResponse(
        success=True,
        user=ScannerUser(**updated),
        message="Usuario actualizado exitosamente"
    )

@api_router.delete("/admin/scanner-users/{user_id}")
async def delete_scanner_user(user_id: str, auth_user: dict = Depends(verify_admin_or_gestor)):
    """Delete a scanner user (admin or gestor with puede_escanear)"""
    # If gestor, check permission
    if auth_user.get("role") == "gestor" and not auth_user.get("puede_escanear"):
        raise HTTPException(status_code=403, detail="No tienes permiso para eliminar usuarios de escáner")
    
    result = await db.scanner_users.delete_one({"id": user_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return {"success": True, "message": "Usuario eliminado"}

# Admin Users CRUD
@api_router.get("/admin/admin-users")
async def get_admin_users(admin: str = Depends(verify_admin)):
    """Get all admin users (admin only)"""
    users = await db.admin_users.find({}, {"_id": 0, "password_hash": 0}).sort("created_at", -1).to_list(100)
    return users

@api_router.post("/admin/admin-users")
async def create_admin_user(user: AdminUserCreate, admin: str = Depends(verify_admin)):
    """Create a new admin user (admin only)"""
    import hashlib
    
    # Check if username already exists in admin_users
    existing = await db.admin_users.find_one({"username": user.username}, {"_id": 0})
    if existing:
        raise HTTPException(status_code=400, detail="Este nombre de usuario ya existe")
    
    # Check if username is the main admin username
    if user.username == ADMIN_USERNAME:
        raise HTTPException(status_code=400, detail="Este nombre de usuario está reservado")
    
    user_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    password_hash = hashlib.sha256(user.password.encode()).hexdigest()
    
    user_doc = {
        "id": user_id,
        "username": user.username,
        "password_hash": password_hash,
        "nombre": user.nombre,
        "email": user.email,
        "role": "admin",
        "activo": True,
        "created_at": now
    }
    
    await db.admin_users.insert_one(user_doc)
    
    # Send welcome email with credentials
    if user.email:
        access_url = f"{os.environ.get('FRONTEND_URL', 'https://ty-bookings.preview.emergentagent.com')}/admin"
        asyncio.create_task(send_welcome_email(
            email=user.email,
            nombre=user.nombre,
            username=user.username,
            password=user.password,
            role="admin",
            access_url=access_url
        ))
    
    return {
        "success": True,
        "user": {k: v for k, v in user_doc.items() if k not in ["_id", "password_hash"]},
        "message": "Administrador creado exitosamente"
    }

@api_router.put("/admin/admin-users/{user_id}")
async def update_admin_user(user_id: str, user_update: AdminUserUpdate, admin: str = Depends(verify_admin)):
    """Update an admin user (admin only)"""
    import hashlib
    
    existing = await db.admin_users.find_one({"id": user_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    
    update_data = {}
    if user_update.username is not None:
        # Check if new username already exists
        if user_update.username != existing.get("username"):
            existing_username = await db.admin_users.find_one({"username": user_update.username}, {"_id": 0})
            if existing_username:
                raise HTTPException(status_code=400, detail="Este nombre de usuario ya existe")
        update_data["username"] = user_update.username
    if user_update.nombre is not None:
        update_data["nombre"] = user_update.nombre
    if user_update.email is not None:
        update_data["email"] = user_update.email
    if user_update.activo is not None:
        update_data["activo"] = user_update.activo
    if user_update.password is not None and user_update.password.strip():
        update_data["password_hash"] = hashlib.sha256(user_update.password.encode()).hexdigest()
    
    if not update_data:
        raise HTTPException(status_code=400, detail="No hay datos para actualizar")
    
    await db.admin_users.update_one({"id": user_id}, {"$set": update_data})
    
    updated = await db.admin_users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
    return {
        "success": True,
        "user": updated,
        "message": "Administrador actualizado exitosamente"
    }

@api_router.delete("/admin/admin-users/{user_id}")
async def delete_admin_user(user_id: str, admin: str = Depends(verify_admin)):
    """Delete an admin user (admin only)"""
    result = await db.admin_users.delete_one({"id": user_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return {"success": True, "message": "Administrador eliminado"}

# Aforo Users CRUD (Control de aforo - solo visualización)
@api_router.get("/admin/aforo-users")
async def get_aforo_users(admin: str = Depends(verify_admin)):
    """Get all aforo users (admin only)"""
    users = await db.aforo_users.find({}, {"_id": 0, "password_hash": 0}).sort("created_at", -1).to_list(100)
    return users

@api_router.post("/admin/aforo-users")
async def create_aforo_user(user: AforoUserCreate, admin: str = Depends(verify_admin)):
    """Create a new aforo user (admin only)"""
    import hashlib
    
    # Check if username already exists
    existing = await db.aforo_users.find_one({"username": user.username}, {"_id": 0})
    if existing:
        raise HTTPException(status_code=400, detail="Este nombre de usuario ya existe")
    
    user_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    password_hash = hashlib.sha256(user.password.encode()).hexdigest()
    
    user_doc = {
        "id": user_id,
        "username": user.username,
        "password_hash": password_hash,
        "nombre": user.nombre,
        "email": user.email,
        "role": "aforo",
        "activo": True,
        "eventos_asignados": user.eventos_asignados,
        "created_at": now
    }
    
    await db.aforo_users.insert_one(user_doc)
    
    # Send welcome email with credentials
    if user.email:
        access_url = f"{os.environ.get('FRONTEND_URL', 'https://ty-bookings.preview.emergentagent.com')}/aforo"
        asyncio.create_task(send_welcome_email(
            email=user.email,
            nombre=user.nombre,
            username=user.username,
            password=user.password,
            role="aforo",
            access_url=access_url
        ))
    
    return {
        "success": True,
        "user": {k: v for k, v in user_doc.items() if k not in ["_id", "password_hash"]},
        "message": "Usuario de aforo creado exitosamente"
    }

@api_router.put("/admin/aforo-users/{user_id}")
async def update_aforo_user(user_id: str, user: AforoUserUpdate, admin: str = Depends(verify_admin)):
    """Update an aforo user (admin only)"""
    import hashlib
    
    existing = await db.aforo_users.find_one({"id": user_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    
    update_data = {}
    if user.nombre is not None:
        update_data["nombre"] = user.nombre
    if user.activo is not None:
        update_data["activo"] = user.activo
    if user.eventos_asignados is not None:
        update_data["eventos_asignados"] = user.eventos_asignados
    if user.password is not None:
        update_data["password_hash"] = hashlib.sha256(user.password.encode()).hexdigest()
    
    if update_data:
        await db.aforo_users.update_one({"id": user_id}, {"$set": update_data})
    
    updated = await db.aforo_users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
    return {"success": True, "user": updated, "message": "Usuario actualizado"}

@api_router.delete("/admin/aforo-users/{user_id}")
async def delete_aforo_user(user_id: str, admin: str = Depends(verify_admin)):
    """Delete an aforo user (admin only)"""
    result = await db.aforo_users.delete_one({"id": user_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return {"success": True, "message": "Usuario de aforo eliminado"}

# Gestor Users CRUD (users with custom privileges)
@api_router.get("/admin/gestor-users")
async def list_gestor_users(admin: str = Depends(verify_admin)):
    """List all gestor users (admin only)"""
    users = await db.gestor_users.find({}, {"_id": 0, "password_hash": 0}).to_list(100)
    return users

@api_router.post("/admin/gestor-users")
async def create_gestor_user(user: GestorUserCreate, admin: str = Depends(verify_admin)):
    """Create a new gestor user with custom privileges (admin only)"""
    import hashlib
    
    # Check if username already exists in any user collection
    existing = await db.gestor_users.find_one({"username": user.username}, {"_id": 0})
    if existing:
        raise HTTPException(status_code=400, detail="Este nombre de usuario ya existe")
    
    existing_scanner = await db.scanner_users.find_one({"username": user.username}, {"_id": 0})
    if existing_scanner:
        raise HTTPException(status_code=400, detail="Este nombre de usuario ya existe como escáner")
    
    existing_aforo = await db.aforo_users.find_one({"username": user.username}, {"_id": 0})
    if existing_aforo:
        raise HTTPException(status_code=400, detail="Este nombre de usuario ya existe como aforo")
    
    user_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    password_hash = hashlib.sha256(user.password.encode()).hexdigest()
    
    user_doc = {
        "id": user_id,
        "username": user.username,
        "password_hash": password_hash,
        "nombre": user.nombre,
        "email": user.email,
        "role": "gestor",
        "activo": True,
        "puede_gestionar_eventos": user.puede_gestionar_eventos,
        "puede_ver_aforo": user.puede_ver_aforo,
        "puede_escanear": user.puede_escanear,
        "eventos_asignados": user.eventos_asignados,
        "created_at": now
    }
    
    await db.gestor_users.insert_one(user_doc)
    
    # Send welcome email with credentials
    if user.email:
        access_url = f"{os.environ.get('FRONTEND_URL', 'https://ty-bookings.preview.emergentagent.com')}/gestor"
        asyncio.create_task(send_welcome_email(
            email=user.email,
            nombre=user.nombre,
            username=user.username,
            password=user.password,
            role="gestor",
            access_url=access_url
        ))
    
    return {
        "success": True,
        "user": {k: v for k, v in user_doc.items() if k not in ["_id", "password_hash"]},
        "message": "Usuario gestor creado exitosamente"
    }

@api_router.put("/admin/gestor-users/{user_id}")
async def update_gestor_user(user_id: str, update: GestorUserUpdate, admin: str = Depends(verify_admin)):
    """Update a gestor user (admin only)"""
    import hashlib
    
    update_data = {k: v for k, v in update.model_dump().items() if v is not None}
    if "password" in update_data:
        update_data["password_hash"] = hashlib.sha256(update_data.pop("password").encode()).hexdigest()
    
    if not update_data:
        raise HTTPException(status_code=400, detail="No hay datos para actualizar")
    
    result = await db.gestor_users.update_one({"id": user_id}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    
    updated_user = await db.gestor_users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
    return {"success": True, "user": updated_user, "message": "Usuario actualizado"}

@api_router.delete("/admin/gestor-users/{user_id}")
async def delete_gestor_user(user_id: str, admin: str = Depends(verify_admin)):
    """Delete a gestor user (admin only)"""
    result = await db.gestor_users.delete_one({"id": user_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return {"success": True, "message": "Usuario gestor eliminado"}

# Gestor Login Endpoint
@api_router.post("/gestor/login")
async def gestor_login(request: AdminLoginRequest):
    """Login endpoint for gestor users"""
    import hashlib
    password_hash = hashlib.sha256(request.password.encode()).hexdigest()
    
    user = await db.gestor_users.find_one({
        "username": request.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0, "password_hash": 0})
    
    if user:
        return {
            "success": True, 
            "message": "Login exitoso", 
            "user": user.get("nombre", request.username), 
            "role": "gestor",
            "privileges": {
                "puede_gestionar_eventos": user.get("puede_gestionar_eventos", False),
                "puede_ver_aforo": user.get("puede_ver_aforo", False),
                "puede_escanear": user.get("puede_escanear", False)
            },
            "eventos_asignados": user.get("eventos_asignados", [])
        }
    
    return {"success": False, "message": "Credenciales incorrectas"}

# RRPP (Relaciones Públicas) CRUD
@api_router.get("/admin/rrpp")
async def list_rrpp(admin: str = Depends(verify_admin)):
    """List all RRPP (admin only)"""
    rrpp_list = await db.rrpp.find({}, {"_id": 0}).to_list(500)
    
    # Add stats for each RRPP
    for rrpp in rrpp_list:
        total_reservas = await db.reservations.count_documents({"rrpp_code": rrpp["code"]})
        total_validadas = await db.reservations.count_documents({"rrpp_code": rrpp["code"], "checked_in": True})
        rrpp["total_reservas"] = total_reservas
        rrpp["total_validadas"] = total_validadas
    
    return rrpp_list

@api_router.get("/admin/rrpp/event/{event_id}")
async def list_rrpp_by_event(event_id: str, admin: str = Depends(verify_admin)):
    """List RRPP for a specific event (admin only)"""
    rrpp_list = await db.rrpp.find({"evento_id": event_id}, {"_id": 0}).to_list(100)
    
    for rrpp in rrpp_list:
        total_reservas = await db.reservations.count_documents({"rrpp_code": rrpp["code"]})
        total_validadas = await db.reservations.count_documents({"rrpp_code": rrpp["code"], "checked_in": True})
        rrpp["total_reservas"] = total_reservas
        rrpp["total_validadas"] = total_validadas
    
    return rrpp_list

@api_router.post("/admin/rrpp")
async def create_rrpp(rrpp: RRPPCreate, admin: str = Depends(verify_admin)):
    """Create a new RRPP with unique tracking code (admin only)"""
    import random
    import string
    
    # Verify event exists
    event = await db.events.find_one({"id": rrpp.evento_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    rrpp_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    
    # Generate unique 6-character code
    while True:
        code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
        existing = await db.rrpp.find_one({"code": code})
        if not existing:
            break
    
    rrpp_doc = {
        "id": rrpp_id,
        "code": code,
        "nombre": rrpp.nombre,
        "telefono": rrpp.telefono,
        "email": rrpp.email,
        "evento_id": rrpp.evento_id,
        "evento_nombre": event.get("nombre", ""),
        "activo": True,
        "created_at": now
    }
    
    await db.rrpp.insert_one(rrpp_doc)
    
    return {
        "success": True,
        "rrpp": {k: v for k, v in rrpp_doc.items() if k != "_id"},
        "message": "RRPP creado exitosamente"
    }

@api_router.put("/admin/rrpp/{rrpp_id}")
async def update_rrpp(rrpp_id: str, update: RRPPUpdate, admin: str = Depends(verify_admin)):
    """Update a RRPP (admin only)"""
    update_data = {k: v for k, v in update.model_dump().items() if v is not None}
    
    if not update_data:
        raise HTTPException(status_code=400, detail="No hay datos para actualizar")
    
    result = await db.rrpp.update_one({"id": rrpp_id}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="RRPP no encontrado")
    
    updated_rrpp = await db.rrpp.find_one({"id": rrpp_id}, {"_id": 0})
    return {"success": True, "rrpp": updated_rrpp, "message": "RRPP actualizado"}

@api_router.delete("/admin/rrpp/{rrpp_id}")
async def delete_rrpp(rrpp_id: str, admin: str = Depends(verify_admin)):
    """Delete a RRPP (admin only)"""
    result = await db.rrpp.delete_one({"id": rrpp_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="RRPP no encontrado")
    return {"success": True, "message": "RRPP eliminado"}

# Public endpoint to get RRPP info by code (for tracking link)
@api_router.get("/rrpp/{code}")
async def get_rrpp_by_code(code: str):
    """Get RRPP info by tracking code (public)"""
    rrpp = await db.rrpp.find_one({"code": code.upper(), "activo": True}, {"_id": 0})
    if not rrpp:
        raise HTTPException(status_code=404, detail="Código de RRPP no válido")
    
    # Get event info
    event = await db.events.find_one({"id": rrpp["evento_id"], "activo": True}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no disponible")
    
    return {
        "rrpp_code": rrpp["code"],
        "rrpp_nombre": rrpp["nombre"],
        "event": event
    }

# Aforo Stats Endpoints (for aforo users - read only)
@api_router.post("/aforo/login")
async def aforo_login(request: AdminLoginRequest):
    """Login endpoint for aforo users"""
    import hashlib
    password_hash = hashlib.sha256(request.password.encode()).hexdigest()
    
    # Check aforo users first
    user = await db.aforo_users.find_one({
        "username": request.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0, "password_hash": 0})
    
    if user:
        return {
            "success": True, 
            "message": "Login exitoso", 
            "user": user.get("nombre", request.username), 
            "role": "aforo",
            "eventos_asignados": user.get("eventos_asignados", [])
        }
    
    # Check superuser in database
    superuser = await db.superuser.find_one({
        "username": request.username,
        "password_hash": password_hash
    }, {"_id": 0})
    
    if superuser:
        return {
            "success": True, 
            "message": "Login exitoso", 
            "user": superuser.get("nombre", "Administrador"), 
            "role": "admin",
            "eventos_asignados": []
        }
    
    # Check admin users
    admin_user = await db.admin_users.find_one({
        "username": request.username,
        "password_hash": password_hash,
        "activo": True
    }, {"_id": 0})
    
    if admin_user:
        return {
            "success": True, 
            "message": "Login exitoso", 
            "user": admin_user.get("nombre", request.username), 
            "role": "admin",
            "eventos_asignados": []
        }
    
    return {"success": False, "message": "Credenciales incorrectas"}

@api_router.get("/aforo/stats")
async def get_aforo_stats(user: str = Depends(verify_aforo)):
    """Get statistics for assigned events (aforo users)"""
    import hashlib
    
    # Get the user's assigned events
    aforo_user = await db.aforo_users.find_one({"username": user}, {"_id": 0})
    eventos_asignados = aforo_user.get("eventos_asignados", []) if aforo_user else []
    
    # If user is admin (not in aforo_users), show all events
    if not aforo_user:
        events = await db.events.find({"activo": True}, {"_id": 0}).to_list(100)
    elif not eventos_asignados:
        # No events assigned - return empty list
        return []
    else:
        # Filter by assigned events
        events = await db.events.find({
            "activo": True,
            "id": {"$in": eventos_asignados}
        }, {"_id": 0}).to_list(100)
    
    stats = []
    for event in events:
        total_reservas = await db.reservations.count_documents({"event_id": event["id"]})
        total_validadas = await db.reservations.count_documents({"event_id": event["id"], "checked_in": True})
        max_tickets = event.get("max_tickets", 2000)
        
        # Calculate average age
        media_edad = None
        reservations_with_age = await db.reservations.find(
            {"event_id": event["id"], "fecha_nacimiento": {"$exists": True, "$ne": ""}},
            {"_id": 0, "fecha_nacimiento": 1}
        ).to_list(10000)
        
        if reservations_with_age:
            ages = []
            today = datetime.now()
            for res in reservations_with_age:
                try:
                    fecha = res.get("fecha_nacimiento", "")
                    separator = '/' if '/' in fecha else '-'
                    parts = fecha.split(separator)
                    if len(parts) == 3:
                        day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
                        birth_date = datetime(year, month, day)
                        age = today.year - birth_date.year
                        if (today.month, today.day) < (birth_date.month, birth_date.day):
                            age -= 1
                        if 18 <= age <= 100:
                            ages.append(age)
                except:
                    pass
            if ages:
                media_edad = round(sum(ages) / len(ages), 1)
        
        # Get tramos info if enabled
        tramos_info = None
        if event.get("tramos_enabled") and event.get("tramos"):
            tramos_info = []
            for tramo in event["tramos"]:
                tramo_count = await db.reservations.count_documents({
                    "event_id": event["id"],
                    "tramo": tramo.get("nombre", "")
                })
                tramo_validadas = await db.reservations.count_documents({
                    "event_id": event["id"],
                    "tramo": tramo.get("nombre", ""),
                    "checked_in": True
                })
                tramos_info.append({
                    "nombre": tramo.get("nombre", ""),
                    "cantidad": tramo.get("cantidad", 0),
                    "reservadas": tramo_count,
                    "validadas": tramo_validadas,
                    "activo": tramo.get("activo", False)
                })
        
        stats.append({
            "event_id": event["id"],
            "event_name": event.get("nombre", ""),
            "fecha": event.get("fecha", ""),
            "hora": event.get("hora", ""),
            "sala": event.get("sala", ""),
            "total_reservas": total_reservas,
            "total_validadas": total_validadas,
            "total_disponibles": max(0, max_tickets - total_reservas),
            "max_tickets": max_tickets,
            "porcentaje_ocupacion": round((total_reservas / max_tickets) * 100, 1) if max_tickets > 0 else 0,
            "porcentaje_validadas": round((total_validadas / total_reservas) * 100, 1) if total_reservas > 0 else 0,
            "media_edad": media_edad,
            "tramos": tramos_info
        })
    
    return stats

@api_router.get("/aforo/stats/{event_id}")
async def get_aforo_event_stats(event_id: str, user: str = Depends(verify_aforo)):
    """Get detailed statistics for a specific event (aforo users)"""
    # Verify user has access to this event
    aforo_user = await db.aforo_users.find_one({"username": user}, {"_id": 0})
    if aforo_user:
        eventos_asignados = aforo_user.get("eventos_asignados", [])
        if eventos_asignados and event_id not in eventos_asignados:
            raise HTTPException(status_code=403, detail="No tienes acceso a este evento")
    
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    total_reservas = await db.reservations.count_documents({"event_id": event_id})
    total_validadas = await db.reservations.count_documents({"event_id": event_id, "checked_in": True})
    max_tickets = event.get("max_tickets", 2000)
    
    # Get tramos info if enabled
    tramos_info = None
    if event.get("tramos_enabled") and event.get("tramos"):
        tramos_info = []
        for tramo in event["tramos"]:
            tramo_count = await db.reservations.count_documents({
                "event_id": event_id,
                "tramo": tramo.get("nombre", "")
            })
            tramo_validadas = await db.reservations.count_documents({
                "event_id": event_id,
                "tramo": tramo.get("nombre", ""),
                "checked_in": True
            })
            tramos_info.append({
                "nombre": tramo.get("nombre", ""),
                "cantidad": tramo.get("cantidad", 0),
                "reservadas": tramo_count,
                "validadas": tramo_validadas,
                "disponibles": max(0, tramo.get("cantidad", 0) - tramo_count),
                "activo": tramo.get("activo", False)
            })
    
    # Get RRPP statistics for this event
    rrpp_stats = []
    rrpp_list = await db.rrpp.find({"evento_id": event_id}, {"_id": 0}).to_list(100)
    total_rrpp_ventas = 0
    for rrpp in rrpp_list:
        rrpp_count = await db.reservations.count_documents({
            "event_id": event_id,
            "rrpp_code": rrpp.get("code")
        })
        rrpp_validadas = await db.reservations.count_documents({
            "event_id": event_id,
            "rrpp_code": rrpp.get("code"),
            "checked_in": True
        })
        total_rrpp_ventas += rrpp_count
        rrpp_stats.append({
            "nombre": rrpp.get("nombre", ""),
            "code": rrpp.get("code", ""),
            "telefono": rrpp.get("telefono", ""),
            "email": rrpp.get("email", ""),
            "total_ventas": rrpp_count,
            "validadas": rrpp_validadas
        })
    
    # Calculate direct sales (not through RRPP)
    ventas_directas = total_reservas - total_rrpp_ventas
    
    # Get Mesas and Reservados statistics
    mesas_stats = None
    reservados_stats = None
    
    if event.get("mesas_enabled"):
        mesas_reservations = await db.mesa_reservations.find(
            {"event_id": event_id, "tipo": "mesa"},
            {"_id": 0}
        ).to_list(100)
        
        mesas_pagadas_online = [m for m in mesas_reservations if m.get("metodo_pago") == "online" and m.get("pagado")]
        mesas_pendientes_online = [m for m in mesas_reservations if m.get("metodo_pago") == "online" and not m.get("pagado")]
        mesas_pago_local = [m for m in mesas_reservations if m.get("metodo_pago") == "local"]
        
        mesas_stats = {
            "total_mesas": event.get("mesas_cantidad", 0),
            "reservadas": len(mesas_reservations),
            "disponibles": max(0, event.get("mesas_cantidad", 0) - len(mesas_reservations)),
            "consumicion_minima": event.get("mesas_consumicion_minima", 0),
            "max_personas": event.get("mesas_max_personas", 6),
            "total_personas": sum(m.get("num_personas", 0) for m in mesas_reservations),
            "pagadas_online": len(mesas_pagadas_online),
            "pendientes_pago_online": len(mesas_pendientes_online),
            "pago_en_local": len(mesas_pago_local),
            "ingresos_online": sum(m.get("consumicion_minima", 0) for m in mesas_pagadas_online),
            "reservaciones": [
                {
                    "numero_mesa": m.get("numero_mesa"),
                    "nombre": m.get("nombre"),
                    "telefono": m.get("telefono"),
                    "email": m.get("email"),
                    "num_personas": m.get("num_personas"),
                    "metodo_pago": m.get("metodo_pago"),
                    "pagado": m.get("pagado") or m.get("metodo_pago") == "local"
                }
                for m in sorted(mesas_reservations, key=lambda x: x.get("numero_mesa", 0))
            ]
        }
    
    if event.get("reservados_enabled"):
        reservados_reservations = await db.mesa_reservations.find(
            {"event_id": event_id, "tipo": "reservado"},
            {"_id": 0}
        ).to_list(100)
        
        reservados_pagados_online = [r for r in reservados_reservations if r.get("metodo_pago") == "online" and r.get("pagado")]
        reservados_pendientes_online = [r for r in reservados_reservations if r.get("metodo_pago") == "online" and not r.get("pagado")]
        reservados_pago_local = [r for r in reservados_reservations if r.get("metodo_pago") == "local"]
        
        reservados_stats = {
            "total_reservados": event.get("reservados_cantidad", 0),
            "reservados": len(reservados_reservations),
            "disponibles": max(0, event.get("reservados_cantidad", 0) - len(reservados_reservations)),
            "consumicion_minima": event.get("reservados_consumicion_minima", 0),
            "max_personas": event.get("reservados_max_personas", 6),
            "total_personas": sum(r.get("num_personas", 0) for r in reservados_reservations),
            "pagados_online": len(reservados_pagados_online),
            "pendientes_pago_online": len(reservados_pendientes_online),
            "pago_en_local": len(reservados_pago_local),
            "ingresos_online": sum(r.get("consumicion_minima", 0) for r in reservados_pagados_online),
            "reservaciones": [
                {
                    "numero_mesa": r.get("numero_mesa"),
                    "nombre": r.get("nombre"),
                    "telefono": r.get("telefono"),
                    "email": r.get("email"),
                    "num_personas": r.get("num_personas"),
                    "metodo_pago": r.get("metodo_pago"),
                    "pagado": r.get("pagado") or r.get("metodo_pago") == "local"
                }
                for r in sorted(reservados_reservations, key=lambda x: x.get("numero_mesa", 0))
            ]
        }
    
    # Calculate average age
    media_edad = None
    reservations_with_age = await db.reservations.find(
        {"event_id": event_id, "fecha_nacimiento": {"$exists": True, "$ne": ""}},
        {"_id": 0, "fecha_nacimiento": 1}
    ).to_list(10000)
    
    if reservations_with_age:
        ages = []
        today = datetime.now()
        for res in reservations_with_age:
            try:
                fecha = res.get("fecha_nacimiento", "")
                separator = '/' if '/' in fecha else '-'
                parts = fecha.split(separator)
                if len(parts) == 3:
                    day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
                    birth_date = datetime(year, month, day)
                    age = today.year - birth_date.year
                    if (today.month, today.day) < (birth_date.month, birth_date.day):
                        age -= 1
                    if 18 <= age <= 100:
                        ages.append(age)
            except:
                pass
        if ages:
            media_edad = round(sum(ages) / len(ages), 1)
    
    return {
        "event_id": event_id,
        "event_name": event.get("nombre", ""),
        "fecha": event.get("fecha", ""),
        "hora": event.get("hora", ""),
        "sala": event.get("sala", ""),
        "direccion": event.get("direccion", ""),
        "total_reservas": total_reservas,
        "total_validadas": total_validadas,
        "pendientes_validar": total_reservas - total_validadas,
        "total_disponibles": max(0, max_tickets - total_reservas),
        "max_tickets": max_tickets,
        "porcentaje_ocupacion": round((total_reservas / max_tickets) * 100, 1) if max_tickets > 0 else 0,
        "porcentaje_validadas": round((total_validadas / total_reservas) * 100, 1) if total_reservas > 0 else 0,
        "tramos_enabled": event.get("tramos_enabled", False),
        "tramos": tramos_info,
        "rrpp_stats": rrpp_stats,
        "total_rrpp_ventas": total_rrpp_ventas,
        "ventas_directas": ventas_directas,
        "visitas": event.get("visitas", 0),
        "compartidos": event.get("compartidos", 0),
        # Media de edad
        "media_edad": media_edad,
        # Mesas & Reservados stats
        "mesas_enabled": event.get("mesas_enabled", False),
        "mesas_stats": mesas_stats,
        "reservados_enabled": event.get("reservados_enabled", False),
        "reservados_stats": reservados_stats
    }

# Events CRUD
@api_router.get("/events", response_model=List[EventWithCount])
async def get_events(include_inactive: bool = False):
    """Get all events with reservation counts"""
    query = {} if include_inactive else {"activo": True}
    events = await db.events.find(query, {"_id": 0}).sort("created_at", -1).to_list(100)
    
    result = []
    for event in events:
        count = await db.reservations.count_documents({"event_id": event["id"]})
        checked_in = await db.reservations.count_documents({"event_id": event["id"], "checked_in": True})
        event_with_count = EventWithCount(
            **event,
            reservations_count=count,
            remaining_tickets=max(0, event.get("max_tickets", 2000) - count),
            checked_in_count=checked_in
        )
        result.append(event_with_count)
    
    return result

@api_router.get("/events/{event_id}", response_model=EventWithCount)
async def get_event(event_id: str):
    """Get single event by ID"""
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    count = await db.reservations.count_documents({"event_id": event_id})
    checked_in = await db.reservations.count_documents({"event_id": event_id, "checked_in": True})
    return EventWithCount(
        **event,
        reservations_count=count,
        remaining_tickets=max(0, event.get("max_tickets", 2000) - count),
        checked_in_count=checked_in
    )

@api_router.get("/events/{event_id}/tramos")
async def get_event_tramos(event_id: str):
    """Get tramos info for an event (public - for client display)"""
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    if not event.get("tramos_enabled") or not event.get("tramos"):
        return {"enabled": False, "visible": False, "tramos": [], "tramo_actual": None}
    
    tramos_info = []
    tramo_actual = None
    tramo_anterior_agotado = None
    
    for tramo in event["tramos"]:
        tramo_nombre = tramo.get("nombre", "")
        tramo_cantidad = tramo.get("cantidad", 0)
        tramo_activo = tramo.get("activo", False)
        
        # Count reservations in this tramo
        count = await db.reservations.count_documents({
            "event_id": event_id,
            "tramo": tramo_nombre
        })
        
        agotado = count >= tramo_cantidad
        
        tramos_info.append({
            "nombre": tramo_nombre,
            "cantidad": tramo_cantidad,
            "reservadas": count,
            "disponibles": max(0, tramo_cantidad - count),
            "activo": tramo_activo,
            "agotado": agotado
        })
        
        # Track if this active tramo is exhausted
        if tramo_activo and agotado:
            tramo_anterior_agotado = tramo_nombre
        
        # Determine current active tramo (first active with availability)
        if tramo_activo and count < tramo_cantidad and not tramo_actual:
            tramo_actual = tramo_nombre
    
    return {
        "enabled": event.get("tramos_enabled", False),
        "visible": event.get("tramos_visible", True),
        "tramos": tramos_info,
        "tramo_actual": tramo_actual,
        "tramo_agotado": tramo_anterior_agotado
    }

@api_router.post("/events/{event_id}/tramos/descontar")
async def descontar_entradas_tramo(event_id: str, cantidad: int = 20, admin: str = Depends(verify_admin)):
    """Descontar entradas del tramo activo (simular ventas) - admin only"""
    import uuid as uuid_module
    
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    if not event.get("tramos_enabled") or not event.get("tramos"):
        raise HTTPException(status_code=400, detail="Este evento no tiene tramos habilitados")
    
    # Find the active tramo with availability
    tramo_activo = None
    tramo_index = -1
    for i, tramo in enumerate(event["tramos"]):
        if tramo.get("activo", False):
            count = await db.reservations.count_documents({
                "event_id": event_id,
                "tramo": tramo.get("nombre", "")
            })
            if count < tramo.get("cantidad", 0):
                tramo_activo = tramo
                tramo_index = i
                break
    
    if not tramo_activo:
        raise HTTPException(status_code=400, detail="No hay tramo activo con disponibilidad")
    
    tramo_nombre = tramo_activo.get("nombre", "")
    tramo_cantidad = tramo_activo.get("cantidad", 0)
    
    # Count current reservations
    current_count = await db.reservations.count_documents({
        "event_id": event_id,
        "tramo": tramo_nombre
    })
    
    disponibles = tramo_cantidad - current_count
    entradas_a_crear = min(cantidad, disponibles)
    
    if entradas_a_crear <= 0:
        raise HTTPException(status_code=400, detail="No hay entradas disponibles en este tramo")
    
    # Create fake reservations to simulate sales
    now = datetime.now(timezone.utc).isoformat()
    reservations_to_insert = []
    for i in range(entradas_a_crear):
        reservation_id = str(uuid_module.uuid4())
        reservations_to_insert.append({
            "id": reservation_id,
            "event_id": event_id,
            "nombre": f"Reserva Manual #{current_count + i + 1}",
            "fecha_nacimiento": "01-01-1990",
            "telefono": "000000000",
            "email": f"manual_{reservation_id[:8]}@descuento.local",
            "newsletter_accepted": False,
            "created_at": now,
            "checked_in": False,
            "tramo": tramo_nombre,
            "es_descuento_manual": True
        })
    
    if reservations_to_insert:
        await db.reservations.insert_many(reservations_to_insert)
    
    # Check if tramo is now full and auto-activate next one
    new_count = current_count + entradas_a_crear
    tramo_agotado = new_count >= tramo_cantidad
    siguiente_tramo_activado = None
    
    if tramo_agotado and tramo_index < len(event["tramos"]) - 1:
        # Activate next tramo
        tramos_updated = event["tramos"].copy()
        for j in range(tramo_index + 1, len(tramos_updated)):
            next_tramo = tramos_updated[j]
            next_count = await db.reservations.count_documents({
                "event_id": event_id,
                "tramo": next_tramo.get("nombre", "")
            })
            if next_count < next_tramo.get("cantidad", 0):
                tramos_updated[j]["activo"] = True
                siguiente_tramo_activado = next_tramo.get("nombre", "")
                await db.events.update_one({"id": event_id}, {"$set": {"tramos": tramos_updated}})
                break
    
    return {
        "success": True,
        "message": f"Se han descontado {entradas_a_crear} entradas del tramo '{tramo_nombre}'",
        "entradas_descontadas": entradas_a_crear,
        "tramo": tramo_nombre,
        "disponibles_restantes": max(0, tramo_cantidad - new_count),
        "tramo_agotado": tramo_agotado,
        "siguiente_tramo_activado": siguiente_tramo_activado
    }

# Event Analytics Tracking
@api_router.post("/events/{event_id}/track-visit")
async def track_event_visit(event_id: str):
    """Track a visit to the event page"""
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    # Increment visit counter
    await db.events.update_one(
        {"id": event_id},
        {"$inc": {"visitas": 1}}
    )
    
    return {"success": True}

@api_router.post("/events/{event_id}/track-share")
async def track_event_share(event_id: str):
    """Track when the event is shared"""
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    # Increment share counter
    await db.events.update_one(
        {"id": event_id},
        {"$inc": {"compartidos": 1}}
    )
    
    return {"success": True}

@api_router.post("/events", response_model=Event)
async def create_event(event: EventCreate, admin: str = Depends(verify_admin)):
    """Create new event (admin only)"""
    event_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    
    event_doc = {
        "id": event_id,
        "nombre": event.nombre,
        "sala": event.sala,
        "fecha": event.fecha,
        "hora": event.hora,
        "fecha_hora_evento": event.fecha_hora_evento,
        "direccion": event.direccion,
        "flyer_url": event.flyer_url,
        "max_tickets": event.max_tickets,
        "activo": event.activo,
        "entradas_activas": True,
        "mensaje_desactivacion": None,
        "created_at": now
    }
    
    await db.events.insert_one(event_doc)
    return Event(**{k: v for k, v in event_doc.items() if k != "_id"})

@api_router.put("/events/{event_id}", response_model=Event)
async def update_event(event_id: str, event_update: EventUpdate, user: dict = Depends(verify_admin_or_gestor)):
    """Update event (admin or gestor with permission)"""
    existing = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    # If gestor, verify they have permission for this event
    if user.get("role") == "gestor":
        if not user.get("puede_gestionar_eventos"):
            raise HTTPException(status_code=403, detail="No tienes permiso para gestionar eventos")
        if event_id not in (user.get("eventos") or []):
            raise HTTPException(status_code=403, detail="No tienes permiso para editar este evento")
    
    update_data = {k: v for k, v in event_update.model_dump().items() if v is not None}
    if update_data:
        await db.events.update_one({"id": event_id}, {"$set": update_data})
    
    updated = await db.events.find_one({"id": event_id}, {"_id": 0})
    return Event(**updated)

@api_router.delete("/events/{event_id}")
async def delete_event(event_id: str, admin: str = Depends(verify_admin)):
    """Delete event (admin only)"""
    result = await db.events.delete_one({"id": event_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    return {"success": True, "message": "Evento eliminado"}

@api_router.delete("/events/{event_id}/reservations/reset")
async def reset_event_reservations(event_id: str, admin: str = Depends(verify_admin)):
    """Reset all reservations for an event (admin only)"""
    # Verify event exists
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    # Delete all reservations for this event
    result = await db.reservations.delete_many({"event_id": event_id})
    
    return {
        "success": True, 
        "message": f"Se han eliminado {result.deleted_count} reservas",
        "deleted_count": result.deleted_count
    }

# Reservations
@api_router.get("/events/{event_id}/reservations/count", response_model=CountResponse)
async def get_event_reservations_count(event_id: str):
    """Get reservation count for specific event"""
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    total = await db.reservations.count_documents({"event_id": event_id})
    max_tickets = event.get("max_tickets", 2000)
    
    return CountResponse(
        total=total,
        remaining=max(0, max_tickets - total),
        max_tickets=max_tickets
    )

@api_router.post("/reservations", response_model=ReservationResponse)
async def create_reservation(input: ReservationCreate):
    """Create reservation for an event (supports multiple tickets up to 5)"""
    # Get event
    event = await db.events.find_one({"id": input.event_id, "activo": True}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado o no activo")
    
    # Validate cantidad (1-5)
    cantidad = min(max(input.cantidad, 1), 5)
    
    # Check if event has started (1 minute before)
    event_datetime = None
    
    # Try to get datetime from fecha_hora_evento first
    if event.get("fecha_hora_evento"):
        try:
            fecha_str = event["fecha_hora_evento"]
            if "Z" in fecha_str:
                event_datetime = datetime.fromisoformat(fecha_str.replace("Z", "+00:00"))
            elif "+" in fecha_str or fecha_str.count("-") > 2:
                event_datetime = datetime.fromisoformat(fecha_str)
            else:
                event_datetime = datetime.fromisoformat(fecha_str).replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            pass
    
    # If no fecha_hora_evento, try to parse from fecha and hora fields
    if not event_datetime and event.get("fecha") and event.get("hora"):
        try:
            import re
            import locale
            
            # Extract time from hora (e.g., "23:00h" -> 23, 00)
            hora_match = re.match(r'(\d{1,2}):(\d{2})', event["hora"])
            if hora_match:
                hours = int(hora_match.group(1))
                minutes = int(hora_match.group(2))
                
                # Parse fecha (e.g., "21 de Marzo 2026")
                fecha_str = event["fecha"]
                meses = {
                    'enero': 1, 'febrero': 2, 'marzo': 3, 'abril': 4,
                    'mayo': 5, 'junio': 6, 'julio': 7, 'agosto': 8,
                    'septiembre': 9, 'octubre': 10, 'noviembre': 11, 'diciembre': 12
                }
                fecha_match = re.match(r'(\d{1,2})\s+de\s+(\w+)\s+(\d{4})', fecha_str, re.IGNORECASE)
                if fecha_match:
                    day = int(fecha_match.group(1))
                    month_name = fecha_match.group(2).lower()
                    year = int(fecha_match.group(3))
                    month = meses.get(month_name, 1)
                    event_datetime = datetime(year, month, day, hours, minutes, tzinfo=timezone.utc)
        except Exception:
            pass
    
    # Check time restriction
    if event_datetime:
        now = datetime.now(timezone.utc)
        time_until_event = (event_datetime - now).total_seconds()
        if time_until_event < 60:  # Less than 1 minute before event
            raise HTTPException(status_code=400, detail="Ya no se pueden realizar reservas para este evento. Las reservas cierran 1 minuto antes del inicio.")
    
    # Check if we have enough tickets available
    total = await db.reservations.count_documents({"event_id": input.event_id})
    max_tickets = event.get("max_tickets", 2000)
    available = max_tickets - total
    if available < cantidad:
        if available <= 0:
            raise HTTPException(status_code=400, detail="No quedan entradas disponibles para este evento")
        raise HTTPException(status_code=400, detail=f"Solo quedan {available} entradas disponibles")
    
    # Validate age (must be 18+)
    if input.fecha_nacimiento:
        try:
            # Parse date in DD/MM/YYYY or DD-MM-YYYY format
            separator = '/' if '/' in input.fecha_nacimiento else '-'
            date_parts = input.fecha_nacimiento.split(separator)
            if len(date_parts) == 3:
                day, month, year = int(date_parts[0]), int(date_parts[1]), int(date_parts[2])
                birth_date = datetime(year, month, day)
                today = datetime.now()
                age = today.year - birth_date.year
                if (today.month, today.day) < (birth_date.month, birth_date.day):
                    age -= 1
                if age < 18:
                    raise HTTPException(status_code=400, detail="Debes ser mayor de 18 años para reservar una entrada")
        except (ValueError, IndexError):
            pass  # If parsing fails, let it through (frontend should validate)
    
    # Create multiple reservations
    now_str = datetime.now(timezone.utc).isoformat()
    reservations_created = []
    
    for i in range(cantidad):
        reservation_id = str(uuid.uuid4())
        
        # Determine tramo if enabled
        tramo_asignado = None
        tramo_index = -1
        if event.get("tramos_enabled") and event.get("tramos"):
            tramos = event["tramos"]
            # Count reservations per tramo and find active one with availability
            for idx, tramo in enumerate(tramos):
                if tramo.get("activo", False):
                    tramo_nombre = tramo.get("nombre", "")
                    tramo_cantidad = tramo.get("cantidad", 0)
                    # Count existing reservations in this tramo
                    count = await db.reservations.count_documents({
                        "event_id": input.event_id,
                        "tramo": tramo_nombre
                    })
                    if count < tramo_cantidad:
                        tramo_asignado = tramo_nombre
                        tramo_index = idx
                        break
            
            if not tramo_asignado:
                if i == 0:
                    raise HTTPException(status_code=400, detail="No hay entradas disponibles en ningún tramo activo")
                else:
                    # Created some but ran out, stop here
                    break
        
        reservation_doc = {
            "id": reservation_id,
            "event_id": input.event_id,
            "nombre": input.nombre,
            "fecha_nacimiento": input.fecha_nacimiento,
            "telefono": input.telefono,
            "email": input.email,
            "newsletter_accepted": input.newsletter_accepted,
            "created_at": now_str,
            "checked_in": False,
            "tramo": tramo_asignado,
            "entrada_numero": i + 1,
            "total_entradas": cantidad,
            "rrpp_code": input.rrpp_code.upper() if input.rrpp_code else None
        }
        
        await db.reservations.insert_one(reservation_doc)
        reservations_created.append({k: v for k, v in reservation_doc.items() if k != "_id"})
        
        # Check remaining tickets and send aforo alert if needed
        if tramo_asignado and tramo_index >= 0:
            tramo_cantidad = event["tramos"][tramo_index].get("cantidad", 0)
            new_count = await db.reservations.count_documents({
                "event_id": input.event_id,
                "tramo": tramo_asignado
            })
            disponibles = tramo_cantidad - new_count
            
            # Send alert at 50 tickets remaining
            if disponibles == 50:
                asyncio.create_task(check_and_send_aforo_alerts(input.event_id, tramo_asignado, disponibles))
            
            # Check if tramo is now full and auto-activate next one
            if new_count >= tramo_cantidad:
                # Tramo is full, activate next one
                tramos_updated = event["tramos"].copy()
                for j in range(tramo_index + 1, len(tramos_updated)):
                    next_tramo = tramos_updated[j]
                    next_count = await db.reservations.count_documents({
                        "event_id": input.event_id,
                        "tramo": next_tramo.get("nombre", "")
                    })
                    if next_count < next_tramo.get("cantidad", 0):
                        tramos_updated[j]["activo"] = True
                        await db.events.update_one({"id": input.event_id}, {"$set": {"tramos": tramos_updated}})
                        logger.info(f"Auto-activated next tramo: {next_tramo.get('nombre')} for event {input.event_id}")
                        # Update local event object for next iteration
                        event["tramos"] = tramos_updated
                        break
    
    # Send email with all QR codes (non-blocking)
    asyncio.create_task(send_ticket_email_multiple(reservations_created, event))
    
    # Save or update user data for future auto-fill
    user_data = {
        "email": input.email.lower(),
        "nombre": input.nombre,
        "fecha_nacimiento": input.fecha_nacimiento,
        "telefono": input.telefono,
        "newsletter_accepted": input.newsletter_accepted,
        "updated_at": now_str
    }
    
    # Upsert user data
    await db.users.update_one(
        {"email": input.email.lower()},
        {"$set": user_data, "$setOnInsert": {"created_at": now_str}},
        upsert=True
    )
    
    return {
        "success": True,
        "reservation": reservations_created[0] if reservations_created else None,
        "reservations": reservations_created,
        "cantidad": len(reservations_created),
        "message": f"{'Reserva creada' if len(reservations_created) == 1 else f'{len(reservations_created)} reservas creadas'} exitosamente. Te hemos enviado {'el QR' if len(reservations_created) == 1 else 'los QRs'} a tu email."
    }

@api_router.get("/reservations/{reservation_id}")
async def get_reservation(reservation_id: str):
    """Get reservation by ID"""
    reservation = await db.reservations.find_one({"id": reservation_id}, {"_id": 0})
    if not reservation:
        raise HTTPException(status_code=404, detail="Reserva no encontrada")
    return reservation

@api_router.get("/admin/events/{event_id}/reservations", response_model=List[Reservation])
async def get_event_reservations(event_id: str, admin: str = Depends(verify_admin)):
    """Get all reservations for an event (admin only)"""
    reservations = await db.reservations.find(
        {"event_id": event_id}, 
        {"_id": 0}
    ).sort("created_at", -1).to_list(10000)
    return [Reservation(**r) for r in reservations]

@api_router.get("/admin/events/{event_id}/reservations/download")
async def download_reservations_csv(event_id: str, admin: str = Depends(verify_admin)):
    """Download all reservations for an event as CSV (admin only)"""
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    reservations = await db.reservations.find(
        {"event_id": event_id}, 
        {"_id": 0}
    ).sort("created_at", -1).to_list(10000)
    
    # Create CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Nombre", "Fecha Nacimiento", "Teléfono", "Email", "Newsletter", "Fecha Reserva", "Validada", "Fecha Validación"])
    
    for r in reservations:
        writer.writerow([
            r.get("id", ""),
            r.get("nombre", ""),
            r.get("fecha_nacimiento", r.get("edad", "")),  # Backward compat
            r.get("telefono", ""),
            r.get("email", ""),
            "Sí" if r.get("newsletter_accepted") else "No",
            r.get("created_at", ""),
            "Sí" if r.get("checked_in") else "No",
            r.get("checked_in_at", "")
        ])
    
    output.seek(0)
    filename = f"reservas_{event['nombre'].replace(' ', '_')}_{datetime.now().strftime('%Y%m%d')}.csv"
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@api_router.get("/admin/events/{event_id}/checked-in/download")
async def download_checked_in_csv(event_id: str, admin: str = Depends(verify_admin)):
    """Download only checked-in reservations for an event as CSV (admin only)"""
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    reservations = await db.reservations.find(
        {"event_id": event_id, "checked_in": True}, 
        {"_id": 0}
    ).sort("checked_in_at", -1).to_list(10000)
    
    # Create CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Nombre", "Fecha Nacimiento", "Teléfono", "Email", "Fecha Validación"])
    
    for r in reservations:
        writer.writerow([
            r.get("id", ""),
            r.get("nombre", ""),
            r.get("fecha_nacimiento", r.get("edad", "")),
            r.get("telefono", ""),
            r.get("email", ""),
            r.get("checked_in_at", "")
        ])
    
    output.seek(0)
    filename = f"asistentes_{event['nombre'].replace(' ', '_')}_{datetime.now().strftime('%Y%m%d')}.csv"
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@api_router.get("/admin/offline-cache")
async def get_offline_cache(admin: str = Depends(verify_admin)):
    """Get all active event reservations for offline caching"""
    # Get active events
    events = await db.events.find({"activo": True}, {"_id": 0}).to_list(100)
    
    cache_data = []
    for event in events:
        reservations = await db.reservations.find(
            {"event_id": event["id"]},
            {"_id": 0}
        ).to_list(10000)
        
        for res in reservations:
            cache_data.append({
                "qr_code": f"TAYTANTOS-{res['id']}",
                "reservation": res,
                "event": event,
                "already_checked_in": res.get("checked_in", False)
            })
    
    return {"data": cache_data, "count": len(cache_data)}

# QR Validation
class QRValidationResponse(BaseModel):
    valid: bool
    message: str
    reservation: Optional[dict] = None
    event: Optional[dict] = None
    already_checked_in: bool = False

@api_router.post("/validate-qr")
async def validate_qr(qr_code: str, user: str = Depends(verify_scanner_or_admin)):
    """Validate a QR code and mark as checked in"""
    # QR format: TAYTANTOS-{reservation_id}
    if not qr_code.startswith("TAYTANTOS-"):
        return QRValidationResponse(
            valid=False,
            message="Código QR inválido"
        )
    
    reservation_id = qr_code.replace("TAYTANTOS-", "")
    
    # Find reservation
    reservation = await db.reservations.find_one({"id": reservation_id}, {"_id": 0})
    if not reservation:
        return QRValidationResponse(
            valid=False,
            message="Reserva no encontrada"
        )
    
    # Get event info
    event = await db.events.find_one({"id": reservation["event_id"]}, {"_id": 0})
    
    # Check if entries are deactivated for this event
    if event and not event.get("entradas_activas", True):
        mensaje = event.get("mensaje_desactivacion") or "❌ Entrada caducada - Las entradas para este evento han sido desactivadas"
        return QRValidationResponse(
            valid=False,
            message=mensaje,
            reservation=reservation,
            event=event,
            already_checked_in=False
        )
    
    # Check if already checked in
    if reservation.get("checked_in"):
        return QRValidationResponse(
            valid=True,
            message="⚠️ Esta entrada ya fue validada anteriormente",
            reservation=reservation,
            event=event,
            already_checked_in=True
        )
    
    # Mark as checked in
    await db.reservations.update_one(
        {"id": reservation_id},
        {"$set": {"checked_in": True, "checked_in_at": datetime.now(timezone.utc).isoformat()}}
    )
    
    # Refresh reservation data
    reservation = await db.reservations.find_one({"id": reservation_id}, {"_id": 0})
    
    return QRValidationResponse(
        valid=True,
        message="✅ Entrada válida - Acceso permitido",
        reservation=reservation,
        event=event,
        already_checked_in=False
    )

# File Upload
ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB

@api_router.post("/upload")
async def upload_file(file: UploadFile = File(...), admin: str = Depends(verify_admin)):
    """Upload a flyer image to Cloudinary (admin only) - permanent storage"""
    # Validate file extension
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400, 
            detail=f"Formato no permitido. Usa: {', '.join(ALLOWED_EXTENSIONS)}"
        )
    
    # Read file content
    content = await file.read()
    
    # Validate file size
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="El archivo es demasiado grande (máx 5MB)")
    
    # Check if Cloudinary is configured
    if os.environ.get("CLOUDINARY_CLOUD_NAME"):
        try:
            # Upload to Cloudinary for permanent storage
            result = cloudinary.uploader.upload(
                content,
                folder="taytantos/flyers",
                resource_type="image",
                format=file_ext.replace(".", "")
            )
            
            # Return the Cloudinary URL (permanent)
            return {
                "success": True,
                "filename": result.get("public_id"),
                "url": result.get("secure_url")
            }
        except Exception as e:
            logger.error(f"Cloudinary upload error: {e}")
            # Fall back to local storage if Cloudinary fails
    
    # Fallback: Local storage (will be lost on redeploy)
    unique_filename = f"{uuid.uuid4()}{file_ext}"
    file_path = UPLOADS_DIR / unique_filename
    
    with open(file_path, "wb") as f:
        f.write(content)
    
    return {
        "success": True,
        "filename": unique_filename,
        "url": f"/api/uploads/{unique_filename}"
    }

# ================= MESAS & RESERVADOS ENDPOINTS =================

@api_router.get("/events/{event_id}/mesas/disponibles")
async def get_mesas_disponibles(event_id: str):
    """Get available mesas for an event"""
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    if not event.get("mesas_enabled"):
        return {"enabled": False, "mesas": [], "consumicion_minima": 0, "max_personas": 6}
    
    total_mesas = event.get("mesas_cantidad", 0)
    consumicion = event.get("mesas_consumicion_minima", 0)
    max_personas = event.get("mesas_max_personas", 6)
    
    # Get reserved mesas
    reservas = await db.mesa_reservations.find(
        {"event_id": event_id, "tipo": "mesa"},
        {"_id": 0, "numero_mesa": 1}
    ).to_list(1000)
    
    mesas_reservadas = {r["numero_mesa"] for r in reservas}
    
    mesas_disponibles = []
    for i in range(1, total_mesas + 1):
        mesas_disponibles.append({
            "numero": i,
            "disponible": i not in mesas_reservadas
        })
    
    return {
        "enabled": True,
        "mesas": mesas_disponibles,
        "consumicion_minima": consumicion,
        "max_personas": max_personas,
        "total": total_mesas,
        "disponibles": total_mesas - len(mesas_reservadas)
    }

@api_router.get("/events/{event_id}/reservados/disponibles")
async def get_reservados_disponibles(event_id: str):
    """Get available reservados for an event"""
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    if not event.get("reservados_enabled"):
        return {"enabled": False, "reservados": [], "consumicion_minima": 0, "max_personas": 6}
    
    total_reservados = event.get("reservados_cantidad", 0)
    consumicion = event.get("reservados_consumicion_minima", 0)
    max_personas = event.get("reservados_max_personas", 6)
    
    # Get reserved reservados
    reservas = await db.mesa_reservations.find(
        {"event_id": event_id, "tipo": "reservado"},
        {"_id": 0, "numero_mesa": 1}
    ).to_list(1000)
    
    reservados_ocupados = {r["numero_mesa"] for r in reservas}
    
    reservados_disponibles = []
    for i in range(1, total_reservados + 1):
        reservados_disponibles.append({
            "numero": i,
            "disponible": i not in reservados_ocupados
        })
    
    return {
        "enabled": True,
        "reservados": reservados_disponibles,
        "consumicion_minima": consumicion,
        "max_personas": max_personas,
        "total": total_reservados,
        "disponibles": total_reservados - len(reservados_ocupados)
    }

@api_router.post("/mesas/reservar")
async def crear_reserva_mesa(input: MesaReservationCreate, request: Request):
    """Create a mesa or reservado reservation"""
    event = await db.events.find_one({"id": input.event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    # Validate type and availability
    if input.tipo == "mesa":
        if not event.get("mesas_enabled"):
            raise HTTPException(status_code=400, detail="Las mesas no están habilitadas para este evento")
        total = event.get("mesas_cantidad", 0)
        consumicion = event.get("mesas_consumicion_minima", 0)
        max_personas = event.get("mesas_max_personas", 6)
    elif input.tipo == "reservado":
        if not event.get("reservados_enabled"):
            raise HTTPException(status_code=400, detail="Los reservados no están habilitados para este evento")
        total = event.get("reservados_cantidad", 0)
        consumicion = event.get("reservados_consumicion_minima", 0)
        max_personas = event.get("reservados_max_personas", 6)
    else:
        raise HTTPException(status_code=400, detail="Tipo inválido. Usa 'mesa' o 'reservado'")
    
    # Check if number is valid
    if input.numero_mesa < 1 or input.numero_mesa > total:
        raise HTTPException(status_code=400, detail=f"Número de {input.tipo} inválido")
    
    # Check if already reserved
    existing = await db.mesa_reservations.find_one({
        "event_id": input.event_id,
        "tipo": input.tipo,
        "numero_mesa": input.numero_mesa
    })
    
    if existing:
        raise HTTPException(status_code=400, detail=f"Esta {input.tipo} ya está reservada")
    
    # Validate num_personas with dynamic max
    if input.num_personas > max_personas:
        raise HTTPException(status_code=400, detail=f"El máximo de personas por {input.tipo} es {max_personas}")
    
    reservation_id = str(uuid.uuid4())
    now_str = datetime.now(timezone.utc).isoformat()
    
    reservation_doc = {
        "id": reservation_id,
        "event_id": input.event_id,
        "tipo": input.tipo,
        "numero_mesa": input.numero_mesa,
        "nombre": input.nombre,
        "email": input.email.lower(),
        "telefono": input.telefono,
        "num_personas": input.num_personas,
        "consumicion_minima": consumicion,
        "metodo_pago": input.metodo_pago,
        "pagado": False,
        "payment_session_id": None,
        "created_at": now_str
    }
    
    # If online payment, create Stripe session
    if input.metodo_pago == "online" and consumicion > 0:
        try:
            checkout = get_stripe_checkout(request)
            
            # Get origin from referer or construct it
            origin_url = request.headers.get("origin", str(request.base_url).rstrip('/'))
            
            success_url = f"{origin_url}/mesa-success?session_id={{CHECKOUT_SESSION_ID}}&event_id={input.event_id}&tipo={input.tipo}"
            cancel_url = f"{origin_url}/events/{input.event_id}?payment=cancelled"
            
            metadata = {
                "reservation_id": reservation_id,
                "event_id": input.event_id,
                "tipo": input.tipo,
                "numero_mesa": str(input.numero_mesa),
                "nombre": input.nombre,
                "email": input.email,
                "telefono": input.telefono,
                "num_personas": str(input.num_personas)
            }
            
            checkout_request = CheckoutSessionRequest(
                amount=float(consumicion),
                currency="eur",
                success_url=success_url,
                cancel_url=cancel_url,
                metadata=metadata
            )
            
            session: CheckoutSessionResponse = await checkout.create_checkout_session(checkout_request)
            reservation_doc["payment_session_id"] = session.session_id
            
            await db.mesa_reservations.insert_one(reservation_doc)
            
            return {
                "success": True,
                "reservation": {k: v for k, v in reservation_doc.items() if k != "_id"},
                "checkout_url": session.url,
                "requires_payment": True,
                "message": f"Reserva de {input.tipo} creada. Por favor completa el pago."
            }
            
        except Exception as e:
            logger.error(f"Error creating checkout for mesa: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Error al crear la sesión de pago: {str(e)}")
    
    # Local payment - just create reservation
    await db.mesa_reservations.insert_one(reservation_doc)
    
    # Send confirmation email
    tipo_label = "Mesa" if input.tipo == "mesa" else "Reservado"
    try:
        email_html = f"""
        <div style="background-color: #0a0a0a; padding: 40px; font-family: Arial, sans-serif;">
            <div style="max-width: 500px; margin: 0 auto; background-color: #1a1a1a; border: 2px solid #ec00e8;">
                <div style="background: linear-gradient(90deg, #ec00e8, #00f3ff); height: 4px;"></div>
                <div style="padding: 30px; text-align: center;">
                    <h1 style="color: #ec00e8; font-size: 28px; margin-bottom: 10px;">TAYTANTOS</h1>
                    <p style="color: #a1a1aa; font-size: 12px;">¡¡SIENTE LA MÚSICA!!</p>
                    
                    <div style="background-color: #2a2a2a; padding: 20px; margin: 20px 0; border-left: 4px solid #00f3ff;">
                        <h2 style="color: #00f3ff; margin: 0 0 10px;">Reserva de {tipo_label} Confirmada</h2>
                        <p style="color: #ffffff; font-size: 24px; font-weight: bold; margin: 0;">{tipo_label} #{input.numero_mesa}</p>
                    </div>
                    
                    <div style="text-align: left; color: #ffffff; padding: 20px;">
                        <p><strong style="color: #ec00e8;">Evento:</strong> {event.get('nombre', '')}</p>
                        <p><strong style="color: #ec00e8;">Fecha:</strong> {event.get('fecha', '')} - {event.get('hora', '')}</p>
                        <p><strong style="color: #ec00e8;">Lugar:</strong> {event.get('sala', '')}</p>
                        <p><strong style="color: #ec00e8;">Personas:</strong> {input.num_personas}</p>
                        <p><strong style="color: #ec00e8;">Consumición mínima:</strong> {consumicion:.2f} €</p>
                        <p><strong style="color: #ec00e8;">Método de pago:</strong> {'Pago en local' if input.metodo_pago == 'local' else 'Pago online'}</p>
                    </div>
                    
                    <div style="margin-top: 20px; padding: 15px; background-color: #ec00e8; color: white;">
                        <p style="margin: 0; font-weight: bold;">ID Reserva: {reservation_id[:8].upper()}</p>
                    </div>
                    
                    <p style="color: #71717a; font-size: 12px; margin-top: 20px;">
                        Presenta este email en la entrada del evento.
                    </p>
                </div>
            </div>
        </div>
        """
        
        resend.emails.send({
            "from": SENDER_EMAIL,
            "to": [input.email],
            "subject": f"Reserva de {tipo_label} #{input.numero_mesa} - {event.get('nombre', 'TAYTANTOS')}",
            "html": email_html
        })
        logger.info(f"Mesa reservation email sent to {input.email}")
    except Exception as e:
        logger.error(f"Failed to send mesa reservation email: {str(e)}")
    
    return {
        "success": True,
        "reservation": {k: v for k, v in reservation_doc.items() if k != "_id"},
        "requires_payment": False,
        "message": f"Reserva de {input.tipo} #{input.numero_mesa} confirmada. Te hemos enviado un email de confirmación."
    }

@api_router.get("/mesas/payment-status/{session_id}")
async def get_mesa_payment_status(session_id: str, request: Request):
    """Check payment status for a mesa/reservado reservation"""
    try:
        checkout = get_stripe_checkout(request)
        status: CheckoutStatusResponse = await checkout.get_checkout_status(session_id)
        
        # Find the reservation
        reservation = await db.mesa_reservations.find_one(
            {"payment_session_id": session_id},
            {"_id": 0}
        )
        
        if not reservation:
            raise HTTPException(status_code=404, detail="Reserva no encontrada")
        
        # Update payment status if paid
        if status.payment_status == "paid" and not reservation.get("pagado"):
            await db.mesa_reservations.update_one(
                {"payment_session_id": session_id},
                {"$set": {"pagado": True, "updated_at": datetime.now(timezone.utc).isoformat()}}
            )
            reservation["pagado"] = True
            
            # Send confirmation email
            event = await db.events.find_one({"id": reservation["event_id"]}, {"_id": 0})
            if event:
                tipo_label = "Mesa" if reservation["tipo"] == "mesa" else "Reservado"
                try:
                    email_html = f"""
                    <div style="background-color: #0a0a0a; padding: 40px; font-family: Arial, sans-serif;">
                        <div style="max-width: 500px; margin: 0 auto; background-color: #1a1a1a; border: 2px solid #ec00e8;">
                            <div style="background: linear-gradient(90deg, #ec00e8, #00f3ff); height: 4px;"></div>
                            <div style="padding: 30px; text-align: center;">
                                <h1 style="color: #ec00e8; font-size: 28px; margin-bottom: 10px;">TAYTANTOS</h1>
                                <p style="color: #00ff00; font-size: 16px; font-weight: bold;">✅ PAGO CONFIRMADO</p>
                                
                                <div style="background-color: #2a2a2a; padding: 20px; margin: 20px 0; border-left: 4px solid #00f3ff;">
                                    <h2 style="color: #00f3ff; margin: 0 0 10px;">Reserva de {tipo_label}</h2>
                                    <p style="color: #ffffff; font-size: 24px; font-weight: bold; margin: 0;">{tipo_label} #{reservation['numero_mesa']}</p>
                                </div>
                                
                                <div style="text-align: left; color: #ffffff; padding: 20px;">
                                    <p><strong style="color: #ec00e8;">Evento:</strong> {event.get('nombre', '')}</p>
                                    <p><strong style="color: #ec00e8;">Fecha:</strong> {event.get('fecha', '')} - {event.get('hora', '')}</p>
                                    <p><strong style="color: #ec00e8;">Lugar:</strong> {event.get('sala', '')}</p>
                                    <p><strong style="color: #ec00e8;">Personas:</strong> {reservation['num_personas']}</p>
                                    <p><strong style="color: #00ff00;">Pagado:</strong> {reservation['consumicion_minima']:.2f} €</p>
                                </div>
                                
                                <div style="margin-top: 20px; padding: 15px; background-color: #ec00e8; color: white;">
                                    <p style="margin: 0; font-weight: bold;">ID Reserva: {reservation['id'][:8].upper()}</p>
                                </div>
                            </div>
                        </div>
                    </div>
                    """
                    
                    resend.emails.send({
                        "from": SENDER_EMAIL,
                        "to": [reservation['email']],
                        "subject": f"✅ Pago confirmado - {tipo_label} #{reservation['numero_mesa']} - {event.get('nombre', 'TAYTANTOS')}",
                        "html": email_html
                    })
                except Exception as e:
                    logger.error(f"Failed to send payment confirmation email: {str(e)}")
        
        return {
            "success": True,
            "status": status.status,
            "payment_status": status.payment_status,
            "reservation": reservation
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error checking mesa payment status: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error al verificar el pago: {str(e)}")

@api_router.get("/admin/events/{event_id}/mesas")
async def get_event_mesas(event_id: str, admin: str = Depends(verify_admin)):
    """Get all mesa/reservado reservations for an event"""
    reservations = await db.mesa_reservations.find(
        {"event_id": event_id},
        {"_id": 0}
    ).sort("created_at", -1).to_list(1000)
    
    mesas = [r for r in reservations if r.get("tipo") == "mesa"]
    reservados = [r for r in reservations if r.get("tipo") == "reservado"]
    
    return {
        "mesas": mesas,
        "reservados": reservados,
        "stats": {
            "total_mesas": len(mesas),
            "total_reservados": len(reservados),
            "mesas_pagadas": sum(1 for m in mesas if m.get("pagado") or m.get("metodo_pago") == "local"),
            "reservados_pagados": sum(1 for r in reservados if r.get("pagado") or r.get("metodo_pago") == "local"),
            "total_personas_mesas": sum(m.get("num_personas", 0) for m in mesas),
            "total_personas_reservados": sum(r.get("num_personas", 0) for r in reservados)
        }
    }

@api_router.get("/admin/events/{event_id}/mesas/download")
async def download_mesas_csv(event_id: str, admin: str = Depends(verify_admin)):
    """Download mesa/reservado reservations as CSV"""
    event = await db.events.find_one({"id": event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    reservations = await db.mesa_reservations.find(
        {"event_id": event_id},
        {"_id": 0}
    ).sort([("tipo", 1), ("numero_mesa", 1)]).to_list(1000)
    
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Tipo", "Número", "Nombre", "Email", "Teléfono", "Personas", "Consumición Mínima", "Método Pago", "Pagado", "Fecha Reserva"])
    
    for r in reservations:
        writer.writerow([
            r.get("tipo", "").upper(),
            r.get("numero_mesa", ""),
            r.get("nombre", ""),
            r.get("email", ""),
            r.get("telefono", ""),
            r.get("num_personas", ""),
            f"{r.get('consumicion_minima', 0):.2f} €",
            "Online" if r.get("metodo_pago") == "online" else "En local",
            "Sí" if r.get("pagado") or r.get("metodo_pago") == "local" else "Pendiente",
            r.get("created_at", "")
        ])
    
    output.seek(0)
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=reservas-mesas-{event.get('nombre', 'evento').replace(' ', '_')}.csv"
        }
    )

@api_router.delete("/admin/mesas/{reservation_id}")
async def delete_mesa_reservation(reservation_id: str, admin: str = Depends(verify_admin)):
    """Delete a mesa/reservado reservation"""
    result = await db.mesa_reservations.delete_one({"id": reservation_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Reserva no encontrada")
    return {"success": True, "message": "Reserva eliminada"}

# ================= STRIPE PAYMENT ENDPOINTS =================

def get_stripe_checkout(request: Request) -> StripeCheckout:
    """Get or create Stripe checkout instance"""
    global stripe_checkout
    if stripe_checkout is None:
        host_url = str(request.base_url).rstrip('/')
        webhook_url = f"{host_url}/api/webhook/stripe"
        stripe_checkout = StripeCheckout(api_key=STRIPE_API_KEY, webhook_url=webhook_url)
    return stripe_checkout

@api_router.post("/payments/checkout")
async def create_payment_checkout(input: PaymentCheckoutRequest, request: Request):
    """Create a Stripe checkout session for ticket purchase"""
    # Fetch the event
    event = await db.events.find_one({"id": input.event_id}, {"_id": 0})
    if not event:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    
    # Check if event has payment enabled
    if not event.get("pago_habilitado") or not event.get("precio"):
        raise HTTPException(status_code=400, detail="Este evento no tiene pagos habilitados")
    
    # Get price from server (NEVER trust frontend for amount)
    price_per_ticket = float(event.get("precio", 0))
    if price_per_ticket <= 0:
        raise HTTPException(status_code=400, detail="Precio de entrada no configurado")
    
    total_amount = price_per_ticket * input.cantidad
    
    # Generate success and cancel URLs
    success_url = f"{input.origin_url}/payment-success?session_id={{CHECKOUT_SESSION_ID}}&event_id={input.event_id}"
    cancel_url = f"{input.origin_url}/events/{input.event_id}?payment=cancelled"
    
    # Create transaction ID
    transaction_id = str(uuid.uuid4())
    
    # Metadata for tracking
    metadata = {
        "transaction_id": transaction_id,
        "event_id": input.event_id,
        "event_name": event.get("nombre", ""),
        "cantidad": str(input.cantidad),
        "email": input.email,
        "nombre": input.nombre,
        "fecha_nacimiento": input.fecha_nacimiento,
        "telefono": input.telefono,
        "newsletter_accepted": str(input.newsletter_accepted),
        "rrpp_code": input.rrpp_code or ""
    }
    
    try:
        # Get Stripe checkout instance
        checkout = get_stripe_checkout(request)
        
        # Create checkout session
        checkout_request = CheckoutSessionRequest(
            amount=total_amount,
            currency="eur",
            success_url=success_url,
            cancel_url=cancel_url,
            metadata=metadata
        )
        
        session: CheckoutSessionResponse = await checkout.create_checkout_session(checkout_request)
        
        # Create payment transaction record
        now_str = datetime.now(timezone.utc).isoformat()
        transaction_doc = {
            "id": transaction_id,
            "session_id": session.session_id,
            "event_id": input.event_id,
            "event_name": event.get("nombre", ""),
            "email": input.email.lower(),
            "nombre": input.nombre,
            "fecha_nacimiento": input.fecha_nacimiento,
            "telefono": input.telefono,
            "newsletter_accepted": input.newsletter_accepted,
            "cantidad": input.cantidad,
            "amount": total_amount,
            "currency": "eur",
            "status": "pending",
            "payment_status": "initiated",
            "rrpp_code": input.rrpp_code.upper() if input.rrpp_code else None,
            "metadata": metadata,
            "created_at": now_str,
            "updated_at": now_str
        }
        
        await db.payment_transactions.insert_one(transaction_doc)
        logger.info(f"Payment transaction created: {transaction_id} for event {input.event_id}")
        
        return {
            "success": True,
            "checkout_url": session.url,
            "session_id": session.session_id,
            "transaction_id": transaction_id,
            "amount": total_amount,
            "currency": "eur"
        }
        
    except Exception as e:
        logger.error(f"Error creating checkout session: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error al crear la sesión de pago: {str(e)}")

@api_router.get("/payments/status/{session_id}")
async def get_payment_status(session_id: str, request: Request):
    """Get payment status and process successful payments"""
    try:
        checkout = get_stripe_checkout(request)
        status: CheckoutStatusResponse = await checkout.get_checkout_status(session_id)
        
        # Find the transaction
        transaction = await db.payment_transactions.find_one(
            {"session_id": session_id},
            {"_id": 0}
        )
        
        if not transaction:
            raise HTTPException(status_code=404, detail="Transacción no encontrada")
        
        now_str = datetime.now(timezone.utc).isoformat()
        
        # Update transaction status
        new_status = "pending"
        if status.payment_status == "paid":
            new_status = "completed"
        elif status.status == "expired":
            new_status = "expired"
        elif status.status == "complete" and status.payment_status != "paid":
            new_status = "cancelled"
        
        # Check if already processed to prevent double processing
        if transaction.get("status") == "completed" and transaction.get("reservations_created"):
            # Already processed, return existing data
            return {
                "success": True,
                "status": status.status,
                "payment_status": status.payment_status,
                "transaction_status": transaction.get("status"),
                "already_processed": True,
                "reservations": transaction.get("reservations_created", [])
            }
        
        # Update transaction
        await db.payment_transactions.update_one(
            {"session_id": session_id},
            {"$set": {
                "status": new_status,
                "payment_status": status.payment_status,
                "updated_at": now_str
            }}
        )
        
        reservations_created = []
        
        # If payment successful and not yet processed, create reservations
        if status.payment_status == "paid" and new_status == "completed":
            # Create reservations
            event = await db.events.find_one({"id": transaction["event_id"]}, {"_id": 0})
            
            if event:
                for i in range(transaction["cantidad"]):
                    reservation_id = str(uuid.uuid4())
                    
                    # Determine tramo if enabled
                    tramo_asignado = None
                    if event.get("tramos_enabled") and event.get("tramos"):
                        for tramo in event["tramos"]:
                            if tramo.get("activo", False):
                                tramo_nombre = tramo.get("nombre", "")
                                tramo_cantidad = tramo.get("cantidad", 0)
                                count = await db.reservations.count_documents({
                                    "event_id": transaction["event_id"],
                                    "tramo": tramo_nombre
                                })
                                if count < tramo_cantidad:
                                    tramo_asignado = tramo_nombre
                                    break
                    
                    reservation_doc = {
                        "id": reservation_id,
                        "event_id": transaction["event_id"],
                        "nombre": transaction["nombre"],
                        "fecha_nacimiento": transaction.get("fecha_nacimiento", ""),
                        "telefono": transaction.get("telefono", ""),
                        "email": transaction["email"],
                        "newsletter_accepted": transaction.get("newsletter_accepted", True),
                        "created_at": now_str,
                        "checked_in": False,
                        "tramo": tramo_asignado,
                        "entrada_numero": i + 1,
                        "total_entradas": transaction["cantidad"],
                        "rrpp_code": transaction.get("rrpp_code"),
                        "payment_transaction_id": transaction["id"],
                        "paid": True
                    }
                    
                    await db.reservations.insert_one(reservation_doc)
                    reservations_created.append({k: v for k, v in reservation_doc.items() if k != "_id"})
                
                # Update transaction with created reservations
                await db.payment_transactions.update_one(
                    {"session_id": session_id},
                    {"$set": {
                        "reservations_created": reservations_created,
                        "updated_at": datetime.now(timezone.utc).isoformat()
                    }}
                )
                
                # Send email with QR codes
                asyncio.create_task(send_ticket_email_multiple(reservations_created, event))
                
                # Save user data for auto-fill
                user_data = {
                    "email": transaction["email"].lower(),
                    "nombre": transaction["nombre"],
                    "fecha_nacimiento": transaction.get("fecha_nacimiento", ""),
                    "telefono": transaction.get("telefono", ""),
                    "newsletter_accepted": transaction.get("newsletter_accepted", True),
                    "updated_at": now_str
                }
                await db.users.update_one(
                    {"email": transaction["email"].lower()},
                    {"$set": user_data, "$setOnInsert": {"created_at": now_str}},
                    upsert=True
                )
                
                logger.info(f"Payment completed: {transaction['cantidad']} reservations created for {transaction['email']}")
        
        return {
            "success": True,
            "status": status.status,
            "payment_status": status.payment_status,
            "transaction_status": new_status,
            "already_processed": False,
            "reservations": reservations_created
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error checking payment status: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error al verificar el estado del pago: {str(e)}")

@api_router.post("/webhook/stripe")
async def stripe_webhook(request: Request):
    """Handle Stripe webhooks"""
    try:
        body = await request.body()
        signature = request.headers.get("Stripe-Signature")
        
        checkout = get_stripe_checkout(request)
        webhook_response = await checkout.handle_webhook(body, signature)
        
        # Log webhook event
        logger.info(f"Stripe webhook received: {webhook_response.event_type}, session: {webhook_response.session_id}")
        
        # Update transaction based on webhook
        if webhook_response.session_id:
            now_str = datetime.now(timezone.utc).isoformat()
            
            new_status = "pending"
            if webhook_response.payment_status == "paid":
                new_status = "completed"
            elif webhook_response.event_type in ["checkout.session.expired", "checkout.session.async_payment_failed"]:
                new_status = "expired"
            
            await db.payment_transactions.update_one(
                {"session_id": webhook_response.session_id},
                {"$set": {
                    "status": new_status,
                    "payment_status": webhook_response.payment_status or "unknown",
                    "webhook_event": webhook_response.event_type,
                    "updated_at": now_str
                }}
            )
        
        return {"success": True, "received": True}
        
    except Exception as e:
        logger.error(f"Webhook error: {str(e)}")
        return {"success": False, "error": str(e)}

@api_router.get("/admin/payments", response_model=List[dict])
async def get_all_payments(admin: str = Depends(verify_admin)):
    """Get all payment transactions (admin only)"""
    transactions = await db.payment_transactions.find(
        {},
        {"_id": 0}
    ).sort("created_at", -1).to_list(1000)
    return transactions

@api_router.get("/admin/events/{event_id}/payments")
async def get_event_payments(event_id: str, admin: str = Depends(verify_admin)):
    """Get payment transactions for a specific event"""
    transactions = await db.payment_transactions.find(
        {"event_id": event_id},
        {"_id": 0}
    ).sort("created_at", -1).to_list(1000)
    
    # Calculate stats
    total_transactions = len(transactions)
    completed = sum(1 for t in transactions if t.get("status") == "completed")
    total_revenue = sum(t.get("amount", 0) for t in transactions if t.get("status") == "completed")
    
    return {
        "transactions": transactions,
        "stats": {
            "total": total_transactions,
            "completed": completed,
            "pending": sum(1 for t in transactions if t.get("status") == "pending"),
            "cancelled": sum(1 for t in transactions if t.get("status") in ["cancelled", "expired"]),
            "total_revenue": total_revenue
        }
    }

# Include the router in the main app
app.include_router(api_router)

# Mount uploads directory for static file serving
app.mount("/api/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Health check endpoint for debugging production
@app.get("/api/health")
async def health_check():
    """Check database connection and superuser status"""
    try:
        # Test database connection
        await db.command("ping")
        db_status = "connected"
        
        # Check if superuser exists
        superuser = await db.superuser.find_one({}, {"_id": 0, "password_hash": 0})
        superuser_status = "exists" if superuser else "not_found"
        superuser_username = superuser.get("username", "N/A") if superuser else "N/A"
        
        # Count events
        events_count = await db.events.count_documents({})
        active_events = await db.events.count_documents({"activo": True})
        
        return {
            "status": "ok",
            "database": db_status,
            "superuser": superuser_status,
            "superuser_username": superuser_username,
            "events_count": events_count,
            "active_events": active_events,
            "configured_admin": ADMIN_USERNAME
        }
    except Exception as e:
        return {
            "status": "error",
            "error": str(e)
        }

# Emergency repair endpoint - fixes superuser and activates events
@app.get("/api/repair")
async def repair_database():
    """Emergency repair: reset superuser and activate all events"""
    import hashlib
    results = []
    
    try:
        # 1. Force reset superuser with configured credentials
        password_hash = hashlib.sha256(ADMIN_PASSWORD.encode()).hexdigest()
        await db.superuser.delete_many({})  # Remove all existing superusers
        await db.superuser.insert_one({
            "username": ADMIN_USERNAME,
            "password_hash": password_hash,
            "nombre": "Administrador Principal",
            "email": "",
            "created_at": datetime.now(timezone.utc).isoformat()
        })
        results.append(f"✅ Superuser '{ADMIN_USERNAME}' reset successfully")
        
        # 2. Activate all events
        update_result = await db.events.update_many({}, {"$set": {"activo": True}})
        results.append(f"✅ Activated {update_result.modified_count} events")
        
        # 3. Count results
        events = await db.events.find({}, {"_id": 0, "id": 1, "nombre": 1, "activo": 1}).to_list(100)
        
        return {
            "status": "repaired",
            "actions": results,
            "superuser_username": ADMIN_USERNAME,
            "events": events
        }
    except Exception as e:
        return {
            "status": "error",
            "error": str(e),
            "actions": results
        }


@app.on_event("startup")
async def startup_db_client():
    """Initialize database and repair on startup"""
    import hashlib
    
    # 1. Force reset superuser with configured credentials
    password_hash = hashlib.sha256(ADMIN_PASSWORD.encode()).hexdigest()
    await db.superuser.delete_many({})  # Remove all existing superusers
    await db.superuser.insert_one({
        "username": ADMIN_USERNAME,
        "password_hash": password_hash,
        "nombre": "Administrador Principal",
        "email": "",
        "created_at": datetime.now(timezone.utc).isoformat()
    })
    logger.info(f"✅ Superuser '{ADMIN_USERNAME}' initialized")
    
    # 2. Activate all events automatically
    result = await db.events.update_many({}, {"$set": {"activo": True}})
    logger.info(f"✅ Activated {result.modified_count} events")

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
