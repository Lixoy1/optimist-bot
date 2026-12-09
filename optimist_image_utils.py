"""Image payload validation helpers shared by image providers and Telegram handlers.

No image decoder dependency is required: formats are identified by their file
signatures, base64 is decoded strictly, and callers receive bounded payloads.
"""
from __future__ import annotations

import base64
import ipaddress
import binascii
import re
import socket
from typing import Optional, Tuple

import aiohttp


MAX_REFERENCE_IMAGE_BYTES = 10 * 1024 * 1024
MAX_GENERATED_IMAGE_BYTES = 20 * 1024 * 1024

_IMAGE_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"GIF87a", "image/gif", "gif"),
    (b"GIF89a", "image/gif", "gif"),
)
_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
    "image/heic": "heic",
    "image/heif": "heif",
    "image/avif": "avif",
}


def is_safe_public_image_url(url: str) -> bool:
    """Reject clear SSRF vectors before fetching provider-returned image URLs."""
    try:
        from urllib.parse import urlsplit

        parsed = urlsplit(str(url or "").strip())
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            return False
        if parsed.username or parsed.password:
            return False
        if parsed.port not in (None, 443):
            return False
        host = parsed.hostname.rstrip(".").lower()
        if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal")):
            return False
        # Reject numeric shorthand hostnames such as 127.1 and integer IPv4 forms.
        if re.fullmatch(r"[0-9.]+", host):
            return False
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            if "." not in host:
                return False
        else:
            if not address.is_global:
                return False
        return True
    except (TypeError, ValueError):
        return False


class PublicOnlyResolver(aiohttp.abc.AbstractResolver):
    """Resolve DNS normally, but never return a non-global address to aiohttp."""

    def __init__(self):
        self._delegate = aiohttp.resolver.DefaultResolver()

    async def resolve(self, host, port=0, family=socket.AF_INET):
        resolved = await self._delegate.resolve(host, port, family)
        if not resolved:
            raise OSError(f"DNS returned no addresses for {host}")
        for item in resolved:
            try:
                address = ipaddress.ip_address(item["host"])
            except (KeyError, ValueError) as exc:
                raise OSError(f"DNS returned an invalid address for {host}") from exc
            if not address.is_global:
                raise OSError(f"DNS for {host} returned a non-public address")
        return resolved

    async def close(self):
        await self._delegate.close()


def create_public_https_connector() -> aiohttp.TCPConnector:
    """Disable DNS caching and validate every resolved address before connecting."""
    return aiohttp.TCPConnector(
        resolver=PublicOnlyResolver(),
        use_dns_cache=False,
    )


def detect_image_mime(data: bytes) -> Optional[str]:
    """Return a MIME type only when the payload has a recognized image signature."""
    if not isinstance(data, (bytes, bytearray, memoryview)) or not data:
        return None
    raw = bytes(data)
    for signature, mime, _extension in _IMAGE_SIGNATURES:
        if raw.startswith(signature):
            return mime
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if len(raw) >= 12 and raw[4:8] == b"ftyp":
        brand = raw[8:12].lower()
        if brand in {b"heic", b"heix", b"hevc", b"hevx"}:
            return "image/heic"
        if brand == b"mif1":
            return "image/heif"
        if brand == b"avif":
            return "image/avif"
    return None


