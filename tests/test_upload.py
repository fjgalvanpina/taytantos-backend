import pytest
import requests
import os
import base64
import io
from PIL import Image

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'taytantos2025')


def get_admin_headers():
    credentials = base64.b64encode(f"{ADMIN_USERNAME}:{ADMIN_PASSWORD}".encode()).decode()
    return {"Authorization": f"Basic {credentials}"}


def make_test_image(fmt='PNG', size=(100, 100)):
    """Create an in-memory test image."""
    img = Image.new('RGB', size, color=(255, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    buf.seek(0)
    return buf


class TestFileUpload:
    def test_upload_requires_admin_auth(self):
        """POST /api/upload without auth returns 401"""
        buf = make_test_image()
        response = requests.post(
            f"{BASE_URL}/api/upload",
            files={"file": ("test.png", buf, "image/png")}
        )
        assert response.status_code == 401

    def test_upload_wrong_credentials(self):
        """POST /api/upload with wrong credentials returns 401"""
        wrong = base64.b64encode(b"wrong:wrong").decode()
        buf = make_test_image()
        response = requests.post(
            f"{BASE_URL}/api/upload",
            files={"file": ("test.png", buf, "image/png")},
            headers={"Authorization": f"Basic {wrong}"}
        )
        assert response.status_code == 401

    def test_upload_png_success(self):
        """POST /api/upload with valid PNG returns url"""
        buf = make_test_image('PNG')
        response = requests.post(
            f"{BASE_URL}/api/upload",
            files={"file": ("test.png", buf, "image/png")},
            headers=get_admin_headers()
        )
        assert response.status_code == 200
        data = response.json()
        assert data.get("success") is True
        assert "url" in data
        assert data["url"].startswith("/api/uploads/")
        assert data["url"].endswith(".png")

    def test_upload_jpeg_success(self):
        """POST /api/upload with valid JPEG returns url"""
        buf = make_test_image('JPEG')
        response = requests.post(
            f"{BASE_URL}/api/upload",
            files={"file": ("test.jpg", buf, "image/jpeg")},
            headers=get_admin_headers()
        )
        assert response.status_code == 200
        data = response.json()
        assert data.get("success") is True
        assert "url" in data

    def test_upload_invalid_extension_rejected(self):
        """POST /api/upload with .txt file returns 400"""
        buf = io.BytesIO(b"not an image")
        response = requests.post(
            f"{BASE_URL}/api/upload",
            files={"file": ("document.txt", buf, "text/plain")},
            headers=get_admin_headers()
        )
        assert response.status_code == 400

    def test_upload_pdf_rejected(self):
        """POST /api/upload with .pdf file returns 400"""
        buf = io.BytesIO(b"%PDF-1.4 test content")
        response = requests.post(
            f"{BASE_URL}/api/upload",
            files={"file": ("document.pdf", buf, "application/pdf")},
            headers=get_admin_headers()
        )
        assert response.status_code == 400

    def test_uploaded_file_served(self):
        """Uploaded file is accessible via /api/uploads/{filename}"""
        buf = make_test_image('PNG')
        upload_resp = requests.post(
            f"{BASE_URL}/api/upload",
            files={"file": ("serve_test.png", buf, "image/png")},
            headers=get_admin_headers()
        )
        assert upload_resp.status_code == 200
        url_path = upload_resp.json()["url"]  # e.g. /api/uploads/uuid.png
        full_url = f"{BASE_URL}{url_path}"
        serve_resp = requests.get(full_url)
        assert serve_resp.status_code == 200
        assert serve_resp.headers.get("content-type", "").startswith("image/")

    def test_upload_response_has_filename(self):
        """POST /api/upload response includes filename field"""
        buf = make_test_image('PNG')
        response = requests.post(
            f"{BASE_URL}/api/upload",
            files={"file": ("filename_test.png", buf, "image/png")},
            headers=get_admin_headers()
        )
        assert response.status_code == 200
        data = response.json()
        assert "filename" in data
        assert data["filename"].endswith(".png")
