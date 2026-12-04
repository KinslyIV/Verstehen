import hashlib
import struct
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.tests.shell.test_api import TOKEN, desktop_client
from verstehen.teaching.images import MAX_IMAGE_BYTES

HEADERS = {"x-verstehen-token": TOKEN}


def encoded(size: tuple[int, int], format: str, mode: str = "RGB") -> bytes:
    output = BytesIO()
    Image.new(mode, size, "white").save(output, format=format)
    return output.getvalue()


def upload(client: TestClient, data: bytes):
    return client.post("/api/images", content=data, headers=HEADERS)


@pytest.mark.parametrize("format", ["PNG", "JPEG", "GIF", "WEBP", "BMP"])
def test_each_accepted_format_is_stored_as_png_or_jpeg_and_served_back(
    tmp_path: Path, format: str
):
    with desktop_client(tmp_path) as client:
        response = upload(client, encoded((30, 20), format))
        assert response.status_code == 200
        body = response.json()
        assert body["extension"] in ("png", "jpeg")
        assert (body["width"], body["height"]) == (30, 20)
        stored = tmp_path / "images" / f"{body['sha256']}.{body['extension']}"
        assert hashlib.sha256(stored.read_bytes()).hexdigest() == body["sha256"]
        served = client.get(
            f"/api/images/{body['sha256']}.{body['extension']}", headers=HEADERS
        )
        assert served.status_code == 200
        assert served.content == stored.read_bytes()


def test_an_animated_png_is_stored_as_a_still_png(tmp_path: Path):
    frames = [Image.new("RGB", (30, 20), color) for color in ("red", "blue")]
    output = BytesIO()
    frames[0].save(output, format="PNG", save_all=True, append_images=frames[1:])
    animated = output.getvalue()
    assert b"acTL" in animated
    with desktop_client(tmp_path) as client:
        response = upload(client, animated)
        assert response.status_code == 200
        body = response.json()
        assert (body["extension"], body["width"], body["height"]) == ("png", 30, 20)
        stored = tmp_path / "images" / f"{body['sha256']}.png"
        assert b"acTL" not in stored.read_bytes()


def test_large_images_shrink_to_1600_pixels_on_the_long_side(tmp_path: Path):
    with desktop_client(tmp_path) as client:
        body = upload(client, encoded((3200, 1600), "PNG")).json()
        assert (body["width"], body["height"]) == (1600, 800)


def test_identical_uploads_share_one_stored_file(tmp_path: Path):
    data = encoded((40, 40), "PNG")
    with desktop_client(tmp_path) as client:
        first = upload(client, data).json()
        second = upload(client, data).json()
        assert first == second
        assert len(list((tmp_path / "images").glob("*"))) == 1


def test_upload_requires_the_desktop_token(tmp_path: Path):
    with desktop_client(tmp_path) as client:
        response = client.post("/api/images", content=encoded((4, 4), "PNG"))
        assert response.status_code == 403
        assert not (tmp_path / "images").exists()


def test_empty_unsupported_and_corrupt_uploads_are_refused_with_a_reason(
    tmp_path: Path,
):
    truncated = encoded((30, 20), "PNG")[:40]
    with desktop_client(tmp_path) as client:
        empty = upload(client, b"")
        assert (empty.status_code, empty.json()) == (
            400,
            {"error": "Image upload body is empty"},
        )
        unsupported = upload(client, b"%PDF-1.4 not an image")
        assert (unsupported.status_code, unsupported.json()) == (
            400,
            {"error": "Unsupported image format (use PNG, JPEG, GIF, WebP, or BMP)"},
        )
        corrupt = upload(client, truncated)
        assert corrupt.status_code == 400
        assert corrupt.json()["error"]
        assert not (tmp_path / "images").exists()


def test_images_over_the_pixel_limit_are_refused(tmp_path: Path):
    data = bytearray(encoded((2, 2), "PNG"))
    struct.pack_into(">II", data, 16, 8193, 1)
    with desktop_client(tmp_path) as client:
        response = upload(client, bytes(data))
        assert response.status_code == 400
        assert "16 megapixels" in response.json()["error"]
        assert not (tmp_path / "images").exists()


def test_uploads_over_25_mib_are_refused_without_storing_anything(tmp_path: Path):
    with desktop_client(tmp_path) as client:
        response = upload(client, b"\x89PNG\r\n\x1a\n" + bytes(MAX_IMAGE_BYTES))
        assert response.status_code == 400
        assert response.json() == {
            "error": "Image exceeds 25 MiB; provide a smaller image"
        }
        assert not (tmp_path / "images").exists()