def validate_image_bytes(
    data: bytes,
    *,
    max_bytes: int = MAX_GENERATED_IMAGE_BYTES,
    declared_mime: Optional[str] = None,
) -> Tuple[Optional[bytes], Optional[str], str]:
    """Validate byte size, file signature and optional MIME agreement."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        return None, None, "payload is not bytes"
    raw = bytes(data)
    if not raw:
        return None, None, "empty image payload"
    if len(raw) > max(1, int(max_bytes)):
        return None, None, f"image is too large ({len(raw)} bytes)"
    detected = detect_image_mime(raw)
    if not detected:
        return None, None, "payload does not have a supported image signature"
    declared = (declared_mime or "").split(";", 1)[0].strip().lower()
    if declared.startswith("image/") and declared not in {detected, "image/jpg"}:
        # Some services label JPEG as image/jpg; do not allow unrelated MIME claims.
        if not (declared == "image/jpg" and detected == "image/jpeg"):
            return None, None, f"image MIME mismatch ({declared} vs {detected})"
    return raw, detected, ""


def decode_base64_image(value: str, *, max_bytes: int = MAX_GENERATED_IMAGE_BYTES):
    """Decode a raw base64 string or data URI and validate the resulting image."""
    if not isinstance(value, str) or not value.strip():
        return None, None, "empty base64 image"
    payload = value.strip()
    declared_mime = None
    if payload.lower().startswith("data:"):
        header, separator, body = payload.partition(",")
        if not separator or ";base64" not in header.lower():
            return None, None, "unsupported image data URI"
        declared_mime = header[5:].split(";", 1)[0].lower()
        payload = body
    payload = re.sub(r"\s+", "", payload)
    # Reject obviously oversized inputs before allocating decoded bytes.
    if len(payload) > (max_bytes * 4 // 3) + 16:
        return None, None, "base64 image is too large"
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        return None, None, "invalid base64 image"
    return validate_image_bytes(raw, max_bytes=max_bytes, declared_mime=declared_mime)


def image_filename(data: bytes, stem: str = "optimist_image") -> str:
    """Choose a Telegram upload extension from the actual byte signature."""
    mime = detect_image_mime(data)
    extension = _EXTENSIONS.get(mime or "", "bin")
    return f"{stem}.{extension}"


def build_reference_edit_prompt(prompt: str, style: str = "") -> str:
    """Make identity-preserving edit intent explicit without promising perfect likeness."""
    request = (prompt or "").strip()
    style_text = (style or "").strip()
    return (
        "Edit the supplied reference image according to the user's requested changes. "
        "Treat the reference as the source of truth for the people and objects already present. "
        "If a person is visible, preserve that same person's recognizable identity and facial "
        "appearance: face shape, eyes, eyebrows, nose, lips, skin tone, age cues and natural texture. "
        "Do not replace the person, invent a different face, beautify, reshape facial features, or "
        "change the person's identity. Change only the elements explicitly requested by the user; "
        "keep all unmentioned facial and identity details as close to the reference as possible. "
        "Do not add extra people or remove existing people unless asked. "
        f"Requested edit: {request}. "
        f"Requested visual style: {style_text or 'natural, realistic and faithful to the reference'}. "
        "Keep the composition coherent and photorealistic unless the user explicitly asks for an "
        "illustration or stylization. If an artistic style conflicts with preserving identity, "
        "prioritize identity and the specifically requested edit."
    )



SUPPORTED_ASPECT_RATIOS = {
    "1:1": (1024, 1024),
    "3:2": (1248, 832),
    "2:3": (832, 1248),
    "3:4": (864, 1152),
    "4:3": (1152, 864),
    "4:5": (895, 1120),
    "5:4": (1120, 895),
    "9:16": (756, 1344),
    "16:9": (1344, 756),
    "21:9": (1493, 640),
    "1:4": (512, 2048),
    "4:1": (2048, 512),
    "1:8": (352, 2816),
    "8:1": (2816, 352),
}


def extract_aspect_ratio(prompt: str) -> Optional[str]:
    """Find an explicitly requested ratio supported by current Gemini image API presets."""
    text = (prompt or "").lower().replace("／", "/")
    for ratio in SUPPORTED_ASPECT_RATIOS:
        colon = re.escape(ratio)
        slash = re.escape(ratio.replace(":", "/"))
        if re.search(rf"(?<!\d)(?:{colon}|{slash})(?!\d)", text):
            return ratio
    return None


def image_dimensions_for_prompt(prompt: str) -> Tuple[int, int]:
    """Return a 1K-class width/height pair; default remains square."""
    ratio = extract_aspect_ratio(prompt)
    return SUPPORTED_ASPECT_RATIOS.get(ratio or "1:1", (1024, 1024))
